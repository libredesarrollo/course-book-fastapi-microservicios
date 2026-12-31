"""Configuración mínima del servicio demostrativo de tags."""

import os
from pathlib import Path

from demo.microservices.observability import configure_logging
from demo.microservices.user_service_client import LOGGER_NAME

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "demo-tags-service-key")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]

INSTALLED_APPS = ["tags"]
MIDDLEWARE = ["tags.middleware.RequestIdMiddleware"]
ROOT_URLCONF = "tags_service.urls"
WSGI_APPLICATION = "tags_service.wsgi.application"
ASGI_APPLICATION = "tags_service.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "TEST": {"NAME": ":memory:"},
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

configure_logging("tags-service", LOGGER_NAME, "django.request")
