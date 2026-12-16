# httpbin gateway

Асинхронний шлюз на FastAPI + httpx перед [httpbin](https://httpbin.org): чотири ендпоінти, що звертаються до upstream і трансформують його відповіді.

| Ендпоінт | Що робить |
|---|---|
| `GET /get?…` | проксує на `{UPSTREAM}/get` з тими ж query-параметрами, додає `"patched": true` |
| `POST /post` | пересилає довільне JSON-тіло на `{UPSTREAM}/post`, повертає `form` і `origin` |
| `GET /html` | бере `{UPSTREAM}/html`, замінює слово «so» на «#so#», віддає `text/html` |
| `GET /stream/{n}` | потоково проксує `{UPSTREAM}/stream-bytes/{n}` без буферизації (`0 ≤ n ≤ 102400`) |

Якщо upstream недоступний, повертає помилку або невалідне тіло, шлюз відповідає `502`, на таймаут — `504`, а якщо вичерпано пул з'єднань до upstream — `503`. Тіло помилки: `{"detail": "..."}`. Тіло запиту більше за `GATEWAY_MAX_REQUEST_BODY_BYTES` відхиляється з `413`. OpenAPI-документація доступна на `http://localhost:8000/docs`.

## Запуск

```bash
docker compose up --build
```

Піднімаються шлюз на `:8000` і локальний httpbin на `127.0.0.1:8080`.

### Локально, без Docker для шлюзу

Потрібен [uv](https://docs.astral.sh/uv/).

```bash
docker compose up -d httpbin
uv sync
uv run uvicorn httpbin_gateway.main:create_app --factory --reload
```

## Тести та перевірки

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests
```

Upstream у тестах замоканий через `httpx.MockTransport`, тож мережа й Docker не потрібні.

## Приклади

```bash
curl "localhost:8000/get?foo=bar"

curl -X POST localhost:8000/post \
  -H "Content-Type: application/json" \
  -d '{"hello": "world"}'

curl localhost:8000/html

curl -N localhost:8000/stream/1024 --output stream.bin
```

## Налаштування

Усі параметри задаються змінними оточення з префіксом `GATEWAY_`:

| Змінна | За замовчуванням | Опис |
|---|---|---|
| `GATEWAY_UPSTREAM_URL` | `http://localhost:8080` (у compose: `http://httpbin:8080`) | базова адреса upstream |
| `GATEWAY_CONNECT_TIMEOUT` | `3.0` | таймаут з'єднання, с |
| `GATEWAY_READ_TIMEOUT` | `10.0` | таймаут читання (для стріму — між чанками), с |
| `GATEWAY_WRITE_TIMEOUT` | `10.0` | таймаут запису, с |
| `GATEWAY_POOL_TIMEOUT` | `3.0` | очікування вільного з'єднання в пулі, с |
| `GATEWAY_MAX_CONNECTIONS` | `100` | розмір пулу з'єднань до upstream |
| `GATEWAY_MAX_KEEPALIVE_CONNECTIONS` | `20` | скільки з'єднань тримати відкритими між запитами |
| `GATEWAY_MAX_REQUEST_BODY_BYTES` | `1048576` | максимальний розмір тіла запиту, байт |
| `GATEWAY_LOG_LEVEL` | `INFO` | рівень логування |

## Структура

```
src/httpbin_gateway/
├── main.py        # фабрика застосунку, lifespan зі спільним httpx.AsyncClient
├── config.py      # налаштування (pydantic-settings)
├── api.py         # ендпоінти
├── upstream.py    # клієнт httpbin; перетворення помилок httpx на UpstreamError
├── errors.py      # ієрархія UpstreamError і обробник → 502/503/504
├── schemas.py     # Pydantic-моделі відповідей
├── streaming.py   # потокова відповідь, що завжди закриває upstream
└── transforms.py  # заміна «so» → «#so#»
```
