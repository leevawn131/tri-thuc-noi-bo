from app.services.embedding_service import EmbeddingProvider


def test_embedding_provider_dimension_tracking(monkeypatch):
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
