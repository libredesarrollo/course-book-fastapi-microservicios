"""Verificación del webhook antes de que la ruta haga nada.

Rechaza barato y en orden: secreto configurado, frescura del timestamp, firma
del cuerpo exacto y, por último, anti-replay. Los ids y la frescura viajan en
headers; el JSON no se deserialize hasta que la firma pasó.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from starlette.requests import Request

from .seen import SeenEvents
from .signature import HEADER_ID, HEADER_SIGNATURE, HEADER_TIMESTAMP, HEADER_TYPE, verify

log = logging.getLogger("events")


async def verify_event(request: Request, secret: str, seen: SeenEvents, max_age: int) -> dict[str, Any]:
    if not secret:
        log.warning("VerifyEventSignature: el receptor no configuró el secreto")
        raise HTTPException(status_code=500, detail="Receptor no configurado")

    headers = request.headers
    signature = headers.get(HEADER_SIGNATURE, "")
    event_id = headers.get(HEADER_ID, "")
    event_type = headers.get(HEADER_TYPE, "")
    try:
        timestamp = int(headers.get(HEADER_TIMESTAMP, "0"))
    except ValueError:
        timestamp = 0

    body = await request.body()
    now = int(datetime.now(UTC).timestamp())
    if timestamp <= 0 or abs(now - timestamp) > max(60, max_age):
        log.warning(
            "Webhook de eventos rechazado por frescura %s",
            json.dumps({"event_id": event_id}, ensure_ascii=False),
        )
        raise HTTPException(status_code=401, detail="Evento fuera de la ventana de frescura")

    if not verify(body, signature, secret):
        log.warning(
            "Webhook de eventos con firma inválida %s",
            json.dumps({"event_id": event_id, "type": event_type}, ensure_ascii=False),
        )
        raise HTTPException(status_code=401, detail="Firma de evento inválida")

    if not seen.add(event_id):
        log.info(
            "Webhook de eventos re-enviado, sin efecto %s",
            json.dumps({"event_id": event_id}, ensure_ascii=False),
        )
        return {"duplicate": True, "event_id": event_id, "type": event_type, "payload": {}}

    try:
        envelope = json.loads(body)
    except (ValueError, TypeError):
        envelope = {}
    if not isinstance(envelope, dict):
        envelope = {}
    payload = envelope.get("payload")

    return {
        "duplicate": False,
        "event_id": event_id,
        "type": event_type,
        "payload": payload if isinstance(payload, dict) else {},
        "envelope": envelope,
    }
