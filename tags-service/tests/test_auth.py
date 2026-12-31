import uuid

import httpx2
import pytest

from demo.microservices.observability import request_id
from tests.conftest import StubResponse, auth


def test_health_no_pide_autenticacion_ni_toca_la_bd(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "tags-service"
    assert "timestamp" in response.json()


def test_header_malformado_es_401_sin_llamar_al_idp(client, idp_ana):
    for header in ({}, {"HTTP_AUTHORIZATION": "Basic abc"}, {"HTTP_AUTHORIZATION": "Bearer "}):
        response = client.get("/api/tags", **header)
        assert response.status_code == 401
        assert response.json()["detail"] == "Token no presentado o malformado"
    assert idp_ana == []


def test_401_del_idp_es_401_local(client, monkeypatch):
    monkeypatch.setattr(
        "demo.microservices.user_service_client._http_get",
        lambda url, headers: StubResponse(401),
    )

    response = client.get("/api/tags", **auth())

    assert response.status_code == 401
    assert response.json()["detail"] == "Token inválido o expirado"


def test_idp_caido_es_503(client, monkeypatch):
    def caido(url, headers):
        raise httpx2.ConnectError("connection refused")

    monkeypatch.setattr("demo.microservices.user_service_client._http_get", caido)

    response = client.get("/api/tags", **auth())

    assert response.status_code == 503
    assert "user-service" in response.json()["detail"]
    assert "uvicorn" in response.json()["detail"]


def test_respuesta_rara_del_idp_es_502(client, monkeypatch):
    monkeypatch.setattr(
        "demo.microservices.user_service_client._http_get",
        lambda url, headers: StubResponse(500),
    )

    response = client.get("/api/tags", **auth())

    assert response.status_code == 502
    assert "Respuesta inesperada" in response.json()["detail"]


def test_jwt_invalido_se_rechaza_sin_red(client, idp_ana):
    response = client.get("/api/tags", **auth("falso.jwt.token"))

    assert response.status_code == 401
    assert response.json()["detail"] == "Token inválido o expirado"
    assert idp_ana == []


@pytest.mark.django_db
def test_el_request_id_del_cliente_llega_al_idp_y_a_la_respuesta(client, idp_ana):
    response = client.get(
        "/api/tags", headers={"X-Request-Id": "traza-django-001"}, **auth()
    )

    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "traza-django-001"
    assert idp_ana[0]["X-Request-Id"] == "traza-django-001"


@pytest.mark.django_db
def test_el_request_id_generado_se_limpia_al_salir(client, idp_ana):
    response = client.get("/api/tags", **auth())

    rid = response.headers["X-Request-Id"]
    assert uuid.UUID(rid).version == 4
    assert idp_ana[0]["X-Request-Id"] == rid
    assert request_id.get() is None


def test_el_request_id_llega_al_warning_de_la_frontera(client, monkeypatch, caplog):
    def caido(url, headers):
        raise httpx2.ConnectError("connection refused")

    monkeypatch.setattr("demo.microservices.user_service_client._http_get", caido)

    with caplog.at_level("WARNING", logger="user-service-client"):
        client.get(
            "/api/tags", headers={"X-Request-Id": "traza-django-002"}, **auth()
        )

    records = [r for r in caplog.records if "user-service unreachable" in r.getMessage()]
    assert records
    assert all(r.request_id == "traza-django-002" for r in records)
