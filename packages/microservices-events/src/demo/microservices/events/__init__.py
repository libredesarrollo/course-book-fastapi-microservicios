"""Outbox y webhooks firmados: el mecanismo, sin la política de negocio.

Los subscriptores, los secretos y lo que se hace con cada evento lo declara
cada aplicación. Aquí solo están las piezas repetibles: firmar y verificar el
cuerpo crudo, grabar el evento en la misma transacción, distribuirlo con
reintentos y marcar los eventos ya vistos en el receptor.
"""

from .models import EventsBase, OutboxDelivery, OutboxEvent, events_utcnow, record
from .seen import SeenEvents
from .signature import sign, verify

__all__ = [
    "EventsBase",
    "OutboxDelivery",
    "OutboxEvent",
    "SeenEvents",
    "events_utcnow",
    "record",
    "sign",
    "verify",
]
