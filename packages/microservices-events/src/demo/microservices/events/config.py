"""Defaults operativos del reparto; la política la declara cada servicio."""

import os


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, str(default)))


TIMEOUT = _env_int("EVENTS_TIMEOUT", 3)
MAX_ATTEMPTS = _env_int("EVENTS_MAX_ATTEMPTS", 5)
BACKOFF = tuple(int(step) for step in os.environ.get("EVENTS_BACKOFF", "10,30,120").split(","))
