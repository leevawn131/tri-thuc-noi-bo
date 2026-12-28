from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, status

from app.api.routes import conversations
from app.infrastructure.db import check_db_health, close_pool, run_migrations


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations()
    yield
    close_pool()


app = FastAPI(
    title="KnowDesk AI — Conversation Service",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(conversations.router)


@app.get("/health", tags=["health"])
def health():
    try:
        check_db_health()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"PostgreSQL unavailable: {exc}",
        )
    return {"status": "ok", "service": "conversation-service", "database": "connected"}
