import pytest

ANN = {"id": 7, "name": "Ana Torres", "email": "ana.torres@example.com"}


class StubResponse:
    def __init__(self, status_code: int, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


@pytest.fixture(autouse=True)
def idp_ana(monkeypatch):
    """Toda petición autenticada resuelve como Ana sin salir a la red."""
    calls: list[dict] = []

    def fake(url, headers):
        calls.append(headers)
        return StubResponse(200, ANN)

    monkeypatch.setattr("demo.microservices.user_service_client._http_get", fake)
    return calls


def auth(token: str = "opaco") -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}
