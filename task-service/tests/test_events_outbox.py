import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2

from app.db import SessionLocal
from app.models import Task
from demo.microservices.events import OutboxDelivery, OutboxEvent, record
from demo.microservices.events import dispatcher
from demo.microservices.events.signature import HEADER_ID, HEADER_SIGNATURE, HEADER_TIMESTAMP, HEADER_TYPE, verify
from tests.conftest import ANN, clear_outbox, client_for, seed_tasks

SUBSCRIBERS = {
    "billing": {
        "url": "http://127.0.0.1:8002/api/events",
        "secret": "secreto-task-billing-local",
        "events": ["task.completed"],
    }
}


def _events() -> list[dict]:
    db = SessionLocal()
    try:
        return [
            {
                "event_id": event.event_id,
                "type": event.type,
                "payload": json.loads(event.payload),
                "trace_id": event.trace_id,
            }
            for event in db.query(OutboxEvent).all()
        ]
    finally:
        db.close()


def _deliveries() -> list[OutboxDelivery]:
    db = SessionLocal()
    try:
        return [
            {
                "subscriber": row.subscriber,
                "status": row.status,
                "attempts": row.attempts,
                "available_at": row.available_at,
                "last_error": row.last_error,
            }
            for row in db.query(OutboxDelivery).all()
        ]
    finally:
        db.close()


def _task_status(task_id: int) -> str:
    db = SessionLocal()
    try:
        return str(db.get(Task, task_id).status)
    finally:
        db.close()


def test_completar_emite_un_solo_evento_con_la_traza():
    clear_outbox()
    seed_tasks((7, "Informe", "pending"))
    with client_for(ANN) as client:
        first = client.put("/api/tasks/1", json={"status": "completed"}, headers={"X-Request-Id": "traza-11"})
        repeated = client.put("/api/tasks/1", json={"status": "completed"})

    assert first.status_code == 200 and repeated.status_code == 200
    events = _events()
    assert len(events) == 1
    assert events[0]["type"] == "task.completed"
    assert events[0]["trace_id"] == "traza-11"
    assert events[0]["payload"]["task_id"] == 1
    assert events[0]["payload"]["task_title"] == "Informe"
    assert events[0]["payload"]["user_id"] == 7
    assert events[0]["payload"]["actor"]["id"] == 7


def test_si_se_revierte_la_transaccion_no_queda_evento():
    clear_outbox()
    seed_tasks((7, "Informe", "pending"))
    from app.completion import complete_task

    db = SessionLocal()
    try:
        complete_task(db, db.get(Task, 1), ANN, None)
        db.rollback()
    finally:
        db.close()

    assert _events() == []
    assert _task_status(1) == "pending"


def test_despachador_firma_el_cuerpo_exacto_y_marca_la_entrega():
    clear_outbox()
    db = SessionLocal()
    try:
        record(db, "task.completed", {"task_id": 1, "user_id": 7}, "traza-11")
        db.commit()
    finally:
        db.close()

    calls: list[tuple[Any, ...]] = []

    def fake_post(url: str, body: bytes, headers: dict[str, str], timeout: float) -> httpx2.Response:
        calls.append((url, body, headers, timeout))
        return httpx2.Response(202, json={"received": True})

    with SessionLocal() as db:
        delivered = dispatcher.dispatch_pending(db, SUBSCRIBERS, http_post=fake_post)

    assert delivered == 1
    assert len(calls) == 1
    url, body, headers, timeout = calls[0]
    assert url == "http://127.0.0.1:8002/api/events"
    assert timeout == dispatcher.config.TIMEOUT
    assert verify(body, headers[HEADER_SIGNATURE], SUBSCRIBERS["billing"]["secret"])
    envelope = json.loads(body)
    assert envelope["event_id"] == _events()[0]["event_id"]
    assert envelope["payload"] == {"task_id": 1, "user_id": 7}
    assert headers[HEADER_ID] == envelope["event_id"]
    assert headers[HEADER_TYPE] == "task.completed"
    assert int(headers[HEADER_TIMESTAMP]) > 0
    assert headers["X-Request-Id"] == "traza-11"
    assert _deliveries()[0]["status"] == "delivered"
    assert _deliveries()[0]["attempts"] == 1


def test_receptor_caido_queda_pendiente_con_backoff_y_vuelve():
    clear_outbox()
    with SessionLocal() as db:
        record(db, "task.completed", {"task_id": 1, "user_id": 7})
        db.commit()

    first_now = datetime.now(UTC).replace(tzinfo=None)
    attempts: list[int] = []

    def flaky(url: str, body: bytes, headers: dict[str, str], timeout: float) -> httpx2.Response:
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx2.ConnectError("billing caído")
        return httpx2.Response(202)

    with SessionLocal() as db:
        assert dispatcher.dispatch_pending(db, SUBSCRIBERS, http_post=flaky, now_fn=lambda: first_now) == 0
        delivery = _deliveries()[0]
        assert delivery["status"] == "pending"
        assert delivery["attempts"] == 1
        assert delivery["available_at"] == first_now + timedelta(seconds=10)
        assert "Conexión fallida" in delivery["last_error"]

        later = first_now + timedelta(seconds=11)
        assert dispatcher.dispatch_pending(db, SUBSCRIBERS, http_post=flaky, now_fn=lambda: later) == 1
        delivery = _deliveries()[0]
        assert delivery["status"] == "delivered"
        assert delivery["attempts"] == 2


def test_agotar_reintentos_marca_fallado_sin_tumbar_el_despacho(monkeypatch):
    monkeypatch.setattr(dispatcher.config, "MAX_ATTEMPTS", 2)
    clear_outbox()
    with SessionLocal() as db:
        record(db, "task.completed", {"task_id": 1, "user_id": 7})
        db.commit()

    now = datetime.now(UTC).replace(tzinfo=None)
    fail = lambda url, body, headers, timeout: httpx2.Response(500, text="boom")

    with SessionLocal() as db:
        dispatcher.dispatch_pending(db, SUBSCRIBERS, http_post=fail, now_fn=lambda: now)
        dispatcher.dispatch_pending(db, SUBSCRIBERS, http_post=fail, now_fn=lambda: now + timedelta(seconds=31))

    delivery = _deliveries()[0]
    assert delivery["status"] == "failed"
    assert delivery["attempts"] == 2
    assert "HTTP 500" in delivery["last_error"]


def test_evento_sin_subscriptor_no_crea_entregas():
    clear_outbox()
    with SessionLocal() as db:
        record(db, "otro.evento", {"task_id": 1})
        db.commit()

    def unexpected(url, body, headers, timeout):
        raise AssertionError("no debió llamar al webhook")

    with SessionLocal() as db:
        assert dispatcher.dispatch_pending(db, SUBSCRIBERS, http_post=unexpected) == 0
    assert _deliveries() == []
