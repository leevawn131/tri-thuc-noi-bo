import asyncio
from datetime import date
from types import SimpleNamespace
from fastapi import HTTPException
import pytest
from unittest.mock import AsyncMock, patch

from app.schemas.document import (
    DocumentSectionDTO,
    SectionOperationsPayload,
    UpdateDocumentRequest,
    VerifyEvidenceRequest,
)
from app.services.document_service import DocumentService
from app.services.effective_resolver import (
    resolve_effective_state,
    select_relevant_primary_sections,
    topic_conflict_key,
)
from app.services.relation_service import detect_supersede_cycle, filter_relations_for_user, resolve_relation_target


def _build_standard_fixture():
    """Mandatory Section 9.1 synthetic suite: 100/QĐ-TEST .. 400/QĐ-TEST."""
    docs = {
        "d100": {
            "id": "d100", "document_code": "100/QĐ-TEST", "title": "Quy định gốc 100",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2024-01-01",
            "effective_from": "2024-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
        },
        "d200": {
            "id": "d200", "document_code": "200/QĐ-TEST", "title": "Sửa đổi Điều 2 học phí 450.000",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2025-01-01",
            "effective_from": "2025-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
        },
        "d300": {
            "id": "d300", "document_code": "300/QĐ-TEST", "title": "Sửa đổi Điều 3 nghỉ tối đa 15%",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-01-01",
            "effective_from": "2026-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
        },
        "d310": {
            "id": "d310", "document_code": "310/QĐ-TEST", "title": "Sửa đổi khoản 2 Điều 4 còn 5 ngày làm việc",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-06-01",
            "effective_from": "2026-06-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
        },
        "d320": {
            "id": "d320", "document_code": "320/TB-TEST", "title": "Thông báo viện dẫn 100 và 200",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-09-01",
            "effective_from": "2026-09-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
        },
        "d400": {
            "id": "d400", "document_code": "400/QĐ-TEST", "title": "Thay thế toàn bộ 100 — học phí 500.000, nghỉ 10%",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-12-01",
            "effective_from": "2027-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
        },
    }
    rels = [
        {
            "id": "r200-basis", "source_document_id": "d200", "target_document_id": "d100",
            "relation_type": "BASIS", "target_scope": "DOCUMENT", "approval_status": "APPROVED",
            "effective_from": "2025-01-01",
        },
        {
            "id": "r200-d2", "source_document_id": "d200", "target_document_id": "d100",
            "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_2",
            "target_clause_path": "Điều 2", "replacement_text": "450.000 đồng/tín chỉ",
            "approval_status": "APPROVED", "effective_from": "2025-01-01",
        },
        {
            "id": "r300-d3", "source_document_id": "d300", "target_document_id": "d100",
            "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_3",
            "target_clause_path": "Điều 3", "replacement_text": "15%",
            "approval_status": "APPROVED", "effective_from": "2026-01-01",
        },
        {
            "id": "r310-d4k2", "source_document_id": "d310", "target_document_id": "d100",
            "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_4.khoan_2",
            "target_clause_path": "Điều 4 · Khoản 2", "replacement_text": "5 ngày làm việc",
            "approval_status": "APPROVED", "effective_from": "2026-06-01",
        },
        {
            "id": "r320-b1", "source_document_id": "d320", "target_document_id": "d100",
            "relation_type": "BASIS", "target_scope": "DOCUMENT", "approval_status": "APPROVED",
        },
        {
            "id": "r320-b2", "source_document_id": "d320", "target_document_id": "d200",
            "relation_type": "CITES", "target_scope": "DOCUMENT", "approval_status": "APPROVED",
        },
        {
            "id": "r400-sup", "source_document_id": "d400", "target_document_id": "d100",
            "relation_type": "SUPERSEDES", "target_scope": "DOCUMENT", "approval_status": "APPROVED",
            "effective_from": "2027-01-01",
        },
    ]
    for rel in rels:
        rel["resolution_status"] = "RESOLVED"
    return docs, rels


def test_standard_suite_timeline_100_to_400():
    docs, rels = _build_standard_fixture()
    all_scopes = {"ALL"}

    # 15/05/2024: only 100 active (400.000, 20%)
    s1 = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2024, 5, 15), allowed_scopes=all_scopes)
    assert s1["doc_states"]["d100"]["effective_status"] == "ACTIVE"
    assert s1["doc_states"]["d100"]["active_clause_changes"] == []

    # 15/03/2025: 200 amends Điều 2 -> 450.000; Điều 3 still untouched!
    s2 = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2025, 3, 15), allowed_scopes=all_scopes)
    ch2 = s2["doc_states"]["d100"]["active_clause_changes"]
    assert [c["by_document_code"] for c in ch2] == ["200/QĐ-TEST"]
    assert ch2[0]["target_clause_key"] == "dieu_2"

    # 31/05/2026: 200 + 300 active, 310 NOT YET active (so Điều 4 khoản 2 still 7 ngày làm việc!)
    s3 = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2026, 5, 31), allowed_scopes=all_scopes)
    assert {c["by_document_code"] for c in s3["doc_states"]["d100"]["active_clause_changes"]} == {"200/QĐ-TEST", "300/QĐ-TEST"}
    assert any(c["by_document_code"] == "310/QĐ-TEST" for c in s3["doc_states"]["d100"]["future_clause_changes"])

    # 01/06/2026: 310 active -> Điều 4 khoản 2 = 5 ngày làm việc!
    s4 = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2026, 6, 1), allowed_scopes=all_scopes)
    assert {c["by_document_code"] for c in s4["doc_states"]["d100"]["active_clause_changes"]} == {"200/QĐ-TEST", "300/QĐ-TEST", "310/QĐ-TEST"}

    # 31/12/2026: 320 is BASIS/CITES only (NOT invalidating!), 400 is FUTURE (NOT yet active!)
    s5 = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2026, 12, 31), allowed_scopes=all_scopes)
    assert s5["doc_states"]["d100"]["effective_status"] == "ACTIVE_WITH_AMENDMENTS"
    assert s5["doc_states"]["d100"]["superseded_by"] == []
    assert [f["by_document_code"] for f in s5["doc_states"]["d100"]["future_supersedes"]] == ["400/QĐ-TEST"]
    assert all(c["by_document_code"] != "320/TB-TEST" for c in s5["doc_states"]["d100"]["active_clause_changes"])

    # 01/01/2027: 400 supersedes 100 completely!
    s6 = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2027, 1, 1), allowed_scopes=all_scopes)
    assert s6["doc_states"]["d100"]["effective_status"] == "SUPERSEDED_AS_OF"
    assert [x["by_document_code"] for x in s6["doc_states"]["d100"]["superseded_by"]] == ["400/QĐ-TEST"]


def test_unapproved_cycle_conflict_restricted_zero_leak_and_agency_key():
    docs, rels = _build_standard_fixture()
    # Unapproved PROPOSED amendment MUST NOT affect conclusions!
    rels.append({
        "id": "r-prop", "source_document_id": "d200", "target_document_id": "d100",
        "relation_type": "REPEALS", "target_scope": "DOCUMENT", "approval_status": "PROPOSED",
    })
    st_prop = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2026, 12, 31), allowed_scopes={"ALL"})
    assert st_prop["doc_states"]["d100"]["effective_status"] == "ACTIVE_WITH_AMENDMENTS"

    # Competing approved amendments on SAME clause & audience -> conflict_groups!
    docs["d315"] = {**docs["d310"], "id": "d315", "document_code": "315/QĐ-TEST", "title": "Sửa khác khoản 2 Điều 4"}
    rels.append({
        "id": "r315-d4k2", "resolution_status": "RESOLVED", "source_document_id": "d315", "target_document_id": "d100",
        "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_4.khoan_2",
        "target_clause_path": "Điều 4 · Khoản 2", "replacement_text": "10 ngày làm việc",
        "approval_status": "APPROVED", "effective_from": "2026-06-01",
    })
    st_conf = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2026, 7, 1), allowed_scopes={"ALL"})
    assert any(g["clause_key"] == "dieu_4.khoan_2" for g in st_conf["conflict_groups"])

    # Supersede cycle detection (A -> B -> C -> A)
    cycle_edges = [
        {"source_document_id": "A", "target_document_id": "B", "relation_type": "SUPERSEDES", "approval_status": "APPROVED"},
        {"source_document_id": "B", "target_document_id": "C", "relation_type": "SUPERSEDES", "approval_status": "APPROVED"},
    ]
    assert detect_supersede_cycle(cycle_edges, "C", "A") is True
    assert detect_supersede_cycle(cycle_edges, "D", "A") is False

    # Restricted superseding document MUST withhold without leaking ID/code/title!
    docs["d400"]["access_scope"] = "ADMIN_ONLY"
    st_res = resolve_effective_state(root_doc_ids=["d100"], docs_by_id=docs, relations=rels, as_of_date=date(2027, 1, 1), allowed_scopes={"ALL"})
    d100_state = st_res["doc_states"]["d100"]
    assert d100_state["effective_status"] == "WITHHELD_RESTRICTED_SUPERSEDE"
    assert d100_state["withheld_restricted"] is True
    assert d100_state["superseded_by"] == []
    assert "400/QĐ-TEST" not in str(d100_state)
    assert "d400" not in str(d100_state)

    # Dual-end RBAC hides relations touching ADMIN_ONLY and hides PROPOSED from EMPLOYEE
    rel_list = [
        {"id": "x1", "source_document_id": "d400", "target_document_id": "d100", "approval_status": "APPROVED"},
        {"id": "x2", "source_document_id": "d200", "target_document_id": "d100", "approval_status": "PROPOSED"},
        {"id": "x3", "source_document_id": "d200", "target_document_id": "d100", "approval_status": "APPROVED"},
    ]
    vis_emp = filter_relations_for_user(rel_list, docs, {"ALL"}, "EMPLOYEE")
    assert [r["id"] for r in vis_emp] == ["x3"]

    # Same code different issuing_body MUST NOT collide!
    k1 = topic_conflict_key({"document_code": "01/QĐ-HC", "issuing_body": "Khoa CNTT"})
    k2 = topic_conflict_key({"document_code": "01/QĐ-HC", "issuing_body": "Phòng Đào tạo"})
    assert k1 != k2

    # Unresolved / ambiguous code resolution
    unres = resolve_relation_target({"source_document_id": "d200", "target_raw_code": "999/QĐ-NONE", "relation_type": "CITES"}, list(docs.values()))
    assert unres["resolution_status"] == "UNRESOLVED"


def test_smart_primary_section_selection_finds_article_15_and_exception():
    sections = [
        {"id": f"s{i}", "source_kind": "EXTRACTED_TEXT", "location": f"Trang {i}", "heading": f"Điều {i}. Nội dung chung", "content": f"Quy định cơ bản điều {i}."}
        for i in range(1, 17)
    ]
    sections[14]["heading"] = "Điều 15. Miễn giảm học phí đặc biệt"
    sections[14]["content"] = "Sinh viên thuộc diện chính sách được miễn giảm 50% học phí theo quy định."
    sections[15]["heading"] = "Điều 16. Lưu ý ngoại lệ"
    sections[15]["content"] = "Ngoại lệ: không áp dụng cho sinh viên bị kỷ luật đình chỉ học."

    picked = select_relevant_primary_sections("Điều 15 miễn giảm học phí đặc biệt", sections, limit=3)
    picked_ids = [p["id"] for p in picked]
    assert "s15" in picked_ids
    assert "s16" in picked_ids  # Adjacent exception preserved!


class _FakeDeltaRepo:
    def __init__(self):
        self.doc = {
            "id": "doc-1", "title": "Quy chế 100", "original_filename": "qc.pdf",
            "category": "Quy định", "document_type": "Quy định", "document_code": "100/QĐ-TEST",
            "summary": "Tóm tắt", "issuing_body": "ĐH Vinh",
            "issued_date": date(2024, 1, 1), "effective_from": date(2024, 1, 1), "effective_to": date(2026, 12, 31),
            "validity_note": "Ghi chú", "validity_mode": "BOUNDED", "signer": None, "recipients": None,
            "access_scope": "ALL", "status": "INDEXED", "workflow_status": "PUBLISHED", "review_status": "NEEDS_REVIEW",
            "version_number": 2, "active_index_version": 2,
            "manual_locked_fields": [], "sections_manually_edited": False, "field_provenance": {},
            "source": "Tải lên trực tiếp", "file_size_bytes": 100, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "error_message": None, "created_at": None, "updated_at": None,
        }
        self.sections = [
            {"id": "sec-1", "stable_section_id": "sec-1", "location": "Trang 1", "heading": "Bảng 1", "display_heading": "Bảng kết quả · Trang 1", "content": "Cột | Giá trị", "source_kind": "TABLE_ROW", "version_number": 1, "page_number": 1},
            {"id": "sec-2", "stable_section_id": "sec-2", "location": "Trang 2", "heading": "Điều 2", "display_heading": None, "content": "Học phí 400.000", "source_kind": "OCR_TEXT", "version_number": 1, "page_number": 2},
        ]
        self.update_calls = 0
        self.display_updates = 0
        self.recheck_calls = []

    def get_document(self, doc_id):
        return dict(self.doc) if doc_id == "doc-1" else None

    def get_sections(self, doc_id):
        return [dict(s) for s in self.sections]

    def get_logs(self, doc_id):
        return []

    def record_revision(self, *args, **kwargs):
        pass

    def update_display_headings(self, doc_id, mapping):
        self.display_updates += 1
        for s in self.sections:
            if s["id"] in mapping:
                s["display_heading"] = mapping[s["id"]]

    def mark_relations_recheck_for_sections(self, doc_id, sec_ids):
        self.recheck_calls.append((doc_id, sec_ids))

    def update_document_and_sections(self, doc_id, *, sections=None, bump_version=False, **kwargs):
        self.update_calls += 1
        if bump_version:
            self.doc["version_number"] += 1
        for k in ("title", "document_code", "summary", "issuing_body", "issued_date", "effective_from", "effective_to", "validity_note", "validity_mode", "access_scope", "review_status", "manual_locked_fields", "field_provenance"):
            if k in kwargs:
                self.doc[k] = kwargs[k]
        if sections is not None:
            self.sections = [dict(s) for s in sections]
        return dict(self.doc)


def test_delta_save_noop_optimistic_lock_display_heading_and_preserve_table_row():
    async def _run():
        repo = _FakeDeltaRepo()
        svc = DocumentService(repo)
        admin = SimpleNamespace(id="u1", email="a@v.vn", full_name="Admin", role="ADMIN", department="BGH", department_code="BAN_GIAM_HIEU")

        # 1. Optimistic lock mismatch -> 409 Conflict!
        with pytest.raises(HTTPException) as exc:
            await svc.update_document("doc-1", admin, UpdateDocumentRequest(expectedVersion=1, summary="Mới"))
        assert exc.value.status_code == 409

        # 2. True no-op -> 0 version bump, 0 update calls!
        res_noop = await svc.update_document("doc-1", admin, UpdateDocumentRequest(expectedVersion=2, summary="Tóm tắt"))
        assert res_noop.versionNumber == 2
        assert repo.update_calls == 0

        # 3. Display-heading-only update -> 0 version bump, 0 embedding!
        res_disp = await svc.update_document(
            "doc-1", admin,
            UpdateDocumentRequest(expectedVersion=2, sectionOps=SectionOperationsPayload(displayHeadings={"sec-1": "Nhãn đẹp mới"})),
        )
        assert res_disp.versionNumber == 2
        assert repo.display_updates == 1
        assert repo.update_calls == 0

        # 4. Legacy full-array PUT modifying ONLY sec-2 -> sec-1 keeps TABLE_ROW source_kind!
        with patch("app.services.document_service.rabbitmq_client.publish_processing_event", new=AsyncMock()):
            res_edit = await svc.update_document(
                "doc-1", admin,
                UpdateDocumentRequest(
                    expectedVersion=2,
                    sections=[
                        DocumentSectionDTO(id="sec-1", location="Trang 1", heading="Bảng 1", content="Cột | Giá trị"),
                        DocumentSectionDTO(id="sec-2", location="Trang 2", heading="Điều 2", content="Học phí 450.000"),
                    ],
                ),
            )
        assert res_edit.versionNumber == 3
        assert res_edit.reviewStatus == "NEEDS_REVIEW"  # NOT auto-promoted to APPROVED!
        assert repo.sections[0]["source_kind"] == "TABLE_ROW"
        assert repo.sections[1]["source_kind"] == "HUMAN_APPROVED"
        assert repo.recheck_calls == [("doc-1", ["sec-2"])]

        # 5. Single-field explicit clear (effectiveTo=None) keeps sections untouched & uses update_payload!
        with patch("app.services.document_service.update_document_payload_in_qdrant", new=AsyncMock()) as mock_q:
            res_clear = await svc.update_document("doc-1", admin, UpdateDocumentRequest(expectedVersion=3, effectiveTo=None))
        assert res_clear.effectiveTo is None
        assert res_clear.versionNumber == 4
        assert mock_q.await_count == 1
        assert repo.sections[0]["source_kind"] == "TABLE_ROW"

    asyncio.run(_run())


def test_relation_approval_blocks_unresolved_missing_evidence_or_missing_clause():
    from app.schemas.document import UpdateRelationRequest

    class _FakeRelRepo:
        def __init__(self):
            self.docs = {
                "src": {"id": "src", "title": "VB 200", "access_scope": "ALL", "version_number": 1},
            }
            self.rel = {
                "id": "rel-1", "source_document_id": "src", "source_version_number": 1,
                "target_document_id": None, "target_raw_code": "100/QĐ-TEST",
                "target_norm_code": "100/QD-TEST", "target_scope": "CLAUSE",
                "target_clause_path": None, "relation_type": "AMENDS",
                "evidence_excerpt": "Sửa đổi Điều 2", "evidence_hash": "eh1",
                "resolution_status": "UNRESOLVED", "approval_status": "PROPOSED",
            }
        def get_relation_by_id(self, rid):
            return dict(self.rel) if rid == "rel-1" else None
        def get_document(self, did):
            return self.docs.get(did)
        def update_relation(self, rid, **upd):
            self.rel.update(upd)
            return dict(self.rel)
        def record_revision(self, *args, **kwargs):
            pass

    svc = DocumentService(_FakeRelRepo())
    admin = SimpleNamespace(id="u1", email="a@v.vn", full_name="Admin", role="ADMIN", department="BGH", department_code="BAN_GIAM_HIEU")
    with pytest.raises(HTTPException) as exc:
        svc.update_relation("src", "rel-1", admin, UpdateRelationRequest(action="approve"))
    assert exc.value.status_code == 400


def test_lexical_sql_ranks_before_limit():
    from app.repositories.document_repository import DocumentRepository

    captured_sql = []
    class _FakeConn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=None):
            captured_sql.append(sql)
            return SimpleNamespace(fetchall=lambda: [], fetchone=lambda: {"exists": True})
    class _FakePool:
        def connection(self): return _FakeConn()

    repo = DocumentRepository(_FakePool())
    repo.search_documents_lexical(
        allowed_scopes=["ALL"],
        query="Điều 15 học bổng đặc biệt",
        norm_codes=["500/QC-TEST"],
        clause_keys=["dieu_15"],
        exclude_workflow_statuses=["REVOKED"],
        limit=5,
    )
    lex_sql = next(s for s in captured_sql if "FROM documents.documents" in s)
    assert "ORDER BY" in lex_sql.upper(), f"SQL must rank with ORDER BY before LIMIT! Got:\n{lex_sql}"
