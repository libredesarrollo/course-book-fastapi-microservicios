import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import SessionLocal
from app.invoicing import create_invoice_from_event
from app.main import app
from app.models import Bill, InvoiceJob
from app.queue import enqueue
from app.rabbitmq import FAILED_QUEUE, consume_pending
from demo.microservices.events import sign
from demo.microservices.events.signature import HEADER_ID, HEADER_SIGNATURE, HEADER_TIMESTAMP, HEADER_TYPE

SECRET = "secreto-task-billing-local"
PAYLOAD = {"task_id": 9, "task_title": "Informe", "user_id": 7, "actor": {"id": 7}}


@pytest.fixture(autouse=True)
def rabbit_defaults(monkeypatch):
    monkeypatch.setattr(config, "QUEUE_BACKEND", "database")
    monkeypatch.setattr(config, "INVOICE_JOB_BACKOFF", (10, 30))
    monkeypatch.setattr(config, "INVOICE_JOB_MAX_ATTEMPTS", 3)


class FakeMethod:
    def __init__(self, tag: int) -> None:
        self.delivery_tag = tag


class FakeChannel:
    def __init__(self, messages=()) -> None:
        self.messages = list(messages)
        self.published: list[tuple[str, dict, dict]] = []
        self.acked: list[int] = []
        self.declared: list[tuple[str, dict]] = []
        self._tag = 0

    def exchange_declare(self, **kwargs) -> None:
        self.declared.append(("exchange", kwargs))

    def queue_declare(self, **kwargs) -> None:
        self.declared.append(("queue", kwargs))

    def queue_bind(self, **kwargs) -> None:
        self.declared.append(("bind", kwargs))

    def basic_qos(self, **kwargs) -> None:
        pass

    def basic_publish(self, exchange, routing_key, body, properties) -> None:
        self.published.append((routing_key, json.loads(body), dict(properties.headers)))

    def basic_get(self, queue, auto_ack):
        if not self.messages:
            return None, None, None
        headers, body = self.messages.pop(0)
        self._tag += 1
        return FakeMethod(self._tag), SimpleNamespace(headers=headers), body

    def basic_ack(self, delivery_tag) -> None:
        self.acked.append(delivery_tag)


class FakeConnection:
    def __init__(self, channel: FakeChannel) -> None:
        self._channel = channel
        self.closed = False

    def channel(self) -> FakeChannel:
        return self._channel

    def close(self) -> None:
        self.closed = True


def _message(event_id: str = "evt-rabbit", attempts: int = 0) -> tuple[dict, bytes]:
    envelope = {"event_id": event_id, "payload": PAYLOAD}
    body = json.dumps(envelope, ensure_ascii=False).encode()
    return {"event_id": event_id, "attempts": attempts}, body


def _rows(model):
    with SessionLocal() as db:
        return list(db.query(model).all())


def _post_webhook(client: TestClient, event_id: str):
    envelope = {
        "event_id": event_id,
        "type": "task.completed",
        "occurred_at": "2026-11-29T00:00:00+00:00",
        "payload": PAYLOAD,
    }
    body = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {
        HEADER_SIGNATURE: sign(body, SECRET),
        HEADER_ID: event_id,
        HEADER_TYPE: "task.completed",
        HEADER_TIMESTAMP: str(int(time.time())),
    }
    return client.post("/api/events", content=body, headers=headers)


def test_encolar_en_rabbitmq_no_crea_job_local(monkeypatch):
    monkeypatch.setattr(config, "QUEUE_BACKEND", "rabbitmq")
    channel = FakeChannel()
    conn = FakeConnection(channel)
    with SessionLocal() as db:
        enqueue(db, "evt-r1", PAYLOAD, connection_factory=lambda: conn)

    assert _rows(InvoiceJob) == []
    assert channel.published[0][0] == config.RABBITMQ_QUEUE
    assert channel.published[0][1] == {"event_id": "evt-r1", "payload": PAYLOAD}
    assert channel.published[0][2]["attempts"] == 0
    assert conn.closed
    declared = [kwargs["queue"] for kind, kwargs in channel.declared if kind == "queue"]
    assert config.RABBITMQ_QUEUE in declared
    assert f"{config.RABBITMQ_QUEUE}.delay.10000" in declared


def test_webhook_publica_cuando_el_backend_es_rabbitmq(monkeypatch):
    monkeypatch.setattr(config, "QUEUE_BACKEND", "rabbitmq")
    captured: list[tuple[bytes, str]] = []
    monkeypatch.setattr(
        "app.queue.publish",
        lambda body, event_id, **kwargs: captured.append((body, event_id)),
    )

    with TestClient(app) as client:
        response = _post_webhook(client, "evt-hook")

    assert response.status_code == 202
    assert captured[0][1] == "evt-hook"
    assert json.loads(captured[0][0])["payload"] == PAYLOAD
    assert _rows(InvoiceJob) == []


def test_worker_confirma_y_crea_la_factura():
    headers, body = _message()
    channel = FakeChannel([(headers, body)])
    conn = FakeConnection(channel)

    assert consume_pending(create_invoice_from_event, connection_factory=lambda: conn) == 1
    assert channel.acked == [1]
    assert conn.closed
    bills = _rows(Bill)
    assert len(bills) == 1
    assert bills[0].event_id == "evt-rabbit"


def test_fallo_publica_en_la_cola_de_espera():
    headers, body = _message()
    channel = FakeChannel([(headers, body)])

    def boom(db, event_id, payload):
        raise RuntimeError("boom")

    assert consume_pending(boom, connection_factory=lambda: FakeConnection(channel)) == 0
    assert channel.published[0][0] == "invoices.delay.10000"
    assert channel.published[0][2]["attempts"] == 1
    assert channel.acked == [1]


def test_agotar_intentos_manda_a_failed(monkeypatch):
    monkeypatch.setattr(config, "INVOICE_JOB_MAX_ATTEMPTS", 2)
    headers, body = _message(attempts=1)
    channel = FakeChannel([(headers, body)])

    def boom(db, event_id, payload):
        raise RuntimeError("boom")

    consume_pending(boom, connection_factory=lambda: FakeConnection(channel))
    assert channel.published[0][0] == FAILED_QUEUE
    assert channel.published[0][2]["attempts"] == 2


def test_redelivery_no_duplica_la_factura():
    headers, body = _message()
    channel = FakeChannel([(headers, body), (headers, body)])

    assert consume_pending(create_invoice_from_event, connection_factory=lambda: FakeConnection(channel)) == 2
    assert channel.acked == [1, 2]
    assert len(_rows(Bill)) == 1
