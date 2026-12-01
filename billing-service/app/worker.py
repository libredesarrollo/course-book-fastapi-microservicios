"""Drena la cola invoices: uv run python -m app.worker."""

import json
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app import config
from app.db import SessionLocal
from app.invoicing import create_invoice_from_event
from app.models import InvoiceJob
from demo.microservices.events import events_utcnow

log = logging.getLogger("billing-service")

Handler = Callable[[Session, str, dict[str, Any]], bool]


def run_pending(db: Session, handler: Handler = create_invoice_from_event) -> int:
    now = events_utcnow()
    jobs = (
        db.query(InvoiceJob)
        .filter(InvoiceJob.status == "pending", InvoiceJob.available_at <= now)
        .order_by(InvoiceJob.id)
        .all()
    )
    processed = 0
    for job in jobs:
        job.attempts += 1
        try:
            handler(db, job.event_id, json.loads(job.payload))
        except Exception as exc:
            job.last_error = str(exc)[:500]
            job.status = "failed" if job.attempts >= config.INVOICE_JOB_MAX_ATTEMPTS else "pending"
            delay = [10, 30][min(job.attempts - 1, 1)]
            job.available_at = events_utcnow() + timedelta(seconds=delay)
            log.warning(
                "Job de factura fallido %s",
                json.dumps({"event_id": job.event_id, "attempts": job.attempts}, ensure_ascii=False),
            )
        else:
            job.status = "done"
            job.processed_at = events_utcnow()
            processed += 1
        db.commit()
    return processed


def main() -> None:
    if config.QUEUE_BACKEND == "rabbitmq":
        from app.rabbitmq import consume_pending

        print(f"Jobs procesados desde RabbitMQ: {consume_pending(create_invoice_from_event)}")
        return

    db = SessionLocal()
    try:
        print(f"Jobs procesados: {run_pending(db)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
