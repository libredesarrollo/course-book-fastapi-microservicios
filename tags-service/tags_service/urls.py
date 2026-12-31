from datetime import UTC, datetime

from django.http import JsonResponse
from django.urls import path

from tags import views


def health(request):
    return JsonResponse(
        {
            "status": "ok",
            "service": "tags-service",
            "timestamp": datetime.now(UTC).isoformat(),
        }
    )


urlpatterns = [
    path("health", health, name="health"),
    path("api/tags", views.tags_collection, name="tags-collection"),
    path("api/tags/<int:tag_id>", views.tag_detail, name="tag-detail"),
]
