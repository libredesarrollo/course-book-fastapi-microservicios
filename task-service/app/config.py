import os


# sqlite de este servicio; en tests, DATABASE_URL=sqlite:///:memory:
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///database.sqlite")

# Dónde vive el IdP y su timeout lo lee el paquete
# microservices-user-service-client del entorno (USER_SERVICE_URL,
# HTTP_TIMEOUT_SECONDS).

# La única referencia a billing es declarativa: el paquete de eventos solo
# sabe firmar y entregar, no conoce a quién va dirigido.
BILLING_EVENTS_URL = os.environ.get("BILLING_EVENTS_URL", "http://127.0.0.1:8002/api/events")
BILLING_EVENTS_SECRET = os.environ.get("BILLING_EVENTS_SECRET", "TEST")

SUBSCRIBERS = {
    "billing": {
        "url": BILLING_EVENTS_URL,
        "secret": BILLING_EVENTS_SECRET,
        "events": ["task.completed"],
    }
}
