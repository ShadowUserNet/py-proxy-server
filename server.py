import asyncio
import base64
import binascii
import logging
import os
import secrets
import ssl
import time
from collections import deque
from urllib.parse import urlsplit

"""
TLS HTTP CONNECT proxy with Basic auth, rate-limit, idle timeout and port hygiene.

Env variables:
  PROXY_HOST              bind address               (default 0.0.0.0)
  PROXY_PORT              bind port                  (default 8443)
  PROXY_USER              Basic auth username        (required)
  PROXY_PASS              Basic auth password        (required)
  PROXY_TLS_CERT          fullchain.pem path         (required)
  PROXY_TLS_KEY           privkey.pem path           (required)
  PROXY_ALLOWED_PORTS     CONNECT port allowlist     (default 443)
  PROXY_ALLOW_PLAIN       1 = allow plain HTTP proxy (default 0)
  PROXY_CONNECT_TIMEOUT   seconds                    (default 10)
  PROXY_IDLE_TIMEOUT      seconds                    (default 600)
  PROXY_MAX_CONNS         concurrent connections     (default 256)
  PROXY_FAIL_WINDOW       auth fail window (sec)     (default 60)
  PROXY_FAIL_LIMIT        auth fails per window      (default 10)
  PROXY_LOG_LEVEL         logging level              (default INFO)

Notes:
  - Plain HTTP (non-CONNECT) is disabled by default. When enabled via
    PROXY_ALLOW_PLAIN=1, it is restricted to port 80 and ALLOWED_PORTS.
  - CONNECT is restricted to ALLOWED_PORTS.
  - Idle timeout is activity-based: it closes a tunnel only after
    PROXY_IDLE_TIMEOUT seconds without traffic in either direction.
  - A `.env` file in the current working directory is loaded automatically;
    explicit environment variables take precedence.
"""


def _load_dotenv(path: str = ".env") -> None:
    """Load simple KEY=VALUE pairs from .env without overriding real env vars."""
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].lstrip()
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                if key:
                    os.environ.setdefault(key, value)
    except OSError:
        pass


_load_dotenv()

# ---------- конфиг из env ----------
def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


def _env_int_set(name: str, default: str) -> set[int]:
    raw = os.environ.get(name, default)
    return {int(p) for p in raw.split(",") if p.strip()}


def _env_required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"missing required environment variable: {name}")
    return value


LISTEN_HOST     = os.environ.get("PROXY_HOST", "0.0.0.0")
LISTEN_PORT     = int(os.environ.get("PROXY_PORT", "8443"))
AUTH_USER       = _env_required("PROXY_USER")
AUTH_PASS       = _env_required("PROXY_PASS")
AUTH_USER_B     = AUTH_USER.encode("utf-8")
AUTH_PASS_B     = AUTH_PASS.encode("utf-8")
TLS_CERT        = _env_required("PROXY_TLS_CERT")
TLS_KEY         = _env_required("PROXY_TLS_KEY")
CONNECT_TIMEOUT = float(os.environ.get("PROXY_CONNECT_TIMEOUT", "10"))
IDLE_TIMEOUT    = float(os.environ.get("PROXY_IDLE_TIMEOUT", "600"))
MAX_CONNS       = int(os.environ.get("PROXY_MAX_CONNS", "256"))
ALLOWED_PORTS   = _env_int_set("PROXY_ALLOWED_PORTS", "443")
ALLOW_PLAIN     = _env_bool("PROXY_ALLOW_PLAIN", False)
FAIL_WINDOW     = int(os.environ.get("PROXY_FAIL_WINDOW", "60"))
FAIL_LIMIT      = int(os.environ.get("PROXY_FAIL_LIMIT", "10"))

log = logging.getLogger("proxy")
sem = asyncio.Semaphore(MAX_CONNS)
_fails: dict[str, deque[float]] = {}
_fails_last_gc = float("-inf")


# ---------- auth ----------
def _purge_fails(now: float) -> None:
    """Drop stale rate-limit entries so the table does not grow forever."""
    global _fails_last_gc
    if now - _fails_last_gc < FAIL_WINDOW:
        return
    _fails_last_gc = now
    for ip in list(_fails):
        q = _fails[ip]
        while q and now - q[0] > FAIL_WINDOW:
            q.popleft()
        if not q:
            del _fails[ip]


def auth_ok_rate(ip: str, user: str, pwd: str) -> bool:
    now = time.monotonic()
    _purge_fails(now)
    q = _fails.get(ip)
    if q is None:
        q = deque()
        _fails[ip] = q
    while q and now - q[0] > FAIL_WINDOW:
        q.popleft()
    if len(q) >= FAIL_LIMIT:
        if not q:
            _fails.pop(ip, None)
        return False
    ok = (
        secrets.compare_digest(user.encode("utf-8"), AUTH_USER_B)
        and secrets.compare_digest(pwd.encode("utf-8"), AUTH_PASS_B)
    )
    if ok:
        _fails.pop(ip, None)
    else:
        q.append(now)
    return ok


def parse_auth(h: str | None) -> tuple[str, str] | None:
    if not h:
        return None
    parts = h.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "basic":
        return None
    try:
        raw = base64.b64decode(parts[1], validate=True).decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    user, sep, pwd = raw.partition(":")
    if not sep:
        return None
    return user, pwd


# ---------- helpers ----------
MAX_HEADER_BYTES = 65536


async def read_head(reader: asyncio.StreamReader):
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = await reader.read(4096)
        if not chunk:
            return None, None
        buf += chunk
        if len(buf) > MAX_HEADER_BYTES:
            return None, None
    head, _, rest = buf.partition(b"\r\n\r\n")
    return head, rest


def reject(writer, code: int, text: str):
    writer.write(
        f"HTTP/1.1 {code} {text}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
    )


async def pipe(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    on_activity=None,
):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            if on_activity is not None:
                on_activity()
            writer.write(data)
            await writer.drain()
            if on_activity is not None:
                on_activity()
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def tunnel(
    reader_a: asyncio.StreamReader,
    writer_a: asyncio.StreamWriter,
    reader_b: asyncio.StreamReader,
    writer_b: asyncio.StreamWriter,
    idle_timeout: float,
    label: str,
) -> None:
    """Pipe two streams in both directions, closing after idle_timeout of silence."""
    last_activity = time.monotonic()

    def touch() -> None:
        nonlocal last_activity
        last_activity = time.monotonic()

    a_to_b = asyncio.create_task(pipe(reader_a, writer_b, touch))
    b_to_a = asyncio.create_task(pipe(reader_b, writer_a, touch))
    pipes = (a_to_b, b_to_a)

    async def watchdog() -> None:
        while True:
            remaining = idle_timeout - (time.monotonic() - last_activity)
            if remaining <= 0:
                log.info("idle timeout %s", label)
                return
            await asyncio.sleep(remaining)

    async def wait_pipes() -> None:
        await asyncio.gather(*pipes, return_exceptions=True)

    waiter = asyncio.create_task(wait_pipes())
    wd = asyncio.create_task(watchdog())
    try:
        done, _ = await asyncio.wait({waiter, wd}, return_when=asyncio.FIRST_COMPLETED)
        if wd in done:
            for task in pipes:
                task.cancel()
    finally:
        for task in (waiter, wd, *pipes):
            if not task.done():
                task.cancel()
        await asyncio.gather(waiter, wd, *pipes, return_exceptions=True)
        for writer in (writer_a, writer_b):
            try:
                writer.close()
            except Exception:
                pass
            try:
                await writer.wait_closed()
            except Exception:
                pass


def peer_ip(writer) -> str:
    p = writer.get_extra_info("peername")
    return p[0] if p else "-"


# ---------- handler ----------
async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    async with sem:
        ip = peer_ip(writer)
        try:
            head, rest = await asyncio.wait_for(read_head(reader), CONNECT_TIMEOUT)
            if head is None:
                return

            lines = head.split(b"\r\n")
            try:
                method, target, version = lines[0].decode("latin-1").split(" ", 2)
            except ValueError:
                reject(writer, 400, "Bad Request"); await writer.drain(); return
            method_u = method.upper()

            hdrs: dict[str, str] = {}
            for line in lines[1:]:
                if b":" in line:
                    k, _, v = line.partition(b":")
                    hdrs[k.strip().lower().decode("latin-1")] = v.strip().decode("latin-1")

            creds = parse_auth(hdrs.get("proxy-authorization"))
            if not creds or not auth_ok_rate(ip, *creds):
                log.warning("auth fail ip=%s", ip)
                writer.write(
                    b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                    b"Proxy-Authenticate: Basic realm=\"proxy\"\r\n"
                    b"Content-Length: 0\r\nConnection: close\r\n\r\n"
                )
                await writer.drain()
                return

            # ---------- CONNECT (HTTPS) ----------
            if method_u == "CONNECT":
                try:
                    u = urlsplit("//" + target)      # handles host:port, [::1]:port
                except ValueError:
                    reject(writer, 400, "Bad Request"); await writer.drain(); return
                if (
                    not u.hostname
                    or u.username is not None
                    or u.password is not None
                    or u.path
                    or u.query
                    or u.fragment
                ):
                    reject(writer, 400, "Bad Request"); await writer.drain(); return
                try:
                    port = u.port
                except ValueError:
                    reject(writer, 400, "Bad Request"); await writer.drain(); return
                if port is None:
                    reject(writer, 400, "Bad Request"); await writer.drain(); return
                if port not in ALLOWED_PORTS:
                    log.warning("connect port denied %s:%s ip=%s", u.hostname, port, ip)
                    reject(writer, 403, "Forbidden"); await writer.drain(); return

                try:
                    rr, rw = await asyncio.wait_for(
                        asyncio.open_connection(u.hostname, port), CONNECT_TIMEOUT
                    )
                except Exception as e:
                    log.warning("connect %s:%s failed: %s (ip=%s)", u.hostname, port, e, ip)
                    reject(writer, 502, "Bad Gateway"); await writer.drain(); return

                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                log.info("CONNECT %s:%s ip=%s", u.hostname, port, ip)

                if rest:
                    rw.write(rest)
                    await rw.drain()

                await tunnel(
                    reader, writer, rr, rw, IDLE_TIMEOUT,
                    f"CONNECT {u.hostname}:{port} ip={ip}",
                )
                return

            # ---------- plain HTTP ----------
            if not ALLOW_PLAIN:
                log.info("plain HTTP denied %s ip=%s", target, ip)
                reject(writer, 405, "Method Not Allowed"); await writer.drain(); return

            if not target.lower().startswith("http://"):
                reject(writer, 400, "Bad Request"); await writer.drain(); return
            try:
                u = urlsplit(target)
            except ValueError:
                reject(writer, 400, "Bad Request"); await writer.drain(); return
            if (
                not u.hostname
                or u.username is not None
                or u.password is not None
            ):
                reject(writer, 400, "Bad Request"); await writer.drain(); return
            try:
                port = u.port or 80
            except ValueError:
                reject(writer, 400, "Bad Request"); await writer.drain(); return
            # гигиена: plain только на 80 или в ALLOWED_PORTS
            if port != 80 and port not in ALLOWED_PORTS:
                log.warning("http port denied %s:%s ip=%s", u.hostname, port, ip)
                reject(writer, 403, "Forbidden"); await writer.drain(); return
            path = (u.path or "/") + (("?" + u.query) if u.query else "")

            try:
                rr, rw = await asyncio.wait_for(
                    asyncio.open_connection(u.hostname, port), CONNECT_TIMEOUT
                )
            except Exception as e:
                log.warning("connect %s:%s failed: %s (ip=%s)", u.hostname, port, e, ip)
                reject(writer, 502, "Bad Gateway"); await writer.drain(); return

            out = [f"{method} {path} {version}".encode("latin-1")]
            for line in lines[1:]:
                name = line.split(b":", 1)[0].strip().lower()
                if name in (b"proxy-authorization", b"proxy-connection", b"connection"):
                    continue
                out.append(line)
            out.append(b"Connection: close")
            rw.write(b"\r\n".join(out) + b"\r\n\r\n")
            if rest:
                rw.write(rest)
            await rw.drain()
            log.info("HTTP %s:%s ip=%s", u.hostname, port, ip)
            await tunnel(
                reader, writer, rr, rw, IDLE_TIMEOUT,
                f"HTTP {u.hostname}:{port} ip={ip}",
            )

        except Exception:
            log.exception("handler ip=%s", ip)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


# ---------- server ----------
def make_ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(TLS_CERT, TLS_KEY)
    ctx.options |= ssl.OP_NO_COMPRESSION
    return ctx


async def main():
    srv = await asyncio.start_server(
        handle, LISTEN_HOST, LISTEN_PORT, ssl=make_ssl_ctx()
    )
    log.info(
        "TLS proxy on %s:%s allowed_ports=%s allow_plain=%s",
        LISTEN_HOST, LISTEN_PORT, sorted(ALLOWED_PORTS), ALLOW_PLAIN,
    )
    async with srv:
        await srv.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("PROXY_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    asyncio.run(main())
