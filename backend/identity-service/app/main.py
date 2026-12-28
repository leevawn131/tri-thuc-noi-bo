from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, status

from app.api.routes import auth, settings, users
from app.infrastructure.db import check_db_health, close_pool, run_migrations_and_seed


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations_and_seed()
    yield
    close_pool()


app = FastAPI(
    title="KnowDesk AI — Identity Service",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(settings.router)


@app.get("/health", tags=["health"])
def health():
    try:
        check_db_health()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"PostgreSQL unavailable: {exc}",
        )
    return {"status": "ok", "service": "identity-service", "database": "connected"}
