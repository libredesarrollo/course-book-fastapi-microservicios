import json
import time

import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import SessionLocal
from app.events import seen
from app.invoicing import create_invoice_from_event
from app.main import app
from app.models import Bill, InvoiceJob
from app.worker import run_pending
from demo.microservices.events import sign
from demo.microservices.events.signature import HEADER_ID, HEADER_SIGNATURE, HEADER_TIMESTAMP, HEADER_TYPE

SECRET = "secreto-task-billing-local"
PAYLOAD = {"task_id": 1, "task_title": "Informe", "user_id": 7, "actor": {"id": 7}}


def _post(
    client: TestClient,
    event_id: str = "evt-1",
    payload: dict | None = None,
    event_type: str = "task.completed",
    secret: str = SECRET,
    timestamp: int | None = None,
) -> object:
    envelope = {
        "event_id": event_id,
        "type": event_type,
        "occurred_at": "2026-11-25T00:00:00+00:00",
        "payload": PAYLOAD if payload is None else payload,
    }
    body = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {
        HEADER_SIGNATURE: sign(body, secret),
        HEADER_ID: event_id,
        HEADER_TYPE: event_type,
        HEADER_TIMESTAMP: str(int(time.time()) if timestamp is None else timestamp),
    }
    return client.post("/api/events", content=body, headers=headers)


def _rows(model):
    with SessionLocal() as db:
        return list(db.query(model).all())


def test_receptor_sin_secreto_es_500(monkeypatch):
    monkeypatch.setattr(config, "TASK_EVENTS_SECRET", "")
    with TestClient(app) as client:
        response = _post(client)
    assert response.status_code == 500
    assert response.json()["detail"] == "Receptor no configurado"


def test_evento_fuera_de_ventana_es_401():
    with TestClient(app) as client:
        response = _post(client, timestamp=int(time.time()) - 1000)
    assert response.status_code == 401
    assert response.json()["detail"] == "Evento fuera de la ventana de frescura"


def test_firma_invalida_es_401():
    with TestClient(app) as client:
        response = _post(client, secret="otro-secreto")
    assert response.status_code == 401
    assert response.json()["detail"] == "Firma de evento inválida"


def test_tipo_desconocido_es_204_y_no_encola():
    with TestClient(app) as client:
        response = _post(client, event_type="otro.evento")
    assert response.status_code == 204
    assert _rows(InvoiceJob) == []


def test_conocido_202_y_reenvio_200_duplicate():
    with TestClient(app) as client:
        first = _post(client)
        again = _post(client)

    assert first.status_code == 202
    assert first.json() == {"received": True, "event_id": "evt-1"}
    assert again.status_code == 200
    assert again.json() == {"received": True, "event_id": "evt-1", "status": "duplicate"}
    assert len(_rows(InvoiceJob)) == 1


def test_worker_crea_la_factura_y_el_evento_repetido_no_duplica():
    with TestClient(app) as client:
        assert _post(client).status_code == 202

    with SessionLocal() as db:
        assert run_pending(db) == 1

    bills = _rows(Bill)
    assert len(bills) == 1
    assert bills[0].user_id == 7
    assert bills[0].event_id == "evt-1"
    assert bills[0].task_id == 1
    assert bills[0].task_title == "Informe"
    assert bills[0].amount == config.BILLING_CHARGE_PER_TASK

    # Otra corrida del job (at-least-once) con la memoria de replay ya limpia.
    with SessionLocal() as db:
        assert create_invoice_from_event(db, "evt-1", PAYLOAD) is False
    assert len(_rows(Bill)) == 1


def test_si_la_memoria_de_replay_se_pierde_el_unique_sigue_valiendo():
    with TestClient(app) as client:
        assert _post(client).status_code == 202
        seen.clear()
        assert _post(client).status_code == 202
    assert len(_rows(InvoiceJob)) == 2

    with SessionLocal() as db:
        assert run_pending(db) == 2
    assert len(_rows(Bill)) == 1


@pytest.mark.parametrize("payload", [{"task_id": 1}, {"user_id": 0}])
def test_evento_sin_actor_no_factura(payload):
    with TestClient(app) as client:
        assert _post(client, payload=payload).status_code == 202

    with SessionLocal() as db:
        assert run_pending(db) == 1
    assert _rows(Bill) == []
