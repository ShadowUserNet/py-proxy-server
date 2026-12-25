# TLS HTTP CONNECT прокси

[English](README.md) | **Русский**

Небольшой однофайловый HTTP-прокси, написанный только на стандартной библиотеке Python. Принимает TLS-соединения от клиентов, аутентифицирует их по HTTP Basic и проксирует HTTPS через `CONNECT` (или, опционально, обычный HTTP).

## Возможности

- TLS на стороне клиента (TLS 1.2+) с вашим сертификатом и ключом.
- Туннелирование `CONNECT` только на разрешённые порты (по умолчанию `443`).
- Опциональное проксирование обычного HTTP (`PROXY_ALLOW_PLAIN=1`), только на порт 80 и разрешённые порты.
- HTTP Basic-аутентификация со сравнением учётных данных за постоянное время.
- Ограничение неудачных попыток входа по IP.
- Idle timeout по активности: активный туннель не обрывается.
- Лимит соединений, лимит размера заголовков, таймаут подключения.
- Автоматическая загрузка `.env` из текущего рабочего каталога (опционально).
- Без сторонних зависимостей.

## Требования

- Python 3.10 или новее.
- TLS-сертификат и приватный ключ в формате PEM (например, Let's Encrypt).
- Клиент, умеющий подключаться к HTTPS-прокси (TLS до прокси), например `curl`.

## Конфигурация

Настройки читаются из переменных окружения. Файл `.env` в текущем рабочем каталоге загружается автоматически; переменные, уже заданные в окружении, имеют приоритет.

| Переменная | По умолчанию | Описание |
|---|---|---|
| `PROXY_HOST` | `0.0.0.0` | Адрес прослушивания. |
| `PROXY_PORT` | `8443` | Порт прослушивания. |
| `PROXY_USER` | — (обязательно) | Логин Basic auth. |
| `PROXY_PASS` | — (обязательно) | Пароль Basic auth. |
| `PROXY_TLS_CERT` | — (обязательно) | Путь к цепочке TLS-сертификатов (`fullchain.pem`). |
| `PROXY_TLS_KEY` | — (обязательно) | Путь к приватному ключу TLS (`privkey.pem`). |
| `PROXY_ALLOWED_PORTS` | `443` | Список разрешённых портов через запятую для `CONNECT` (и обычного HTTP не на 80). |
| `PROXY_ALLOW_PLAIN` | `0` | `1` — разрешить проксирование обычного HTTP (не `CONNECT`). |
| `PROXY_CONNECT_TIMEOUT` | `10` | Таймаут в секундах на чтение заголовков запроса и подключение к целевому хосту. |
| `PROXY_IDLE_TIMEOUT` | `600` | Сколько секунд без трафика в обе стороны допускается до закрытия туннеля. |
| `PROXY_MAX_CONNS` | `256` | Максимальное число одновременных клиентских соединений. |
| `PROXY_FAIL_WINDOW` | `60` | Окно в секундах для подсчёта неудачных попыток входа. |
| `PROXY_FAIL_LIMIT` | `10` | Неудачных попыток входа с одного IP за окно до временной блокировки. |
| `PROXY_LOG_LEVEL` | `INFO` | Уровень логирования Python (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |

## Быстрый старт

```bash
git clone git@github.com:ShadowUserNet/py-proxy-server.git
cd py-proxy-server

cp .example.env .env
# Отредактируйте .env: укажите PROXY_USER, PROXY_PASS и пути к сертификатам.
# Сгенерируйте надёжный пароль:
openssl rand -base64 32

python3 server.py
```

`server.py` автоматически загружает `.env` из текущего рабочего каталога. Можно также передать переменные явно:

```bash
set -a; . ./.env; set +a
python3 server.py
```

### TLS-сертификат

Для продакшена укажите в `PROXY_TLS_CERT` / `PROXY_TLS_KEY` пути к сертификатам, например:

```dotenv
PROXY_TLS_CERT=/etc/letsencrypt/live/proxy.example.com/fullchain.pem
PROXY_TLS_KEY=/etc/letsencrypt/live/proxy.example.com/privkey.pem
```

Для быстрой локальной проверки создайте самоподписанный сертификат:

```bash
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout key.pem -out cert.pem -days 365 \
  -subj "/CN=localhost"
```

Затем укажите:

```dotenv
PROXY_TLS_CERT=./cert.pem
PROXY_TLS_KEY=./key.pem
```

## Использование клиентом

Прокси требует TLS от клиента, поэтому используйте `https://` в URL прокси. Пример с `curl`:

```bash
curl -x https://user:password@proxy.example.com:8443 https://example.com/
```

Для самоподписанного сертификата прокси добавьте `--proxy-insecure`:

```bash
curl -x https://user:password@localhost:8443 --proxy-insecure https://example.com/
```

Если включено проксирование обычного HTTP (`PROXY_ALLOW_PLAIN=1`):

```bash
curl -x https://user:password@localhost:8443 --proxy-insecure http://example.com/
```

> Примечание: многие приложения поддерживают только `http://` proxy URL. Они не смогут работать с этим прокси напрямую, если не умеют TLS до прокси (как `curl` с `https://`).

## Запуск как сервис

Пример unit-файла `systemd` (`/etc/systemd/system/py-proxy-server.service`):

```ini
[Unit]
Description=TLS HTTP CONNECT Proxy
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=/opt/py-proxy-server
ExecStart=/usr/bin/python3 /opt/py-proxy-server/server.py
Restart=on-failure
User=proxy
Group=proxy
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

Убедитесь, что пользователь `proxy` может читать сертификат, приватный ключ и файл `.env`.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now py-proxy-server
```

## Безопасность

- Учётные данные Basic auth защищены только TLS-соединением. Не выставляйте прокси наружу без TLS.
- Используйте длинный случайный `PROXY_PASS`.
- Оставляйте `PROXY_ALLOWED_PORTS` максимально узким (по умолчанию `443`).
- Не включайте `PROXY_ALLOW_PLAIN=1`, если обычный HTTP действительно не нужен.
- Прокси может подключаться к любому хосту на разрешённых портах. Если им могут пользоваться недоверенные клиенты, ограничьте исходящий трафик файрволом и подумайте о блокировке приватных/link-local адресов на уровне сети (риск SSRF).
- Rate limit считается по IP клиента. За NAT все клиенты делят один лимит; настройте `PROXY_FAIL_LIMIT` / `PROXY_FAIL_WINDOW`.
- В логах есть IP клиента и целевой хост, но нет учётных данных.
- `.env`, сертификаты и приватные ключи не следует коммитить (`.gitignore` игнорирует `.env` и типичные расширения ключей).

## Ограничения

- Нет HTTP/2, UDP, SOCKS.
- Нет автоматической перезагрузки сертификата; после продления сертификата перезапустите сервис.
- При пересылке обычного HTTP принудительно ставится `Connection: close` (нет keep-alive/pipelining между клиентами).
- Нет метрик и административного API.

## Структура проекта

```
server.py        # реализация прокси
.example.env     # пример конфигурации
README.md        # документация на английском
README.ru.md     # документация на русском
```
