from app.services.embedding_service import EmbeddingProvider


def test_embedding_provider_dimension_tracking(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("EMBEDDING_PROVIDER", "fastembed")
    get_settings.cache_clear()
    provider = EmbeddingProvider()

    class DummyVec:
        def __init__(self, values):
            self._values = values

        def tolist(self):
            return self._values

    class DummyModel:
        def embed(self, texts):
            return [DummyVec([0.1, 0.2, 0.3, 0.4]) for _ in texts]

    monkeypatch.setattr(provider, "_ensure_fastembed", lambda: DummyModel())
    res = provider.embed_texts(["Xin chào", "Quy định đổi trả"], input_type="document")
    assert len(res) == 2
    assert len(res[0]) == 4
    assert provider.dimension == 4


def test_qwen3_embedding_query_prefix_and_subbatching(monkeypatch):
    from app.core.config import get_settings
    from app.services.embedding_service import _format_ollama_inputs

    # Prefix applied ONLY to qwen3-embedding query inputs
    q_prefixed = _format_ollama_inputs(["Thời hạn đổi trả?"], "query", "qwen3-embedding:4b")
    assert q_prefixed[0].startswith("Instruct: ")
    assert "\nQuery: Thời hạn đổi trả?" in q_prefixed[0]

    d_plain = _format_ollama_inputs(["Điều 1: Quy định chung."], "document", "qwen3-embedding:4b")
    assert d_plain == ["Điều 1: Quy định chung."]

    bge_q = _format_ollama_inputs(["Thời hạn đổi trả?"], "query", "bge-m3")
    assert bge_q == ["Thời hạn đổi trả?"]

    # Full 64-chunk GPU batches for qwen3-embedding:4b (70 texts -> [64, 6])
    monkeypatch.setenv("EMBEDDING_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_EMBEDDING_MODEL", "qwen3-embedding:4b")
    get_settings.cache_clear()
    provider = EmbeddingProvider()
    seen_batches: list[int] = []

    class FakeResp:
        def __init__(self, count: int):
            self._count = count

        def raise_for_status(self):
            pass

        def json(self):
            return {"embeddings": [[0.01] * 2560 for _ in range(self._count)]}

    class FakeClient:
        def __init__(self, timeout=None):
            assert timeout == 360.0

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def post(self, _url, json=None):
            inp = json["input"]
            seen_batches.append(len(inp))
            return FakeResp(len(inp))

    monkeypatch.setattr("app.services.embedding_service.httpx.Client", FakeClient)
    texts = [f"Đoạn số {i}" for i in range(70)]
    vectors = provider.embed_texts(texts, input_type="document")
    assert seen_batches == [64, 6]
    assert len(vectors) == 70
    assert provider.dimension == 2560
