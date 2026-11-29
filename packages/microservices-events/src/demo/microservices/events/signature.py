"""HMAC SHA-256 sobre el cuerpo crudo del webhook."""

import hashlib
import hmac

HEADER_SIGNATURE = "X-Event-Signature"
HEADER_ID = "X-Event-Id"
HEADER_TYPE = "X-Event-Type"
HEADER_TIMESTAMP = "X-Event-Timestamp"


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(body: bytes, signature: str, secret: str) -> bool:
    # compare_digest evita filtrar la clave por el tiempo de comparación.
    return hmac.compare_digest(sign(body, secret), signature)
