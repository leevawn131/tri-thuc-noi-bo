import httpx
from fastembed import TextEmbedding

from app.core.config import get_settings


class EmbeddingProvider:
    def __init__(self) -> None:
        self._fastembed_model: TextEmbedding | None = None
        self._dimension: int | None = None

    @property
    def active_model_name(self) -> str:
        settings = get_settings()
        return (
            settings.ollama_embedding_model
            if settings.embedding_provider == "ollama"
            else settings.fastembed_model
        )

    @property
    def dimension(self) -> int | None:
        return self._dimension

    def warmup(self) -> None:
        settings = get_settings()
        if settings.embedding_provider == "fastembed":
            self._ensure_fastembed()
            vectors = self.embed_texts(["KnowDesk AI readiness check"], input_type="query")
            self._dimension = len(vectors[0])
        elif settings.embedding_provider == "ollama":
            vectors = self.embed_texts(["KnowDesk AI readiness check"], input_type="query")
            self._dimension = len(vectors[0])

    def _ensure_fastembed(self) -> TextEmbedding:
        if self._fastembed_model is None:
            settings = get_settings()
            self._fastembed_model = TextEmbedding(
                model_name=settings.fastembed_model,
                cache_dir=settings.fastembed_cache_path,
            )
        return self._fastembed_model

    def embed_texts(self, texts: list[str], input_type: str = "document") -> list[list[float]]:
        settings = get_settings()
        cleaned = [t.strip() or " " for t in texts]

        if settings.embedding_provider == "ollama":
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/embed",
                    json={"model": settings.ollama_embedding_model, "input": cleaned},
                )
                resp.raise_for_status()
                data = resp.json()
                embeddings = data.get("embeddings") or []
                if not embeddings:
                    raise RuntimeError("Ollama returned empty embeddings.")
                self._dimension = len(embeddings[0])
                return embeddings

        model = self._ensure_fastembed()
        # Note: multilingual MiniLM works directly without query/passage prefixes;
        # keep input_type parameter for provider compatibility.
        _ = input_type
        vectors = [vec.tolist() for vec in model.embed(cleaned)]
        if vectors:
            self._dimension = len(vectors[0])
        return vectors


embedding_provider = EmbeddingProvider()
