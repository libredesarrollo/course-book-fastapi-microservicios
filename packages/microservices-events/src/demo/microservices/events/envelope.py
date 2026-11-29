"""El cuerpo que se firma es exactamente el bytes que viaja en el POST."""

import json
from datetime import UTC

from .models import OutboxEvent


def manifest(event: OutboxEvent) -> dict:
    return {
        "event_id": event.event_id,
        "type": event.type,
        "occurred_at": event.occurred_at.replace(tzinfo=UTC).isoformat(),
        "payload": json.loads(event.payload),
    }


def body_for(event: OutboxEvent) -> bytes:
    return json.dumps(manifest(event), ensure_ascii=False, separators=(",", ":")).encode()
