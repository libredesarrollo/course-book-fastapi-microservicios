"""El cartero: reparte el outbox a cada subscriptor, con su propio reloj.

Un receptor caído pesa como retraso, no como pérdida: la entrega queda pending
con `available_at` en el futuro y vuelve a su hora. No hay circuit breaker aquí
porque el reintento lo decide la fila, no la llamada HTTP.
"""

import json
import logging
from collections.abc import Callable
from datetime import UTC, timedelta
from typing import Any

import httpx2
from sqlalchemy.orm import Session

from . import config
from .envelope import body_for
from .models import OutboxDelivery, OutboxEvent, events_utcnow
from .signature import HEADER_ID, HEADER_SIGNATURE, HEADER_TIMESTAMP, HEADER_TYPE, sign

log = logging.getLogger("events")

HttpPost = Callable[[str, bytes, dict[str, str], float], Any]


def _http_post(url: str, body: bytes, headers: dict[str, str], timeout: float) -> httpx2.Response:
    with httpx2.Client(timeout=timeout) as http:
        return http.post(url, content=body, headers=headers)


def _backoff_seconds(attempt: int) -> int:
    steps = config.BACKOFF
    return steps[min(max(0, attempt - 1), len(steps) - 1)]


def _ensure_delivery(db: Session, event: OutboxEvent, name: str, now: Any) -> OutboxDelivery:
    delivery = (
        db.query(OutboxDelivery)
        .filter(
            OutboxDelivery.outbox_event_id == event.id,
            OutboxDelivery.subscriber == name,
        )
        .first()
    )
    if delivery is None:
        delivery = OutboxDelivery(
            outbox_event_id=event.id,
            subscriber=name,
            status="pending",
            attempts=0,
            available_at=now,
        )
        db.add(delivery)
        db.flush()
    return delivery


def _record_failure(
    db: Session,
    delivery: OutboxDelivery,
    event: OutboxEvent,
    name: str,
    reason: str,
    now: Any,
) -> None:
    delivery.status = "failed" if delivery.attempts >= config.MAX_ATTEMPTS else "pending"
    delivery.available_at = now + timedelta(seconds=_backoff_seconds(delivery.attempts))
    delivery.last_error = reason[:500]
    if delivery.status == "failed":
        log.error(
            "Outbox: agotados los reintentos de entrega %s",
            json.dumps(
                {"subscriber": name, "event_id": event.event_id, "last_error": delivery.last_error},
                ensure_ascii=False,
            ),
        )


def _deliver_to(
    db: Session,
    event: OutboxEvent,
    name: str,
    subscriber: dict,
    delivery: OutboxDelivery,
    http_post: HttpPost,
    now_fn: Callable[[], Any],
) -> bool:
    now = now_fn()
    delivery.attempts += 1
    body = body_for(event)
    headers = {
        HEADER_SIGNATURE: sign(body, str(subscriber.get("secret") or "")),
        HEADER_ID: event.event_id,
        HEADER_TYPE: event.type,
        HEADER_TIMESTAMP: str(int(now.replace(tzinfo=UTC).timestamp())),
        "X-Request-Id": event.trace_id or "",
        "Content-Type": "application/json",
    }
    try:
        response = http_post(str(subscriber["url"]), body, headers, float(config.TIMEOUT))
    except (httpx2.ConnectError, httpx2.ConnectTimeout) as exc:
        _record_failure(db, delivery, event, name, f"Conexión fallida: {exc}", now)
        return False

    if 200 <= response.status_code < 300:
        delivery.status = "delivered"
        delivery.delivered_at = now
        delivery.last_error = None
        return True

    error = getattr(response, "text", "") or ""
    _record_failure(db, delivery, event, name, f"HTTP {response.status_code}: {error[:256]}", now)
    return False


def dispatch_pending(
    db: Session,
    subscribers: dict[str, dict],
    *,
    limit: int = 50,
    http_post: HttpPost | None = None,
    now_fn: Callable[[], Any] | None = None,
) -> int:
    """Devuelve entregas hechas: un evento a dos receptores cuenta dos."""
    post = http_post or _http_post
    now_fn = now_fn or events_utcnow
    delivered = 0
    events = (
        db.query(OutboxEvent)
        .filter(OutboxEvent.available_at <= now_fn())
        .order_by(OutboxEvent.occurred_at)
        .limit(max(1, limit))
        .all()
    )

    for event in events:
        for name, subscriber in subscribers.items():
            if event.type not in subscriber.get("events", []) or not subscriber.get("url"):
                continue
            delivery = _ensure_delivery(db, event, name, now_fn())
            if delivery.status == "pending" and delivery.available_at <= now_fn():
                if _deliver_to(db, event, name, subscriber, delivery, post, now_fn):
                    delivered += 1
            db.commit()

    return delivered
