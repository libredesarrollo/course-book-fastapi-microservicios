# demo-microservicios (formato FastAPI)

El mismo proyecto de la serie, escrito en FastAPI, más un cuarto servicio
demostrativo en Django. Tres paquetes internos, tokens opacos o JWT RS256
(stateless) según `TOKEN_MODE`, y eventos `task.completed` repartidos por outbox y
webhook firmado. La cola de facturas puede correr sobre SQLite o sobre RabbitMQ
(`QUEUE_BACKEND`).

## Servicios

| servicio       | puerto | qué hace                                                       |
| -------------- | ------ | -------------------------------------------------------------- |
| user-service   | 8000   | IdP: login email/password, token opaco (60 min) o JWT (15 min)  |
| task-service   | 8001   | CRUD de tareas por usuario; identidad validada en la frontera  |
| billing-service | 8002  | CRUD de facturas por usuario; mismo paquete de frontera        |
| tags-service    | 8003  | CRUD de tags en **Django**; mismo IdP, mismo `X-Request-Id`     |

Cada servicio es un proyecto `uv` independiente (su propio `pyproject.toml` y
`.venv`), sin workspace. SQLite: `database.sqlite` en los servicios FastAPI y
`db.sqlite3` en Django (en los tests, `:memory:`).

## Paquetes internos

| paquete | import | qué da |
| ------- | ------ | ------ |
| `microservices-observability` | `demo.microservices.observability` | `X-Request-Id`, health, logs con traza |
| `microservices-user-service-client` | `demo.microservices.user_service_client` | `verify_token` para opaco y JWT, JWKS cacheada |
| `microservices-events` | `demo.microservices.events` | outbox, firma HMAC del webhook, reintentos y anti-replay |

Se instalan en modo editable: `uv add --editable ../packages/<paquete>` desde
cada servicio. El paquete 2 depende del paquete 1 (comparte el `ContextVar` del
`request_id`) y también de `pyjwt` y `cryptography`. El paquete 3 lo consumen
task-service (productor) y billing-service (receptor); contiene el mecanismo,
no la política de negocio.

## Cómo levantar

```bash
# IdP (opaco por defecto; añade TOKEN_MODE=jwt para JWT)
cd user-service && uv run python -m app.jwt_keys        # solo en modo JWT
cd user-service && uv run uvicorn app.main:app --port 8000

# Otros dos servicios, cada uno en su directorio
cd task-service && uv run uvicorn app.main:app --port 8001
cd billing-service && uv run uvicorn app.main:app --port 8002

# El cuarto servicio es Django: migrations propias y runserver
cd tags-service && uv run python manage.py migrate
cd tags-service && uv run python manage.py runserver 8003
```

Seed: `cd user-service && uv run python -m app.seed`
(ana.torres@example.com y luis.ramirez@example.com / password).

```bash
# Reparto del outbox (HTTP firmado, sin cambios) y cola de facturas
cd task-service && uv run python -m app.dispatch_outbox
cd billing-service && uv run python -m app.worker              # SQLite por defecto
cd billing-service && QUEUE_BACKEND=rabbitmq uv run python -m app.worker
```

El broker se levanta desde la raíz con `docker compose up -d` (UI en
`http://127.0.0.1:15672`, guest/guest). Sin Docker, `QUEUE_BACKEND=database` sigue
drenando `invoice_jobs` igual que en el capítulo 11.

## Flujo de una sesión

```bash
# login -> 201 {"token", "token_type": "Bearer", "expires_at", "user"}
# con TOKEN_MODE=jwt el token tiene 3 segmentos; con opaque, 64 chars
curl -X POST http://127.0.0.1:8000/api/tokens \
  -H 'Content-Type: application/json' \
  -d '{"email": "ana.torres@example.com", "password": "password"}'

# el MISMO token vale para task y billing (el dueño lo pone el sistema)
curl -X POST http://127.0.0.1:8001/api/tasks \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $TOKEN" -d '{"title": "Comprar pan"}'
curl -X POST http://127.0.0.1:8002/api/bills \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $TOKEN" -d '{"task_title": "Informe", "amount": 10.5}'

# el MISMO token también vale para el servicio Django
curl -X POST http://127.0.0.1:8003/api/tags \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $TOKEN" -d '{"name": "Urgente", "color": "#ef4444"}'

# cerrar sesión -> 204
# opaco: la fila se borra y el token muere al instante
# JWT: no-op validado; el token sigue vivo hasta exp (15 min)
curl -X DELETE http://127.0.0.1:8000/api/tokens -H "Authorization: Bearer $TOKEN"
```

## Contratos

- `POST /api/tokens` — 201 con el token (crudo una vez; en opaco solo se
  guarda su hash sha256); credenciales malas o email fantasma: mismo 401
  `Credenciales inválidas` (anti-enumeración). Rate limit: 5/min por cuenta
  (email+IP) y 20/min por IP, cuenta todos los intentos; al agotarse, 429 con
  header `Retry-After`.
- `GET /api/user` — 200 `{id, name, email}` o 401. Acepta opaco y JWT.
- `GET /api/jwks.json` — público, clave RSA pública del IdP (`kid`, `n`, `e`).
- `DELETE /api/tokens` — 204; revoca de verdad en opaco, no-op en JWT.
- `GET/POST/PUT/DELETE /api/tasks` — 201/200/204; ajeno 403, inexistente 404,
  `status` fuera de `pending|completed` 422.
- `GET/POST/PUT/DELETE /api/bills` — igual, con `status` `pending|paid` y
  `amount > 0`.
- `GET/POST/PUT/DELETE /api/tags` (Django) — 201/200/204; ajeno 403,
  inexistente 404, `status` fuera de `active|archived` 422. El `user_id` lo
  pone el sistema desde el token; `name` y `color` son opcionales en el PUT.
- `POST /api/events` — webhook firmado HMAC SHA-256, autenticación servicio a
  servicio (no JWT): 500 sin secreto, 401 si falla frescura o firma,
  200 `duplicate` en replay, 202 tipo conocido y encolado, 204 desconocido.

## La frontera (la lección de los capítulos 5 y 6)

Toda la comunicación con el IdP vive en
`packages/microservices-user-service-client/`. Ni task-service ni
billing-service tienen copia local; sus `deps.py` solo llaman a `verify_token`.
tags-service tampoco: su `tags/auth.py` adaptó `verify_token` a un decorator de
vistas planas de Django y traduce la `HTTPException` de FastAPI a `JsonResponse`.

- JWT: firma RS256 verificada con JWKS cacheada (1 h), sin salto de red por
  petición. Con el IdP caído y caché caliente → **200**; con caché fría → 503.
- Opaco: IdP 401 → 401 local; IdP caído → **503** con cómo levantarlo;
  respuesta rara → **502**.
- JWT inválido → 401 **sin ir a la red**. Header malformado → 401 en
  `deps.py`, también sin red.

## Eventos (capítulo 11)

Solo el camino `task.completed` → factura: sin correo y sin RabbitMQ. El evento
se escribe en `outbox_events` **en la misma transacción** que el `PUT` que completa
la tarea; el cartero firma el cuerpo crudo con HMAC SHA-256 y lo entrega por
`POST /api/events`. billing verifica secreto/frescura/firma/replay, encola un
`InvoiceJob` y el worker crea la factura. La idempotencia real es
`bills.event_id UNIQUE`; la memoria de replay es por proceso.

Los secretos deben coincidir: `BILLING_EVENTS_SECRET` en task-service =
`TASK_EVENTS_SECRET` en billing-service. Config adicional:
`BILLING_EVENTS_URL`, `EVENTS_MAX_AGE` (120), `EVENTS_TIMEOUT` (3),
`EVENTS_MAX_ATTEMPTS` (5), `EVENTS_BACKOFF` (`10,30,120`),
`BILLING_CHARGE_PER_TASK` (10.0) e `INVOICE_JOB_MAX_ATTEMPTS` (3).

## RabbitMQ (capítulo 12)

El mismo contrato de colas con un broker real. `QUEUE_BACKEND` decide el transporte
en billing-service: `database` usa la tabla `invoice_jobs`; `rabbitmq` publica en
la cola durable `invoices` con `pika` y el worker hace ack manual. No
toca el outbox ni el webhook HMAC: `dispatch_outbox` sigue siendo HTTP. Los
reintentos se materializan como `invoices.delay.10000` / `.delay.30000` (TTL +
dead-letter) y, agotados los intentos, `invoices.failed`. La idempotencia sigue en
`bills.event_id UNIQUE`.

```bash
cd billing-service && uv add 'pika>=1.3'
docker compose up -d                             # raíz del repo; rabbitmq:4-management
QUEUE_BACKEND=rabbitmq uv run uvicorn app.main:app --port 8002
QUEUE_BACKEND=rabbitmq uv run python -m app.worker
docker exec demo-rabbitmq rabbitmqctl list_queues --quiet name messages_ready messages_unacknowledged
```

Config del broker: `RABBITMQ_HOST` (127.0.0.1), `RABBITMQ_PORT` (5672),
`RABBITMQ_USER`/`RABBITMQ_PASSWORD` (guest/guest), `RABBITMQ_VHOST` (`/`),
`RABBITMQ_QUEUE` (`invoices`) e `INVOICE_JOB_BACKOFF` (`10,30`). Los tests no
necesitan Docker: inyectan un canal falso en `publish()` y `consume_pending()`,
y el conftest fuerza `QUEUE_BACKEND=database` aunque el default de desarrollo
apunte al broker.

## tags-service: Django en el mismo ecosistema

Demo deliberadamente pequeño: mismo token, misma traza, mismo contrato de
errores, pero sin FastAPI. Vistas planas con `@bearer_user` en vez de DRF,
modelo `Tag` con migrations de Django y sqlite propia. Se instalan los mismos
paquetes 1 y 2 en modo editable; `django.request` y `user-service-client` salen
por `configure_logging()` con el `request_id` del middleware. El header
malformado se rechaza antes de ir a la red; opaco → IdP, JWT → verificación
local, con los mismos 401/502/503 de siempre.

```bash
cd tags-service && uv sync
cd tags-service && uv run python manage.py makemigrations tags
cd tags-service && uv run python manage.py migrate
cd tags-service && uv run python manage.py runserver 8003
cd tags-service && uv run pytest -q
```

## Docs de la serie

- `docs/01-estructura-base.html` — capítulo 1: dos servicios y tokens opacos.
- `docs/02-flujo-autenticacion.html` — capítulo 2: el flujo en detalle.
- `docs/03-rate-limit.html` — capítulo 3: el limitador del login.
- `docs/05-modulos-composer.html` — capítulo 5: observabilidad y paquetes UV.
- `docs/06-tercer-servicio.html` — capítulo 6: billing-service y el paquete 2.
- `docs/10-jwt-stateless.html` — capítulo 10: JWT RS256, JWKS y verificación
  local, con todos los comandos `uv` usados.
- `docs/11-colas-y-eventos.html` — capítulo 11: outbox, webhook firmado HMAC,
  reintentos e idempotencia del receptor.
- `docs/12-rabbitmq.html` — capítulo 12: `QUEUE_BACKEND` con pika, colas durable
  con TTL/dead-letter, redelivery y los comandos usados.
- `docs/13-django-tags.html` — extra: cuarto servicio en Django reutilizando
  la frontera del IdP; CRUD de tags, middleware de traza y comandos usados.

El 08 (SSO con formularios/cookies) no se portó: FastAPI no tiene sesiones web
y la identidad ya vivía solo en el IdP. El 09 (resiliencia) queda para después:
los reintentos y el circuit breaker protegen el camino opaco que permanece.

## Tests

```bash
cd user-service && uv run pytest     # 32 tests
cd task-service && uv run pytest     # 33 tests
cd billing-service && uv run pytest  # 34 tests
cd tags-service && uv run pytest     # 18 tests (pytest-django)
```

Los tests no levantan servidores ni tocan la red real: la identidad sale de
overrides, y la frontera se sustituye por stubs (`_http_get` para el opaco,
`jwks._http_get` para la JWKS). Las claves JWT se generan en memoria o en
`tmp_path`. El dispatcher se prueba con un `http_post` falso y el receptor se
firma de verdad con `sign()`; tampoco hace falta billing ni el broker en pie.

## Curls de ejemplo contra tags-service (Django)

Requiere `user-service` en el puerto 8000, `tags-service` en el 8003 y el seed
ejecutado. El token se obtiene del IdP y se reutiliza en todas las llamadas
(recuerda que el rate limit del login es 5/min por cuenta):

```bash
# 1. Login en el IdP -> exporta $TOKEN (equivale a export TOKEN="<token del 201>")
export TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/tokens \
  -H 'Content-Type: application/json' \
  -d '{"email":"ana.torres@example.com","password":"password"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

# 2. Crear -> 201 (user_id lo pone el sistema; X-Request-Id es opcional)
curl -s -X POST http://127.0.0.1:8003/api/tags \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $TOKEN" \
  -H 'X-Request-Id: demo-tags-001' \
  -d '{"name":"FINAL","color":"#ef4444"}'
# {"id": 5, "user_id": 1, "name": "FINAL", "color": "#ef4444", "status": "active", ...}

# 3. Listar los míos -> 200 [...]
curl -s http://127.0.0.1:8003/api/tags \
  -H "Authorization: Bearer $TOKEN"

# 4. Editar parcial (sustituye 1 por el id devuelto al crear) -> 200
curl -i -X PUT http://127.0.0.1:8003/api/tags/1 \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"status":"archived"}'

# 5. Borrar -> 204 (sin cuerpo)
curl -i -X DELETE http://127.0.0.1:8003/api/tags/1 \
  -H "Authorization: Bearer $TOKEN"
```

Para un recorrido automático más completo (incluye los errores 401/403/404/422
y limpia lo que crea), desde `tags-service/` ejecuta `./demo.sh`.