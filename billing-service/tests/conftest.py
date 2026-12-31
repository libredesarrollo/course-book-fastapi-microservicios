import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import Base, engine, SessionLocal
from app.deps import get_current_user
from app.events import seen
from app.main import app
from app.models import Bill, InvoiceJob

ANN = {"id": 7, "name": "Ana Torres", "email": "ana.torres@example.com"}


@pytest.fixture(autouse=True)
def clean_overrides():
    # Cada test arranca sin override: nadie arrastra identidad del anterior.
    app.dependency_overrides.pop(get_current_user, None)
    yield


def seed_bills(*specs: tuple[int, str, float, str]) -> None:
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        session.query(Bill).delete()
        for user_id, task_title, amount, status in specs:
            session.add(Bill(user_id=user_id, task_title=task_title, amount=amount, status=status))
        session.commit()
    finally:
        session.close()


def clear_event_data() -> None:
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        session.query(InvoiceJob).delete()
        session.query(Bill).delete()
        session.commit()
    finally:
        session.close()


@pytest.fixture(autouse=True)
def queue_backend_database(monkeypatch):
    # La suite nunca necesita el broker, aunque el default de dev sea rabbitmq.
    monkeypatch.setattr(config, "QUEUE_BACKEND", "database")


@pytest.fixture(autouse=True)
def events_secret(monkeypatch):
    # El entorno de tests no define la clave; cada test la tiene garantizada
    # salvo el que la vacía a propósito para comprobar el 500.
    monkeypatch.setattr(config, "TASK_EVENTS_SECRET", "secreto-task-billing-local")


@pytest.fixture(autouse=True)
def clean_events():
    seen.clear()
    clear_event_data()
    yield
    seen.clear()


def client_for(user: dict) -> TestClient:
    def override() -> dict:
        return user

    app.dependency_overrides[get_current_user] = override
    return TestClient(app)
