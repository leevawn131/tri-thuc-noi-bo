from types import SimpleNamespace
from fastapi import HTTPException
import pytest

from app.schemas.retrieval import (
    ChunkVectorItem,
    IndexDocumentRequest,
    PayloadUpdateRequest,
    SearchRequest,
)
from app.services.retrieval_service import (
    RetrievalRepository,
    compute_allowed_scopes,
    deterministic_point_id,
)


class FakeQdrantClient:
    def __init__(self, fail_upsert: bool = False):
        self.exists = False
        self.size = None
        self.points = []
        self.last_filter = None
        self.fail_upsert = fail_upsert
        self.delete_calls = 0
        self.upsert_calls = 0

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

    def scroll(self, collection_name, scroll_filter=None, limit=200, offset=None, with_payload=True, with_vectors=False):
        doc_id = scroll_filter.must[0].match.value if scroll_filter and scroll_filter.must else None
        matched = [p for p in self.points if doc_id is None or p.payload.get("document_id") == doc_id]
        recs = [
            SimpleNamespace(id=p.id, payload=dict(p.payload), vector=list(p.vector) if with_vectors else None)
            for p in matched
        ]
        return recs, None

    def delete(self, collection_name, points_selector, wait=True):
        self.delete_calls += 1
        if hasattr(points_selector, "points"):
            drop_ids = set(str(x) for x in points_selector.points)
            self.points = [p for p in self.points if str(p.id) not in drop_ids]
        else:
            cond = points_selector.filter.must[0]
            doc_id = cond.match.value
            self.points = [p for p in self.points if p.payload.get("document_id") != doc_id]

    def upsert(self, collection_name, points, wait=True):
        self.upsert_calls += 1
        if self.fail_upsert:
            raise RuntimeError("Simulated Qdrant upsert failure")
        existing_by_id = {str(p.id): p for p in self.points}
        for p in points:
            existing_by_id[str(p.id)] = p
        self.points = list(existing_by_id.values())

    def set_payload(self, collection_name, payload, points, wait=True):
        target = set(str(x) for x in points)
        for p in self.points:
            if str(p.id) in target:
                p.payload.update(payload)

    def _matches_cond(self, payload, cond):
        if hasattr(cond, "should") and cond.should:
            return any(self._matches_cond(payload, sc) for sc in cond.should)
        if hasattr(cond, "is_empty"):
            k = cond.is_empty.key
            return payload.get(k) in (None, "", [])
        val = payload.get(cond.key)
        if hasattr(cond.match, "any"):
            return val in set(cond.match.any)
        return val == cond.match.value

    def query_points(self, collection_name, query, query_filter, limit, score_threshold, with_payload):
        self.last_filter = query_filter
        matched = []
        for p in self.points:
            if not all(self._matches_cond(p.payload, c) for c in (query_filter.must or [])):
                continue
            if any(self._matches_cond(p.payload, c) for c in (query_filter.must_not or [])):
                continue
            matched.append(SimpleNamespace(id=p.id, score=0.88, payload=p.payload))
        return SimpleNamespace(points=matched[:limit])


def test_allowed_scopes_rbac_and_legacy_cskh_no_auto_grant():
    assert compute_allowed_scopes("ADMIN", "Ban Giám hiệu") == [
        "ALL",
        "PHONG_DAO_TAO",
        "PHONG_CT_HSSV",
        "PHONG_KH_TC",
        "KHOA_VIEN",
        "ADMIN_ONLY",
    ]
    assert compute_allowed_scopes("KNOWLEDGE_MANAGER", "Phòng Đào tạo") == [
        "ALL",
        "PHONG_DAO_TAO",
        "PHONG_CT_HSSV",
        "PHONG_KH_TC",
        "KHOA_VIEN",
    ]
    assert compute_allowed_scopes("EMPLOYEE", "Phòng Đào tạo") == ["ALL", "PHONG_DAO_TAO"]
    assert compute_allowed_scopes("EMPLOYEE", "Phòng CT HSSV") == ["ALL", "PHONG_CT_HSSV"]
    assert compute_allowed_scopes("EMPLOYEE", "Phòng KH-TC") == ["ALL", "PHONG_KH_TC"]
    assert compute_allowed_scopes("EMPLOYEE", "Khoa / Viện") == ["ALL", "KHOA_VIEN"]
    assert compute_allowed_scopes("EMPLOYEE", "Phòng HC-TH") == ["ALL"]
    # Ambiguous legacy CSKH department MUST NOT silently grant any department scope!
    assert compute_allowed_scopes("EMPLOYEE", "Phòng CSKH", "LEGACY_CSKH") == ["ALL"]


def test_deterministic_point_id_versioned():
    assert deterministic_point_id("doc-1", 0) == deterministic_point_id("doc-1", 0)
    assert deterministic_point_id("doc-1", 0) != deterministic_point_id("doc-1", 1)
    assert deterministic_point_id("doc-1", 0, index_version=1, chunk_id="c1") != deterministic_point_id(
        "doc-1", 0, index_version=2, chunk_id="c1"
    )


def test_safe_versioned_indexing_preserves_old_version_if_upsert_fails():
    client = FakeQdrantClient()
    repo = RetrievalRepository(client, "knowdesk_documents")

    req_v1 = IndexDocumentRequest(
        document_id="doc-1",
        title="Quy định v1",
        category="Quy định",
        access_scope="ALL",
        index_version=1,
        chunks=[
            ChunkVectorItem(
                chunk_index=0,
                chunk_id="c1",
                source_kind="EXTRACTED_TEXT",
                location="Trang 1",
                heading="Mục 1",
                content="Nội dung v1.",
                vector=[0.1, 0.2, 0.3],
            )
        ],
    )
    repo.index_document(req_v1)
    assert len(client.points) == 1
    assert client.points[0].payload["index_version"] == 1

    # Simulate upsert failure during v2 -> v1 MUST remain intact!
    client.fail_upsert = True
    req_v2 = req_v1.model_copy(update={"index_version": 2, "title": "Quy định v2"})
    with pytest.raises(RuntimeError, match="Simulated Qdrant upsert failure"):
        repo.index_document(req_v2)
    assert len(client.points) == 1
    assert client.points[0].payload["index_version"] == 1

    # Now succeed -> upsert happens BEFORE deleting v1, leaving ONLY v2!
    client.fail_upsert = False
    res_v2 = repo.index_document(req_v2)
    assert res_v2.index_version == 2
    assert len(client.points) == 1
    assert client.points[0].payload["index_version"] == 2


def test_payload_update_snapshot_and_legacy_source_kind_marker():
    client = FakeQdrantClient()
    repo = RetrievalRepository(client, "knowdesk_documents")
    repo.index_document(
        IndexDocumentRequest(
            document_id="doc-legacy",
            title="Legacy doc",
            category="Quy định",
            access_scope="ALL",
            workflow_status="PUBLISHED",
            chunks=[
                ChunkVectorItem(
                    chunk_index=0,
                    location="Trang 1",
                    heading="Mục 1",
                    content="Nội dung cũ.",
                    vector=[0.1, 0.2, 0.3],
                )
            ],
        )
    )
    # Strip source_kind to simulate pre-upgrade legacy point
    client.points[0].payload.pop("source_kind", None)

    search_res = repo.search(
        SearchRequest(
            query_vector=[0.1, 0.2, 0.3],
            user_role="EMPLOYEE",
            source_kinds=["EXTRACTED_TEXT"],
            include_legacy=True,
        )
    )
    assert len(search_res.results) == 1
    assert search_res.results[0].source_kind == "LEGACY_UNKNOWN"

    # Selective payload update captures previous snapshot and hides revoked doc immediately
    upd = repo.update_document_payload(
        "doc-legacy",
        PayloadUpdateRequest(payload={"workflow_status": "REVOKED"}),
    )
    assert upd.updated_points == 1
    assert upd.previous_payloads[0]["payload"]["workflow_status"] == "PUBLISHED"

    after_revoke = repo.search(
        SearchRequest(
            query_vector=[0.1, 0.2, 0.3],
            user_role="EMPLOYEE",
            exclude_workflow_statuses=["REVOKED"],
        )
    )
    assert after_revoke.results == []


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
        SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="EMPLOYEE", user_department="Phòng Đào tạo")
    )
    assert emp_res.results == []

    admin_res = repo.search(
        SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="ADMIN", user_department="Ban Giám hiệu")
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


def test_staged_cutover_retains_old_version_and_activates_legacy_v1():
    client = FakeQdrantClient()
    repo = RetrievalRepository(client, "knowdesk_documents")

    # Seed legacy v1 point WITHOUT index_version field
    repo.index_document(
        IndexDocumentRequest(
            document_id="doc-s",
            title="Bản cũ",
            category="Quy định",
            access_scope="ALL",
            index_version=1,
            chunks=[
                ChunkVectorItem(
                    chunk_index=0, chunk_id="c1", source_kind="EXTRACTED_TEXT",
                    location="Trang 1", heading="Điều 1", content="Bản v1.", vector=[0.1, 0.2, 0.3],
                )
            ],
        )
    )
    client.points[0].payload.pop("index_version", None)

    # Stage v2 hidden (is_active_version=False) and retain v1!
    res = repo.index_document(
        IndexDocumentRequest(
            document_id="doc-s",
            title="Bản mới",
            category="Quy định",
            access_scope="ALL",
            index_version=2,
            stage_only=True,
            retain_previous_versions=True,
            chunks=[
                ChunkVectorItem(
                    chunk_index=0, chunk_id="c1", source_kind="EXTRACTED_TEXT",
                    location="Trang 1", heading="Điều 1", content="Bản v2.", vector=[0.1, 0.2, 0.3],
                )
            ],
        )
    )
    assert res.staged is True
    assert res.active_version_preserved is True
    assert len(client.points) == 2

    # Search MUST still serve ONLY v1 while v2 is staged!
    s_before = repo.search(SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="EMPLOYEE"))
    assert [r.content for r in s_before.results] == ["Bản v1."]

    # Activate v2 -> search serves ONLY v2, v1 kept hidden!
    act = repo.activate_version("doc-s", 2)
    assert act["active_points"] == 1
    assert act["deactivated_points"] == 1
    s_after = repo.search(SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="EMPLOYEE"))
    assert [r.content for r in s_after.results] == ["Bản v2."]

    # Rollback to legacy v1 (missing index_version treated as v1!)
    rb = repo.activate_version("doc-s", 1)
    assert rb["active_points"] == 1
    s_rb = repo.search(SearchRequest(query_vector=[0.1, 0.2, 0.3], user_role="EMPLOYEE"))
    assert [r.content for r in s_rb.results] == ["Bản v1."]
