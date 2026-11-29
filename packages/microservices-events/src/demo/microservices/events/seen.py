"""Anti-replay del receptor: la primera vez gana, por evento y en memoria.

Es por proceso, como el limitador del login: si el receptor se reinicia, la
marca se pierde. La garantía de que no se factura dos veces no vive aquí,
sino en el UNIQUE de la tabla de facturas.
"""

import time
from threading import Lock


class SeenEvents:
    def __init__(self, ttl_seconds: int) -> None:
        self.ttl = ttl_seconds
        self._seen: dict[str, float] = {}
        self._lock = Lock()

    def add(self, event_id: str) -> bool:
        """Atómico: True solo para la primera entrega del event_id."""
        now = time.monotonic()
        with self._lock:
            expired = [key for key, deadline in self._seen.items() if deadline <= now]
            for key in expired:
                del self._seen[key]
            if event_id in self._seen:
                return False
            self._seen[event_id] = now + self.ttl
            return True

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()
