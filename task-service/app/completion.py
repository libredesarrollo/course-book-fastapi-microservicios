"""El pasillo de completar una tarea: negocio y evento en la misma transacción."""

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models import STATUS_COMPLETED, Task
from demo.microservices.events import record

log = logging.getLogger("task-service")


def complete_task(
    db: Session,
    task: Task,
    actor: dict[str, Any],
    trace_id: str | None,
    title: str | None = None,
) -> bool:
    """Idempotente: un PUT repetido sobre una completada no re-emite."""
    if task.status == STATUS_COMPLETED:
        return False

    if title is not None:
        task.title = title
    task.status = STATUS_COMPLETED
    record(
        db,
        "task.completed",
        {
            "task_id": task.id,
            "task_title": task.title,
            "user_id": task.user_id,
            "actor": actor,
        },
        trace_id,
    )
    log.info(
        "Tarea completada; evento en el outbox %s",
        json.dumps({"task_id": task.id, "user_id": task.user_id, "trace_id": trace_id}, ensure_ascii=False),
    )
    return True
