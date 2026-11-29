"""La política de billing: un evento, una factura, por muchas veces que llegue."""

import json
import logging
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config
from app.models import STATUS_PENDING, Bill

log = logging.getLogger("billing-service")


def create_invoice_from_event(db: Session, event_id: str, payload: dict[str, Any]) -> bool:
    user_id = int(payload.get("user_id") or 0)
    if user_id < 1:
        log.warning(
            "Evento sin actor utilizable, no factura %s",
            json.dumps({"event_id": event_id}, ensure_ascii=False),
        )
        return False

    if db.query(Bill).filter(Bill.event_id == event_id).first() is not None:
        log.info(
            "Evento ya facturado (idempotente por event_id) %s",
            json.dumps({"event_id": event_id}, ensure_ascii=False),
        )
        return False

    raw_task_id = payload.get("task_id")
    try:
        task_id = int(raw_task_id) if raw_task_id is not None else None
    except (TypeError, ValueError):
        task_id = None

    bill = Bill(
        user_id=user_id,
        event_id=event_id,
        task_id=task_id,
        task_title=str(payload.get("task_title") or "Tarea"),
        amount=config.BILLING_CHARGE_PER_TASK,
        status=STATUS_PENDING,
    )
    db.add(bill)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        log.info(
            "Duplicación impedida por UNIQUE %s",
            json.dumps({"event_id": event_id}, ensure_ascii=False),
        )
        return False

    log.info(
        "Factura creada desde evento %s",
        json.dumps(
            {"invoice_id": bill.id, "event_id": event_id, "user_id": user_id, "task_id": task_id},
            ensure_ascii=False,
        ),
    )
    return True
