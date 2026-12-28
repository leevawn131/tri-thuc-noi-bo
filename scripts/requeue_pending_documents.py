#!/usr/bin/env python3
"""Requeue PENDING / PROCESSING (and optionally FAILED) documents into RabbitMQ.

Useful after an un-persisted RabbitMQ queue reset (e.g., before `hostname: knowdesk-rabbitmq`
was configured in docker-compose.yml). Respects `expected_version` and `override_manual=False`
so processing-service guards work properly.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

import aio_pika
import psycopg
from psycopg.rows import dict_row


def build_default_postgres_dsn() -> str:
    user = os.getenv("POSTGRES_USER", "knowdesk")
    pw = os.getenv("POSTGRES_PASSWORD", "knowdesk_password")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "knowdesk_ai")
    return f"postgresql://{user}:{pw}@localhost:{port}/{db}"


def build_default_rabbitmq_url() -> str:
    user = os.getenv("RABBITMQ_DEFAULT_USER", "knowdesk")
    pw = os.getenv("RABBITMQ_DEFAULT_PASS", "knowdesk_password")
    port = os.getenv("RABBITMQ_PORT", "5672")
    return f"amqp://{user}:{pw}@localhost:{port}/"


async def requeue(args: argparse.Namespace) -> dict[str, Any]:
    statuses = ["PENDING", "PROCESSING"]
    if args.include_failed:
        statuses.append("FAILED")

    conn = psycopg.connect(args.postgres_dsn, row_factory=dict_row, connect_timeout=10)
    try:
        rows = conn.execute(
            """
            SELECT id::text AS id, COALESCE(version_number, 1) AS version_number, status
            FROM documents.documents
            WHERE status = ANY(%s)
            ORDER BY created_at ASC
            """,
            (statuses,),
        ).fetchall()

        counts_by_status: dict[str, int] = {}
        for r in rows:
            counts_by_status[r["status"]] = counts_by_status.get(r["status"], 0) + 1

        if args.dry_run or not rows:
            return {
                "dry_run": args.dry_run,
                "matched": len(rows),
                "by_status": counts_by_status,
                "published": 0,
            }

        reset_ids = [r["id"] for r in rows if r["status"] in {"PROCESSING", "FAILED"}]
        if reset_ids:
            conn.execute(
                """
                UPDATE documents.documents
                SET status = 'PENDING', error_message = NULL, updated_at = NOW()
                WHERE id::text = ANY(%s)
                """,
                (reset_ids,),
            )
            conn.commit()
    finally:
        conn.close()

    queue_name = args.queue
    dlq_name = f"{queue_name}.dlq"
    published = 0

    connection = await aio_pika.connect_robust(args.rabbitmq_url, timeout=15)
    try:
        channel = await connection.channel()
        await channel.declare_queue(dlq_name, durable=True)
        await channel.declare_queue(
            queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": dlq_name,
            },
        )
        for r in rows:
            payload = json.dumps(
                {
                    "document_id": r["id"],
                    "mode": "full",
                    "expected_version": int(r["version_number"]),
                    "override_manual": False,
                }
            ).encode("utf-8")
            msg = aio_pika.Message(
                body=payload,
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            )
            await channel.default_exchange.publish(msg, routing_key=queue_name)
            published += 1
    finally:
        await connection.close()

    return {
        "dry_run": False,
        "matched": len(rows),
        "by_status": counts_by_status,
        "reset_to_pending": len(reset_ids),
        "published": published,
        "queue": queue_name,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Đẩy lại các tài liệu PENDING/PROCESSING/FAILED vào RabbitMQ.")
    parser.add_argument("--postgres-dsn", default=build_default_postgres_dsn())
    parser.add_argument("--rabbitmq-url", default=build_default_rabbitmq_url())
    parser.add_argument("--queue", default=os.getenv("RABBITMQ_QUEUE_DOCUMENT_PROCESSING", "document.processing"))
    parser.add_argument("--include-failed", action="store_true", help="Bao gồm cả tài liệu FAILED.")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ đếm số lượng, không sửa DB hay gửi RabbitMQ.")
    args = parser.parse_args(argv)

    result = asyncio.run(requeue(args))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
