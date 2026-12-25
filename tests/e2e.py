import base64
import http.server
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CERT = os.path.join(ROOT, "tests", "cert.pem")
KEY = os.path.join(ROOT, "tests", "key.pem")
PROXY_PORT = 18443


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"hello-http"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        data = self.rfile.read(n)
        body = f"got:{len(data)}:".encode() + data[:16]
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve_http(tls=False):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    if tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(CERT, KEY)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def serve_hold(active: bool):
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    port = srv.getsockname()[1]

    def conn_handler(conn):
        try:
            if active:
                for _ in range(7):
                    time.sleep(0.5)
                    conn.sendall(b"x")
            else:
                time.sleep(10)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def accept_loop():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=conn_handler, args=(conn,), daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True).start()
    return srv, port


def ensure_certs():
    if os.path.isfile(CERT) and os.path.isfile(KEY):
        return
    os.makedirs(os.path.dirname(CERT), exist_ok=True)
    try:
        result = subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", KEY, "-out", CERT, "-days", "1",
                "-subj", "/CN=localhost",
            ],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise SystemExit("openssl is required to generate the test certificate")
    if result.returncode != 0:
        raise SystemExit(f"openssl failed: {result.stderr.strip()}")


CLEAN_ENV = {
    k: v
    for k, v in os.environ.items()
    if k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")
}


def curl(url, extra=(), input_data=None, auth="u:p"):
    cmd = [
        "curl", "-sS",
        "-x", f"https://{auth}@127.0.0.1:{PROXY_PORT}",
        "--proxy-insecure",
        *extra,
        url,
    ]
    return subprocess.run(
        cmd, capture_output=True, input=input_data, env=CLEAN_ENV, timeout=15
    )


def start_proxy(allowed_ports):
    env = os.environ.copy()
    env.update({
        "PROXY_HOST": "127.0.0.1",
        "PROXY_PORT": str(PROXY_PORT),
        "PROXY_USER": "u",
        "PROXY_PASS": "p",
        "PROXY_TLS_CERT": CERT,
        "PROXY_TLS_KEY": KEY,
        "PROXY_ALLOWED_PORTS": ",".join(str(p) for p in allowed_ports),
        "PROXY_ALLOW_PLAIN": "1",
        "PROXY_CONNECT_TIMEOUT": "3",
        "PROXY_IDLE_TIMEOUT": "2",
        "PROXY_LOG_LEVEL": "INFO",
    })
    p = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, "server.py")],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for _ in range(100):
        if p.poll() is not None:
            raise RuntimeError("proxy exited early:\n" + (p.stdout.read() if p.stdout else ""))
        try:
            with socket.create_connection(("127.0.0.1", PROXY_PORT), timeout=0.2):
                return p
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("proxy did not start")


def connect_tunnel(port):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    raw = socket.create_connection(("127.0.0.1", PROXY_PORT), timeout=5)
    s = ctx.wrap_socket(raw, server_hostname="localhost")
    token = base64.b64encode(b"u:p").decode()
    req = (
        f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Proxy-Authorization: Basic {token}\r\n\r\n"
    )
    s.sendall(req.encode())
    resp = s.recv(4096)
    assert b"200 Connection Established" in resp, resp
    return s


def main():
    if shutil.which("curl") is None:
        raise SystemExit("curl is required for the e2e test")
    ensure_certs()
    http_srv, http_port = serve_http(tls=False)
    tls_srv, tls_port = serve_http(tls=True)
    idle_srv, idle_port = serve_hold(active=False)
    active_srv, active_port = serve_hold(active=True)
    p = start_proxy([http_port, tls_port, idle_port, active_port])
    try:
        # Wrong password -> 407
        r = curl(
            f"http://127.0.0.1:{http_port}/",
            extra=["-o", "/dev/null", "-w", "%{http_code}", "--max-time", "5"],
            auth="u:wrong",
        )
        assert r.stdout.strip() == b"407", (r.stdout, r.stderr)
        print("ok: auth failure -> 407")

        # Plain HTTP GET
        r = curl(f"http://127.0.0.1:{http_port}/")
        assert r.returncode == 0 and b"hello-http" in r.stdout, (r.returncode, r.stdout, r.stderr)
        print("ok: plain HTTP GET")

        # Plain HTTP POST with a body larger than the initial read chunk
        payload = b"z" * 100_000
        r = curl(
            f"http://127.0.0.1:{http_port}/",
            extra=["-X", "POST", "--data-binary", "@-"],
            input_data=payload,
        )
        assert r.returncode == 0 and b"got:100000:" in r.stdout, (r.returncode, r.stdout, r.stderr)
        print("ok: plain HTTP POST (100 KB body)")

        # CONNECT tunnel to a local HTTPS server
        r = curl(f"https://127.0.0.1:{tls_port}/", extra=["-k"])
        assert r.returncode == 0 and b"hello-http" in r.stdout, (r.returncode, r.stdout, r.stderr)
        print("ok: CONNECT to HTTPS upstream")

        # Idle tunnel is closed after PROXY_IDLE_TIMEOUT=2s
        s = connect_tunnel(idle_port)
        s.settimeout(5)
        t0 = time.monotonic()
        try:
            data = s.recv(1)
        except (ssl.SSLError, ConnectionResetError, OSError):
            data = b""
        elapsed = time.monotonic() - t0
        s.close()
        assert data == b"", data
        assert 1.5 <= elapsed <= 4.5, elapsed
        print(f"ok: idle tunnel closed after {elapsed:.2f}s")

        # Active tunnel survives past the idle timeout
        s = connect_tunnel(active_port)
        s.settimeout(6)
        chunks = []
        t0 = time.monotonic()
        try:
            while True:
                data = s.recv(4096)
                if not data:
                    break
                chunks.append(data)
        except (ssl.SSLError, ConnectionResetError, OSError):
            pass
        elapsed = time.monotonic() - t0
        s.close()
        payload = b"".join(chunks)
        assert len(payload) == 7, (len(payload), elapsed)
        assert elapsed >= 3.0, elapsed
        print(f"ok: active tunnel survived {elapsed:.2f}s and delivered {len(payload)} bytes")

        print("E2E_OK")
    finally:
        p.terminate()
        try:
            out, _ = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            out, _ = p.communicate()
        if out:
            print("--- proxy log ---")
            print(out)
        http_srv.shutdown()
        tls_srv.shutdown()


if __name__ == "__main__":
    main()
