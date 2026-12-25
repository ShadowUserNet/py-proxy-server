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

Прокси требует TLS от клиента, поэтому используйте `https://` в URL прокси. В `curl` логин и пароль лучше передавать через `--proxy-user`, чтобы не возиться с URL-кодированием:

```bash
curl -x https://proxy.example.com:8443 \
  --proxy-user 'user:password' \
  https://example.com/
```

Для самоподписанного сертификата прокси добавьте `--proxy-insecure`:

```bash
curl -x https://localhost:8443 --proxy-insecure \
  --proxy-user 'user:password' \
  https://example.com/
```

Если включено проксирование обычного HTTP (`PROXY_ALLOW_PLAIN=1`):

```bash
curl -x https://localhost:8443 --proxy-insecure \
  --proxy-user 'user:password' \
  http://example.com/
```

### Shadowrocket (iOS)

Shadowrocket умеет работать с этим прокси как с HTTPS-прокси:

1. Откройте Shadowrocket → **«Добавить сервер»**.
2. Тип: **HTTPS** (в некоторых версиях — **HTTP** с включённым TLS).
3. Адрес: `proxy.example.com`, порт: `8443`.
4. Логин / пароль: значения `PROXY_USER` / `PROXY_PASS`.
5. Включите TLS. Для самоподписанного сертификата разрешите небезопасные сертификаты (для продакшена не рекомендуется).
6. Сохраните, выберите сервер активным и проверьте через `https://ifconfig.me` — должен вернуться IP вашего VPS.

Названия пунктов могут отличаться в разных версиях Shadowrocket; главное — соединение с прокси должно идти по TLS и с Basic-аутентификацией.

### Другие клиенты

Клиенты, поддерживающие `https://` proxy URL, могут использовать прокси напрямую. Например, через переменные окружения:

```bash
export HTTPS_PROXY="https://user:password@proxy.example.com:8443"
export NO_PROXY="localhost,127.0.0.1,::1"
```

Если в пароле есть символы, особые для URL, percent-кодируйте их или сгенерируйте hex-пароль (`openssl rand -hex 32`). Многие браузеры и простые приложения поддерживают только `http://` proxy URL и не смогут работать с этим прокси напрямую.

## Запуск как сервис

Пример unit-файла `systemd` лежит в [`deploy/py-proxy-server.service`](deploy/py-proxy-server.service). Он запускает прокси от непривилегированного пользователя `proxy` с `WorkingDirectory=/opt/py-proxy-server` (поэтому `.env` загружается автоматически).

```bash
sudo cp deploy/py-proxy-server.service /etc/systemd/system/py-proxy-server.service
sudo systemctl daemon-reload
sudo systemctl enable --now py-proxy-server
sudo systemctl status py-proxy-server
```

Убедитесь, что пользователь `proxy` может читать сертификат, приватный ключ и файл `.env`.

## Продление сертификата

`server.py` не перечитывает сертификат сам. Пример Certbot deploy-hook лежит в [`deploy/certbot-deploy-hook.sh`](deploy/certbot-deploy-hook.sh). Он копирует `fullchain.pem` и `privkey.pem` в `/opt/py-proxy-server/certs` с владельцем `proxy:proxy` и перезапускает сервис.

```bash
sudo install -m 755 deploy/certbot-deploy-hook.sh /usr/local/sbin/py-proxy-deploy-cert.sh
# При необходимости поменяйте DOMAIN и пути в начале скрипта.
sudo certbot certonly --standalone -d proxy.example.com \
  --deploy-hook /usr/local/sbin/py-proxy-deploy-cert.sh
```

Если у вас уже есть wildcard-сертификат (например, выпущенный через DNS-01 или другим ACME-клиентом), не нужно выпускать новый: добавьте блок копирования и перезапуска из примера в ваш существующий renewal-скрипт. В скрипте также есть закомментированный пример копирования того же сертификата для Redis и перезагрузки nginx.

Проверить продление:

```bash
sudo certbot renew --dry-run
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
- Нет автоматической перезагрузки сертификата; используйте deploy-hook (см. выше) или перезапустите сервис после продления.
- При пересылке обычного HTTP принудительно ставится `Connection: close` (нет keep-alive/pipelining между клиентами).
- Нет метрик и административного API.

## Тестирование

В репозитории есть e2e-тест, который поднимает локальный TLS-прокси и проверяет Basic auth, plain HTTP GET/POST, CONNECT и idle timeout:

```bash
python3 tests/e2e.py
```

Для теста нужны `curl` и `openssl` (оба есть на `ubuntu-latest` в GitHub Actions). Сторонних Python-зависимостей нет; `requirements.txt` намеренно пустой. CI-конфигурация лежит в `.github/workflows/ci.yml`.

## Структура проекта

```
server.py                           # реализация прокси
.example.env                        # пример конфигурации
requirements.txt                    # сторонних зависимостей нет
tests/e2e.py                        # end-to-end тест
CODE_OF_CONDUCT.md                  # кодекс поведения (EN)
CODE_OF_CONDUCT.ru.md               # кодекс поведения (RU)
CONTRIBUTING.md                     # руководство для контрибьюторов (EN)
CONTRIBUTING.ru.md                  # руководство для контрибьюторов (RU)
SECURITY.md                         # политика безопасности (EN)
SECURITY.ru.md                      # политика безопасности (RU)
LICENSE                             # лицензия MIT (EN)
LICENSE.ru.md                       # перевод лицензии MIT (RU)
deploy/py-proxy-server.service      # пример systemd unit
deploy/certbot-deploy-hook.sh       # пример hook для копирования сертификатов
.github/ISSUE_TEMPLATE/             # шаблоны issue (EN/RU)
.github/pull_request_template.md    # шаблон pull request (EN/RU)
.github/workflows/ci.yml            # GitHub Actions CI
.github/workflows/codeql.yml        # workflow CodeQL
.github/codeql/codeql-config.yml    # конфигурация CodeQL (тесты исключены)
.github/dependabot.yml              # конфигурация Dependabot
README.md                           # документация на английском
README.ru.md                        # документация на русском
```

## Сообщество

- [Как внести вклад](CONTRIBUTING.ru.md) ([English](CONTRIBUTING.md))
- [Кодекс поведения](CODE_OF_CONDUCT.ru.md) ([English](CODE_OF_CONDUCT.md))
- [Политика безопасности](SECURITY.ru.md) ([English](SECURITY.md))
- [Лицензия MIT](LICENSE) ([перевод на русский](LICENSE.ru.md))

## Авторы

- Автор: DeepSeek V4.1 Flash (модель `deepseek/deepseek-v4.1-flash-1214`)
- Критик: владелец репозитория
