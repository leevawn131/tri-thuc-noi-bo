import asyncio
from contextlib import asynccontextmanager
import json
import logging
import aio_pika
from fastapi import FastAPI, HTTPException, status

from app.core.config import get_settings
from app.services.pipeline import process_document_event

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("processing-service")

_consumer_state = {"connected": False, "running": False}
_consumer_task: asyncio.Task | None = None


async def _declare_queue(channel: aio_pika.abc.AbstractChannel) -> aio_pika.abc.AbstractQueue:
    settings = get_settings()
    dlq_name = f"{settings.rabbitmq_queue_document_processing}.dlq"
    await channel.declare_queue(dlq_name, durable=True)
    return await channel.declare_queue(
        settings.rabbitmq_queue_document_processing,
        durable=True,
        arguments={
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": dlq_name,
        },
    )


async def _consume_loop() -> None:
    settings = get_settings()
    _consumer_state["running"] = True
    concurrency = max(1, settings.processing_max_concurrency)

    while True:
        connection = None
        semaphore = asyncio.Semaphore(concurrency)
        in_flight: set[asyncio.Task] = set()

        async def _handle_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
            try:
                event = json.loads(message.body.decode("utf-8"))
                doc_id = event["document_id"]
                mode = event.get("mode")
                if not mode:
                    raise ValueError("Sự kiện thiếu trường 'mode'.")
                await process_document_event(
                    doc_id,
                    mode=mode,
                    expected_version=event.get("expected_version"),
                    override_manual=bool(event.get("override_manual", False)),
                    target_pages=event.get("target_pages"),
                )
                await message.ack()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Dead-lettering failed message: %s", exc)
                await message.reject(requeue=False)
            finally:
                semaphore.release()

        try:
            connection = await aio_pika.connect_robust(settings.rabbitmq_url, timeout=10)
            channel = await connection.channel()
            await channel.set_qos(prefetch_count=concurrency)
            queue = await _declare_queue(channel)
            _consumer_state["connected"] = True
            logger.info(
                "Connected to RabbitMQ queue '%s' (concurrency=%d)",
                settings.rabbitmq_queue_document_processing,
                concurrency,
            )

            async with queue.iterator() as queue_iter:
                async for message in queue_iter:
                    await semaphore.acquire()
                    task = asyncio.create_task(_handle_message(message))
                    in_flight.add(task)
                    task.add_done_callback(in_flight.discard)
        except asyncio.CancelledError:
            _consumer_state["connected"] = False
            _consumer_state["running"] = False
            for task in list(in_flight):
                task.cancel()
            if in_flight:
                await asyncio.gather(*in_flight, return_exceptions=True)
            if connection:
                await connection.close()
            break
        except Exception as exc:
            _consumer_state["connected"] = False
            logger.warning("RabbitMQ consumer reconnecting in 3s: %s", exc)
            if in_flight:
                await asyncio.gather(*in_flight, return_exceptions=True)
            if connection:
                try:
                    await connection.close()
                except Exception:
                    pass
            await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _consumer_task
    _consumer_task = asyncio.create_task(_consume_loop())
    yield
    if _consumer_task:
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="KnowDesk AI — Processing Service",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["health"])
def health():
    if not _consumer_state["running"] or not _consumer_state["connected"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RabbitMQ consumer not connected yet.",
        )
    return {"status": "ok", "service": "processing-service", "rabbitmq": "connected"}
