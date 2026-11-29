import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app import config
from app.db import get_db
from app.events import seen
from app.models import InvoiceJob
from demo.microservices.events import events_utcnow
from demo.microservices.events.receiver import verify_event

router = APIRouter(prefix="/api", tags=["events"])


@router.post("/events")
async def receive_event(request: Request, db: Session = Depends(get_db)) -> Response:
    context = await verify_event(request, config.TASK_EVENTS_SECRET, seen, config.EVENTS_MAX_AGE)
    event_id = context["event_id"]

    if context["duplicate"]:
        return JSONResponse(
            {"received": True, "event_id": event_id, "status": "duplicate"}, status_code=200
        )

    if context["type"] != "task.completed":
        return Response(status_code=204)

    db.add(
        InvoiceJob(
            event_id=event_id,
            payload=json.dumps(context["payload"], ensure_ascii=False),
            status="pending",
            attempts=0,
            available_at=events_utcnow(),
        )
    )
    db.commit()
    return JSONResponse({"received": True, "event_id": event_id}, status_code=202)
