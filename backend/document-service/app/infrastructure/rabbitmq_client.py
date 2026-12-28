import json
import aio_pika

from app.core.config import get_settings


async def declare_processing_queue(channel: aio_pika.abc.AbstractChannel) -> None:
    settings = get_settings()
    dlq_name = f"{settings.rabbitmq_queue_document_processing}.dlq"
    await channel.declare_queue(dlq_name, durable=True)
    await channel.declare_queue(
        settings.rabbitmq_queue_document_processing,
        durable=True,
        arguments={
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": dlq_name,
        },
    )


async def publish_processing_event(
    document_id: str,
    mode: str = "full",
    *,
    expected_version: int | None = None,
    override_manual: bool = False,
    target_pages: list[int] | None = None,
) -> None:
    settings = get_settings()
    connection = await aio_pika.connect_robust(settings.rabbitmq_url, timeout=10)
    try:
        channel = await connection.channel()
        await declare_processing_queue(channel)
        body_dict: dict = {
            "document_id": document_id,
            "mode": mode,
            "override_manual": bool(override_manual),
        }
        if expected_version is not None:
            body_dict["expected_version"] = int(expected_version)
        if target_pages:
            body_dict["target_pages"] = [int(p) for p in target_pages]
        payload = json.dumps(body_dict).encode("utf-8")
        message = aio_pika.Message(
            body=payload,
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        await channel.default_exchange.publish(
            message,
            routing_key=settings.rabbitmq_queue_document_processing,
        )
    finally:
        await connection.close()


async def check_rabbitmq_health() -> bool:
    settings = get_settings()
    connection = await aio_pika.connect_robust(settings.rabbitmq_url, timeout=5)
    await connection.close()
    return True
