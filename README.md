# TLS HTTP CONNECT Proxy

**English** | [Русский](README.ru.md)

A small single-file HTTP proxy written with only the Python standard library. It accepts TLS connections from clients, authenticates them with HTTP Basic auth, and tunnels HTTPS via `CONNECT` (or optionally proxies plain HTTP).

## Features

- TLS on the client side (TLS 1.2+) using your certificate and key.
- `CONNECT` tunnelling restricted to an explicit port allowlist (default: `443`).
- Optional plain HTTP proxying (`PROXY_ALLOW_PLAIN=1`), restricted to port 80 and the allowlist.
- HTTP Basic authentication with constant-time credential comparison.
- Per-IP rate limiting of failed authentication attempts.
- Activity-based idle timeout: an active tunnel is not cut off.
- Connection limit, header size limit, connect timeout.
- Automatic loading of a `.env` file from the current working directory (optional).
- No third-party dependencies.

## Requirements

- Python 3.10 or newer.
- A TLS certificate and private key in PEM format (e.g. Let's Encrypt).
- A client that can connect to an HTTPS proxy (TLS to the proxy), for example `curl`.

## Configuration

Configuration is read from environment variables. A `.env` file in the current working directory is loaded automatically; variables already present in the environment take precedence.

| Variable | Default | Description |
|---|---|---|
| `PROXY_HOST` | `0.0.0.0` | Bind address. |
| `PROXY_PORT` | `8443` | Bind port. |
| `PROXY_USER` | — (required) | Basic auth username. |
| `PROXY_PASS` | — (required) | Basic auth password. |
| `PROXY_TLS_CERT` | — (required) | Path to the TLS certificate chain (`fullchain.pem`). |
| `PROXY_TLS_KEY` | — (required) | Path to the TLS private key (`privkey.pem`). |
| `PROXY_ALLOWED_PORTS` | `443` | Comma-separated allowlist of ports for `CONNECT` (and non-80 plain HTTP). |
| `PROXY_ALLOW_PLAIN` | `0` | Set to `1` to allow plain HTTP proxying (non-`CONNECT`). |
| `PROXY_CONNECT_TIMEOUT` | `10` | Timeout in seconds for reading the request head and connecting to the upstream. |
| `PROXY_IDLE_TIMEOUT` | `600` | Seconds of inactivity in both directions before a tunnel is closed. |
| `PROXY_MAX_CONNS` | `256` | Maximum number of concurrent client connections. |
| `PROXY_FAIL_WINDOW` | `60` | Window in seconds for counting failed auth attempts. |
| `PROXY_FAIL_LIMIT` | `10` | Failed auth attempts per IP per window before temporary blocking. |
| `PROXY_LOG_LEVEL` | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |

## Quick start

```bash
git clone git@github.com:ShadowUserNet/py-proxy-server.git
cd py-proxy-server

cp .example.env .env
# Edit .env: set PROXY_USER, PROXY_PASS and certificate paths.
# Generate a strong password:
openssl rand -base64 32

python3 server.py
```

`server.py` loads `.env` from the current working directory automatically. You can also pass variables explicitly:

```bash
set -a; . ./.env; set +a
python3 server.py
```

### TLS certificate

For production, point `PROXY_TLS_CERT` / `PROXY_TLS_KEY` at your certificate files, for example:

```dotenv
PROXY_TLS_CERT=/etc/letsencrypt/live/proxy.example.com/fullchain.pem
PROXY_TLS_KEY=/etc/letsencrypt/live/proxy.example.com/privkey.pem
```

For a quick local test, create a self-signed certificate:

```bash
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout key.pem -out cert.pem -days 365 \
  -subj "/CN=localhost"
```

Then set:

```dotenv
PROXY_TLS_CERT=./cert.pem
PROXY_TLS_KEY=./key.pem
```

## Client usage

The proxy requires TLS from the client, so use an `https://` proxy URL. With `curl`, pass the credentials via `--proxy-user` to avoid URL-encoding issues:

```bash
curl -x https://proxy.example.com:8443 \
  --proxy-user 'user:password' \
  https://example.com/
```

For a self-signed proxy certificate, add `--proxy-insecure`:

```bash
curl -x https://localhost:8443 --proxy-insecure \
  --proxy-user 'user:password' \
  https://example.com/
```

If plain HTTP proxying is enabled (`PROXY_ALLOW_PLAIN=1`):

```bash
curl -x https://localhost:8443 --proxy-insecure \
  --proxy-user 'user:password' \
  http://example.com/
```

### Shadowrocket (iOS)

Shadowrocket can use this proxy as an HTTPS proxy:

1. Open Shadowrocket → **Add Server**.
2. Type: **HTTPS** (in some versions: **HTTP** with TLS enabled).
3. Host: `proxy.example.com`, Port: `8443`.
4. Username / Password: the values from `PROXY_USER` / `PROXY_PASS`.
5. Enable TLS. For a self-signed certificate, allow insecure certificates (not recommended for production).
6. Save, select the server as the active proxy, and test with `https://ifconfig.me` — the returned IP should be your VPS IP.

UI labels vary between Shadowrocket versions; the important part is that the connection to the proxy uses TLS and Basic auth.

### Other clients

Clients that support `https://` proxy URLs can use the proxy directly. For example, with environment variables:

```bash
export HTTPS_PROXY="https://user:password@proxy.example.com:8443"
export NO_PROXY="localhost,127.0.0.1,::1"
```

If the password contains characters that are special in URLs, percent-encode it or generate a hex password (`openssl rand -hex 32`). Many browsers and simple applications only support `http://` proxy URLs and cannot talk to this proxy directly.

## Running as a service

An example `systemd` unit is provided in [`deploy/py-proxy-server.service`](deploy/py-proxy-server.service). It runs the proxy as the unprivileged `proxy` user with `WorkingDirectory=/opt/py-proxy-server` (so `.env` is loaded automatically).

```bash
sudo cp deploy/py-proxy-server.service /etc/systemd/system/py-proxy-server.service
sudo systemctl daemon-reload
sudo systemctl enable --now py-proxy-server
sudo systemctl status py-proxy-server
```

Make sure the `proxy` user can read the certificate, private key, and `.env` file.

## Certificate renewal

`server.py` does not reload certificates on its own. An example Certbot deploy hook is provided in [`deploy/certbot-deploy-hook.sh`](deploy/certbot-deploy-hook.sh). It copies `fullchain.pem` and `privkey.pem` into `/opt/py-proxy-server/certs` owned by `proxy:proxy` and restarts the service.

```bash
sudo install -m 755 deploy/certbot-deploy-hook.sh /usr/local/sbin/py-proxy-deploy-cert.sh
# Set DOMAIN and paths at the top of the script if needed.
sudo certbot certonly --standalone -d proxy.example.com \
  --deploy-hook /usr/local/sbin/py-proxy-deploy-cert.sh
```

If you already have a wildcard certificate issued via DNS-01 (or another ACME client), do not issue a new certificate: add the copy/restart block from the example script to your existing renewal hook. The script also contains a commented example for copying the same certificate for Redis and reloading nginx.

Test renewal with:

```bash
sudo certbot renew --dry-run
```

## Security notes

- Basic auth credentials are protected only by the TLS connection. Do not expose the proxy without TLS.
- Use a long random `PROXY_PASS`.
- Keep `PROXY_ALLOWED_PORTS` as narrow as possible (default `443`).
- Keep `PROXY_ALLOW_PLAIN=0` unless you really need plain HTTP proxying.
- The proxy can connect to any host on allowed ports. If it is reachable by untrusted users, restrict egress with a firewall and consider blocking private/link-local addresses at the network level (SSRF risk).
- Rate limiting is per client IP. Behind NAT all clients share one bucket; adjust `PROXY_FAIL_LIMIT` / `PROXY_FAIL_WINDOW`.
- Logs include client IP and target host, but never credentials.
- `.env`, certificates and private keys should not be committed (`.gitignore` covers `.env` and common key extensions).

## Limitations

- No HTTP/2, no UDP, no SOCKS.
- No automatic certificate reload; use the deploy hook (see above) or restart the service after certificate renewal.
- Plain HTTP forwarding forces `Connection: close` (no keep-alive/pipelining between clients).
- No metrics endpoint or admin API.

## Testing

The repository contains an end-to-end test that starts a local TLS proxy and exercises Basic auth, plain HTTP GET/POST, CONNECT, and idle timeouts:

```bash
python3 tests/e2e.py
```

The test requires `curl` and `openssl` (both are preinstalled on GitHub Actions `ubuntu-latest`). There are no third-party Python dependencies; `requirements.txt` is intentionally empty. The CI workflow is in `.github/workflows/ci.yml`.

## Project layout

```
server.py                           # proxy implementation
.example.env                        # example configuration
requirements.txt                    # no third-party dependencies
tests/e2e.py                        # end-to-end test
CODE_OF_CONDUCT.md                  # code of conduct (EN)
CODE_OF_CONDUCT.ru.md               # code of conduct (RU)
CONTRIBUTING.md                     # contribution guide (EN)
CONTRIBUTING.ru.md                  # contribution guide (RU)
SECURITY.md                         # security policy (EN)
SECURITY.ru.md                      # security policy (RU)
LICENSE                             # MIT license (EN)
LICENSE.ru.md                       # MIT license translation (RU)
deploy/py-proxy-server.service      # example systemd unit
deploy/certbot-deploy-hook.sh       # example certificate copy/reload hook
.github/ISSUE_TEMPLATE/             # bug/feature issue forms (EN/RU)
.github/pull_request_template.md    # pull request template (EN/RU)
.github/workflows/ci.yml            # GitHub Actions CI
.github/workflows/codeql.yml        # CodeQL workflow
.github/codeql/codeql-config.yml    # CodeQL config (tests excluded)
.github/dependabot.yml              # Dependabot configuration
README.md                           # English documentation
README.ru.md                        # Russian documentation
```

## Community

- [Contributing](CONTRIBUTING.md) ([Русский](CONTRIBUTING.ru.md))
- [Code of Conduct](CODE_OF_CONDUCT.md) ([Русский](CODE_OF_CONDUCT.ru.md))
- [Security Policy](SECURITY.md) ([Русский](SECURITY.ru.md))
- [MIT License](LICENSE) ([Русский перевод](LICENSE.ru.md))

## Authors

- Author: DeepSeek V4.1 Flash (model `deepseek/deepseek-v4.1-flash-1214`)
- Critic: repository owner
