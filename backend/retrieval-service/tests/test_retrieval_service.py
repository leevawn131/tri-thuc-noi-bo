from types import SimpleNamespace
from fastapi import HTTPException
import pytest

from app.schemas.retrieval import ChunkVectorItem, IndexDocumentRequest, SearchRequest
from app.services.retrieval_service import (
    RetrievalRepository,
    compute_allowed_scopes,
    deterministic_point_id,
)


class FakeQdrantClient:
    def __init__(self):
        self.exists = False
        self.size = None
        self.points = []
        self.last_filter = None

    def get_collections(self):
        cols = [SimpleNamespace(name="knowdesk_documents")] if self.exists else []
        return SimpleNamespace(collections=cols)

    def collection_exists(self, _name):
        return self.exists

    def create_collection(self, collection_name, vectors_config):
        self.exists = True
        self.size = vectors_config.size

    def create_payload_index(self, **_kwargs):
        pass

    def get_collection(self, _name):
        return SimpleNamespace(config=SimpleNamespace(params=SimpleNamespace(vectors=SimpleNamespace(size=self.size))))

    def delete(self, collection_name, points_selector, wait=True):
        cond = points_selector.filter.must[0]
        doc_id = cond.match.value
        self.points = [p for p in self.points if p.payload["document_id"] != doc_id]

    def upsert(self, collection_name, points, wait=True):
        self.points.extend(points)

    def query_points(self, collection_name, query, query_filter, limit, score_threshold, with_payload):
        self.last_filter = query_filter
        allowed = set(query_filter.must[0].match.any)
        matched = [
            SimpleNamespace(score=0.88, payload=p.payload)
            for p in self.points
            if p.payload["access_scope"] in allowed
        ][:limit]
        return SimpleNamespace(points=matched)


def test_allowed_scopes_rbac():
    assert compute_allowed_scopes("ADMIN", "CSKH") == ["ALL", "CSKH", "ADMIN_ONLY"]
    assert compute_allowed_scopes("KNOWLEDGE_MANAGER", "Bán hàng") == ["ALL", "CSKH"]
    assert compute_allowed_scopes("EMPLOYEE", "CSKH") == ["ALL", "CSKH"]
    assert compute_allowed_scopes("EMPLOYEE", "Bán hàng") == ["ALL"]


def test_deterministic_point_id_prevents_duplicates():
    assert deterministic_point_id("doc-1", 0) == deterministic_point_id("doc-1", 0)
    assert deterministic_point_id("doc-1", 0) != deterministic_point_id("doc-1", 1)


def test_index_and_rbac_search_filtering():
    client = FakeQdrantClient()
    repo = RetrievalRepository(client, "knowdesk_documents")

    repo.index_document(
        IndexDocumentRequest(
            document_id="doc-admin",
            title="KPI Admin",
            category="Nội bộ quản trị",
            access_scope="ADMIN_ONLY",
            chunks=[
                ChunkVectorItem(
                    chunk_index=0,
                    location="Trang 1 · Mục 1.1",
                    heading="Ngân sách",
                    content="Hạn mức duyệt 2 triệu.",
                    vector=[0.1, 0.2, 0.3],
                )
            ],
        )
    )

    emp_res = repo.search(
        SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="EMPLOYEE", user_department="Bán hàng")
    )
    assert emp_res.results == []

    admin_res = repo.search(
        SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="ADMIN", user_department="CSKH")
    )
    assert len(admin_res.results) == 1
    assert admin_res.results[0].doc_title == "KPI Admin"


def test_dimension_mismatch_raises_409():
    client = FakeQdrantClient()
    repo = RetrievalRepository(client, "knowdesk_documents")
    repo.ensure_collection(3)

    with pytest.raises(HTTPException) as exc:
        repo.ensure_collection(1024)
    assert exc.value.status_code == 409
