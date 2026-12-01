"""Un solo sitio para encolar la factura: el backend lo decide el entorno."""

import json
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app import config
from app.models import InvoiceJob
from app.rabbitmq import publish
from demo.microservices.events import events_utcnow


def enqueue(
    db: Session,
    event_id: str,
    payload: dict[str, Any],
    *,
    connection_factory: Callable[[], Any] | None = None,
) -> None:
    if config.QUEUE_BACKEND == "rabbitmq":
        body = json.dumps({"event_id": event_id, "payload": payload}, ensure_ascii=False).encode()
        publish(body, event_id, connection_factory=connection_factory)
        return

    db.add(
        InvoiceJob(
            event_id=event_id,
            payload=json.dumps(payload, ensure_ascii=False),
            status="pending",
            attempts=0,
            available_at=events_utcnow(),
        )
    )
    db.commit()
