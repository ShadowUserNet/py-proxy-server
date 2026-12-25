# Contributing

**English** | [Русский](CONTRIBUTING.ru.md)

Thanks for your interest in improving `py-proxy-server`! This document explains
how to report issues, propose changes, and submit pull requests.

## Reporting issues

- Use the issue templates in `.github/ISSUE_TEMPLATE/`.
- For security vulnerabilities, do not open a public issue; follow
  [SECURITY.md](SECURITY.md).
- Include your OS, Python version, proxy version/commit, steps to reproduce,
  expected and actual behavior, and relevant logs.

## Development

Requirements:

- Python 3.10 or newer.
- `curl` and `openssl` for the end-to-end test.
- No third-party Python dependencies.

```bash
git clone https://github.com/ShadowUserNet/py-proxy-server.git
cd py-proxy-server

cp .example.env .env
# For manual runs, set PROXY_USER, PROXY_PASS, PROXY_TLS_CERT, PROXY_TLS_KEY.

python3 -m py_compile server.py tests/e2e.py
python3 tests/e2e.py
```

`tests/e2e.py` generates a self-signed certificate automatically if needed and
starts a local proxy on `127.0.0.1:18443`.

## Pull requests

- Keep changes focused and minimal; avoid unrelated refactoring.
- Follow the existing code style. `server.py` uses only the Python standard
  library and `asyncio`.
- Update both `README.md` and `README.ru.md` when behavior, configuration, or
  deployment changes.
- Update tests when changing behavior and make sure `python3 tests/e2e.py`
  passes.
- Do not commit `.env`, `.secrets/`, certificates, private keys, or tokens.
- Describe the change, the motivation, and the testing performed using the pull
  request template.

## Commit messages

Use clear, imperative messages, for example:

- `Add ...`
- `Fix ...`
- `Update ...`

## License

By contributing, you agree that your contributions will be licensed under the
[MIT License](LICENSE).
