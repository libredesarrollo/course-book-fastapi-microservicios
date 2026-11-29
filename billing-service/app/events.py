from app import config
from demo.microservices.events import SeenEvents

# Por proceso, igual que el limitador del login: la garantía de una sola
# factura no vive aquí, vive en el UNIQUE de bills.event_id.
seen = SeenEvents(ttl_seconds=2 * config.EVENTS_MAX_AGE)
