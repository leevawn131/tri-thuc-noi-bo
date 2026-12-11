from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Header, HTTPException, status

from app.core.config import get_settings
from app.schemas.embedding import EmbedRequest, EmbedResponse
from app.services.embedding_service import embedding_provider


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_service_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal token")


@asynccontextmanager
async def lifespan(_: FastAPI):
    embedding_provider.warmup()
    yield


app = FastAPI(
    title="KnowDesk AI — Embedding Service",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["health"])
def health():
    settings = get_settings()
    if embedding_provider.dimension is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding model not ready yet.",
        )
    return {
        "status": "ok",
        "service": "embedding-service",
        "provider": settings.embedding_provider,
        "model": embedding_provider.active_model_name,
        "dimension": embedding_provider.dimension,
    }


@app.post(
    "/internal/embed",
    response_model=EmbedResponse,
    dependencies=[Depends(verify_internal_token)],
)
def embed(payload: EmbedRequest):
    settings = get_settings()
    try:
        vectors = embedding_provider.embed_texts(payload.texts, input_type=payload.input_type)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Không thể tạo vector embedding: {exc}",
        )
    dim = len(vectors[0]) if vectors else 0
    return EmbedResponse(
        embeddings=vectors,
        provider=settings.embedding_provider,
        model=embedding_provider.active_model_name,
        dimension=dim,
    )
