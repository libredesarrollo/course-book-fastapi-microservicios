"""Adaptador de la frontera del IdP a vistas planas de Django."""

import json
from functools import wraps
from typing import Any, Callable

from django.http import HttpRequest, HttpResponse, JsonResponse
from fastapi import HTTPException

from demo.microservices.user_service_client import verify_token


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(detail)


def bearer_user(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    @wraps(view)
    def wrapped(request: HttpRequest, *args, **kwargs) -> HttpResponse:
        parts = request.META.get("HTTP_AUTHORIZATION", "").split(" ", 1)
        # El header malformado se rechaza aquí, sin llamar al IdP.
        if len(parts) != 2 or parts[0] != "Bearer" or not parts[1].strip():
            return JsonResponse({"detail": "Token no presentado o malformado"}, status=401)
        try:
            request.identity = verify_token(parts[1].strip())
        except HTTPException as exc:
            return JsonResponse({"detail": exc.detail}, status=exc.status_code)
        try:
            return view(request, *args, **kwargs)
        except ApiError as exc:
            return JsonResponse({"detail": exc.detail}, status=exc.status)

    # Son vistas de API: Bearer, no cookies de sesión ni CSRF.
    wrapped.csrf_exempt = True
    return wrapped


def json_body(request: HttpRequest) -> dict[str, Any]:
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        raise ApiError(422, "Cuerpo JSON inválido") from None
    if not isinstance(data, dict):
        raise ApiError(422, "Cuerpo JSON inválido")
    return data
