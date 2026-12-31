import json

import pytest

from tags.models import Tag
from tests.conftest import ANN, StubResponse, auth


def body(client, method: str, path: str, payload: dict):
    return method(
        path,
        data=json.dumps(payload),
        content_type="application/json",
        **auth(),
    )


@pytest.mark.django_db
def test_crear_y_listar_tags(client):
    created = body(client, client.post, "/api/tags", {"name": "Importante", "color": "#ff0000"})

    assert created.status_code == 201
    assert created.json()["user_id"] == ANN["id"]
    assert created.json()["name"] == "Importante"
    assert created.json()["color"] == "#ff0000"
    assert created.json()["status"] == "active"
    assert "created_at" in created.json() and "updated_at" in created.json()

    listing = client.get("/api/tags", **auth())
    assert listing.status_code == 200
    assert [tag["name"] for tag in listing.json()] == ["Importante"]


@pytest.mark.django_db
def test_el_cliente_no_puede_inyectar_user_id(client):
    created = body(client, client.post, "/api/tags", {"name": "Mío", "user_id": 999})

    assert created.status_code == 201
    assert created.json()["user_id"] == ANN["id"]


@pytest.mark.django_db
def test_status_invalido_es_422(client):
    response = body(client, client.post, "/api/tags", {"name": "X", "status": "borrado"})

    assert response.status_code == 422
    assert "status debe ser uno de" in response.json()["detail"]


@pytest.mark.django_db
def test_nombre_vacio_y_cuerpo_roto_son_422(client):
    vacio = body(client, client.post, "/api/tags", {"name": "   "})
    assert vacio.status_code == 422

    roto = client.post(
        "/api/tags", data="{no json", content_type="application/json", **auth()
    )
    assert roto.status_code == 422
    assert roto.json()["detail"] == "Cuerpo JSON inválido"


@pytest.mark.django_db
def test_detalle_y_actualizacion_parcial(client):
    created = body(client, client.post, "/api/tags", {"name": "Original"})
    tag_id = created.json()["id"]

    shown = client.get(f"/api/tags/{tag_id}", **auth())
    assert shown.status_code == 200
    assert shown.json()["name"] == "Original"

    updated = body(client, client.put, f"/api/tags/{tag_id}", {"status": "archived"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Original"
    assert updated.json()["status"] == "archived"


@pytest.mark.django_db
def test_ajeno_es_403(client, monkeypatch):
    tag = Tag.objects.create(user_id=ANN["id"], name="Mío")
    monkeypatch.setattr(
        "demo.microservices.user_service_client._http_get",
        lambda url, headers: StubResponse(200, {**ANN, "id": 8}),
    )

    response = client.get(f"/api/tags/{tag.id}", **auth())

    assert response.status_code == 403
    assert response.json()["detail"] == "No es tu tag"


@pytest.mark.django_db
def test_inexistente_es_404(client):
    response = client.get("/api/tags/9999", **auth())

    assert response.status_code == 404
    assert response.json()["detail"] == "Tag no encontrado"


@pytest.mark.django_db
def test_borrar_devuelve_204_y_ya_no_se_lista(client):
    created = body(client, client.post, "/api/tags", {"name": "Temporal"})
    tag_id = created.json()["id"]

    deleted = client.delete(f"/api/tags/{tag_id}", **auth())
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert Tag.objects.count() == 0


@pytest.mark.django_db
def test_el_listado_solo_muestra_los_propios(client):
    Tag.objects.create(user_id=ANN["id"], name="Propio")
    Tag.objects.create(user_id=8, name="Ajeno")

    listing = client.get("/api/tags", **auth())

    assert listing.status_code == 200
    assert [tag["name"] for tag in listing.json()] == ["Propio"]
