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


async def publish_processing_event(document_id: str, mode: str = "full") -> None:
    settings = get_settings()
    connection = await aio_pika.connect_robust(settings.rabbitmq_url, timeout=10)
    try:
        channel = await connection.channel()
        await declare_processing_queue(channel)
        payload = json.dumps({"document_id": document_id, "mode": mode}).encode("utf-8")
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
