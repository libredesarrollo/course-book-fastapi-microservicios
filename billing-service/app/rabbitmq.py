"""Transporte AMQP de la cola invoices: el dominio sigue sin saber que existe."""

import json
import logging
from collections.abc import Callable
from typing import Any

from app import config

log = logging.getLogger("billing-service")

EXCHANGE = "invoices.dlx"
FAILED_QUEUE = "invoices.failed"

Handler = Callable[[Any, str, dict[str, Any]], bool]


def connect() -> Any:
    import pika

    credentials = pika.PlainCredentials(config.RABBITMQ_USER, config.RABBITMQ_PASSWORD)
    params = pika.ConnectionParameters(
        host=config.RABBITMQ_HOST,
        port=config.RABBITMQ_PORT,
        virtual_host=config.RABBITMQ_VHOST,
        credentials=credentials,
    )
    return pika.BlockingConnection(params)


def declare(channel: Any) -> None:
    """Auto-declaración durable, igual que la hace el driver al publicar."""
    queue = config.RABBITMQ_QUEUE
    channel.exchange_declare(exchange=EXCHANGE, exchange_type="direct", durable=True)
    channel.queue_declare(queue=queue, durable=True)
    channel.queue_bind(queue=queue, exchange=EXCHANGE, routing_key=queue)
    channel.queue_declare(queue=FAILED_QUEUE, durable=True)
    for delay in config.INVOICE_JOB_BACKOFF:
        ms = delay * 1000
        channel.queue_declare(
            queue=f"{queue}.delay.{ms}",
            durable=True,
            arguments={
                "x-message-ttl": ms,
                "x-dead-letter-exchange": EXCHANGE,
                "x-dead-letter-routing-key": queue,
            },
        )


def _properties(headers: dict[str, Any]) -> Any:
    from pika import BasicProperties, DeliveryMode

    return BasicProperties(
        delivery_mode=DeliveryMode.Persistent,
        content_type="application/json",
        headers=headers,
    )


def publish(
    body: bytes,
    event_id: str,
    *,
    connection_factory: Callable[[], Any] | None = None,
) -> None:
    """Publica en la cola durable; el cuerpo es el mismo bytes que se consumirá."""
    connection = (connection_factory or connect)()
    try:
        channel = connection.channel()
        declare(channel)
        channel.basic_publish(
            exchange="",
            routing_key=config.RABBITMQ_QUEUE,
            body=body,
            properties=_properties({"event_id": event_id, "attempts": 0}),
        )
    finally:
        connection.close()


def _retry(
    channel: Any,
    method: Any,
    props: Any,
    body: bytes,
    attempts: int,
    reason: str,
) -> None:
    headers = dict(props.headers or {})
    headers["attempts"] = attempts
    headers["last_error"] = reason[:500]
    if attempts >= config.INVOICE_JOB_MAX_ATTEMPTS:
        target = FAILED_QUEUE
        log.error(
            "Job de factura agotado %s",
            json.dumps({"event_id": headers.get("event_id"), "attempts": attempts}, ensure_ascii=False),
        )
    else:
        delay = config.INVOICE_JOB_BACKOFF[min(attempts - 1, len(config.INVOICE_JOB_BACKOFF) - 1)]
        target = f"{config.RABBITMQ_QUEUE}.delay.{delay * 1000}"
        log.warning(
            "Job de factura reintentado %s",
            json.dumps(
                {"event_id": headers.get("event_id"), "attempts": attempts, "delay": delay},
                ensure_ascii=False,
            ),
        )
    channel.basic_publish(
        exchange="",
        routing_key=target,
        body=body,
        properties=_properties(headers),
    )
    channel.basic_ack(delivery_tag=method.delivery_tag)


def consume_pending(
    handler: Handler,
    *,
    connection_factory: Callable[[], Any] | None = None,
    db_factory: Callable[[], Any] | None = None,
) -> int:
    """Drena lo que haya en la cola; devuelve los jobs confirmados con ack."""
    if db_factory is None:
        from app.db import SessionLocal

        db_factory = SessionLocal

    connection = (connection_factory or connect)()
    processed = 0
    try:
        channel = connection.channel()
        declare(channel)
        channel.basic_qos(prefetch_count=1)
        while True:
            method, props, body = channel.basic_get(queue=config.RABBITMQ_QUEUE, auto_ack=False)
            if not body:
                break
            envelope = json.loads(body)
            event_id = envelope["event_id"]
            payload = envelope["payload"]
            attempts = int((props.headers or {}).get("attempts", 0)) + 1
            try:
                with db_factory() as db:
                    handler(db, event_id, payload)
            except Exception as exc:
                _retry(channel, method, props, body, attempts, str(exc))
                continue
            channel.basic_ack(delivery_tag=method.delivery_tag)
            processed += 1
    finally:
        connection.close()
    return processed
