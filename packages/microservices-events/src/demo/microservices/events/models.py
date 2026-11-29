"""Las dos tablas del outbox: el evento y el estado de cada entrega."""

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class EventsBase(DeclarativeBase):
    pass


def events_utcnow() -> datetime:
    # Naive en UTC: sqlite no conserva tzinfo.
    return datetime.now(UTC).replace(tzinfo=None)


class OutboxEvent(EventsBase):
    __tablename__ = "outbox_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True)
    type: Mapped[str] = mapped_column(String(100))
    payload: Mapped[str] = mapped_column(Text)
    trace_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=events_utcnow)
    available_at: Mapped[datetime] = mapped_column(DateTime, default=events_utcnow, index=True)


class OutboxDelivery(EventsBase):
    __tablename__ = "outbox_deliveries"
    __table_args__ = (UniqueConstraint("outbox_event_id", "subscriber"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    outbox_event_id: Mapped[int] = mapped_column(ForeignKey("outbox_events.id", ondelete="CASCADE"))
    subscriber: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime, default=events_utcnow, index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


def record(db: Session, type_: str, payload: dict, trace_id: str | None = None) -> OutboxEvent:
    """Se llama dentro de la transacción de negocio: aquí no se hace commit."""
    event = OutboxEvent(
        event_id=str(uuid.uuid4()),
        type=type_,
        payload=json.dumps(payload, ensure_ascii=False),
        trace_id=trace_id,
    )
    db.add(event)
    db.flush()
    return event
