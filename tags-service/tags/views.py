"""CRUD de tags: el dueño lo pone el sistema, igual que en tasks y bills."""

from typing import Any

from django.http import HttpResponse, JsonResponse

from tags.auth import ApiError, bearer_user, json_body
from tags.models import STATUSES, Tag


def tag_out(tag: Tag) -> dict[str, Any]:
    return {
        "id": tag.id,
        "user_id": tag.user_id,
        "name": tag.name,
        "color": tag.color,
        "status": tag.status,
        "created_at": tag.created_at.isoformat(),
        "updated_at": tag.updated_at.isoformat(),
    }


def _name(value: Any, default: str | None = None) -> str | None:
    if value is None:
        return default
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise ApiError(422, "name debe ser una cadena de 1 a 100 caracteres")
    return value.strip()


def _color(value: Any, default: str | None = None) -> str | None:
    if value is None:
        return default
    if not isinstance(value, str) or len(value) > 32:
        raise ApiError(422, "color debe ser una cadena de hasta 32 caracteres")
    return value


def _status(value: Any, default: str) -> str:
    if value is None:
        return default
    if value not in STATUSES:
        raise ApiError(422, f"status debe ser uno de: {', '.join(STATUSES)}")
    return value


def _owned(tag_id: int, user_id: int) -> Tag:
    tag = Tag.objects.filter(id=tag_id).first()
    if tag is None:
        raise ApiError(404, "Tag no encontrado")
    if tag.user_id != user_id:
        # El 403 va antes que cualquier error interno: no es tu tag.
        raise ApiError(403, "No es tu tag")
    return tag


@bearer_user
def tags_collection(request):
    user_id = request.identity["id"]
    if request.method == "GET":
        return JsonResponse([tag_out(tag) for tag in Tag.objects.filter(user_id=user_id)], safe=False)
    if request.method == "POST":
        data = json_body(request)
        name = _name(data.get("name"))
        if name is None:
            raise ApiError(422, "name es obligatorio")
        tag = Tag.objects.create(
            user_id=user_id,
            name=name,
            color=_color(data.get("color"), "#3b82f6"),
            status=_status(data.get("status"), "active"),
        )
        return JsonResponse(tag_out(tag), status=201)
    return JsonResponse({"detail": "Método no permitido"}, status=405)


@bearer_user
def tag_detail(request, tag_id: int):
    tag = _owned(tag_id, request.identity["id"])
    if request.method == "GET":
        return JsonResponse(tag_out(tag))
    if request.method == "PUT":
        data = json_body(request)
        tag.name = _name(data.get("name"), tag.name)
        tag.color = _color(data.get("color"), tag.color)
        tag.status = _status(data.get("status"), tag.status)
        tag.save()
        return JsonResponse(tag_out(tag))
    if request.method == "DELETE":
        tag.delete()
        return HttpResponse(status=204)
    return JsonResponse({"detail": "Método no permitido"}, status=405)
