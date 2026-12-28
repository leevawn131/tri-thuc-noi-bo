from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, status

from app.api.routes import documents
from app.infrastructure.db import check_db_health, close_pool, run_migrations
from app.infrastructure.minio_client import ensure_bucket_exists
from app.infrastructure.rabbitmq_client import check_rabbitmq_health


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations()
    ensure_bucket_exists()
    yield
    close_pool()


app = FastAPI(
    title="KnowDesk AI — Document Service",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(documents.router)


@app.get("/health", tags=["health"])
async def health():
    try:
        check_db_health()
        ensure_bucket_exists()
        await check_rabbitmq_health()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Document dependencies unavailable: {exc}",
        )
    return {
        "status": "ok",
        "service": "document-service",
        "database": "connected",
        "minio": "connected",
        "rabbitmq": "connected",
    }
