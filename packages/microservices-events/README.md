# microservices-events

Mecanismo de eventos de la serie: outbox en la base local, webhook firmado con HMAC,
reintentos con backoff y anti-replay en el receptor. No sabe qué es `task.completed`
ni qué factura se crea al recibirlo: esa política vive en cada servicio.

```python
from demo.microservices.events import EventsBase, SeenEvents, record, sign, verify
from demo.microservices.events.dispatcher import dispatch_pending
from demo.microservices.events.receiver import verify_event
```

`EventsBase.metadata.create_all(engine)` crea `outbox_events` y `outbox_deliveries`
en la base del productor. `record()` se llama dentro de la transacción de negocio
y no hace commit. `dispatch_pending()` entrega a los subscriptores que declare
la aplicación. `verify_event()` valida el cuerpo crudo, la frescura y el replay
antes de que la ruta del receptor haga nada.

Config por entorno: `EVENTS_TIMEOUT` (3), `EVENTS_MAX_ATTEMPTS` (5),
`EVENTS_BACKOFF` (`10,30,120`) y `EVENTS_MAX_AGE` (120, en el receptor).
