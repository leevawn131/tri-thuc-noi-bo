import asyncio
from datetime import date, datetime, timezone
from io import BytesIO
from fastapi import HTTPException, UploadFile
import pytest

from app.schemas.document import (
    CheckAccessRequest,
    EvidenceCandidate,
    ProcessingResultUpdate,
    UpdateDocumentRequest,
    VerifyEvidenceRequest,
    WorkflowActionRequest,
    compute_validity,
)
from app.services.document_service import (
    AuthUser,
    DocumentService,
    can_manage_document,
    compute_allowed_scopes,
    to_document_response,
)


def _make_doc_row(doc_id="doc-1", **overrides):
    now = datetime.now(timezone.utc)
    base = {
        "id": doc_id,
        "title": "Quy định mẫu",
        "original_filename": "mau.pdf",
        "category": "Quy định",
        "document_type": "Quy định",
        "document_code": None,
        "summary": None,
        "issuing_body": None,
        "issued_date": None,
        "effective_from": None,
        "effective_to": None,
        "validity_note": None,
        "validity_mode": "UNKNOWN",
        "signer": None,
        "recipients": None,
        "access_scope": "ALL",
        "status": "INDEXED",
        "workflow_status": "PUBLISHED",
        "review_status": "LEGACY_UNVERIFIED",
        "version_number": 1,
        "active_index_version": 1,
        "manual_locked_fields": [],
        "sections_manually_edited": False,
        "field_provenance": {},
        "extracted_milestones": [],
        "source": "Tải lên trực tiếp",
        "mime_type": "application/pdf",
        "file_size_bytes": 1024,
        "minio_bucket": "knowdesk-documents",
        "minio_object_key": f"{doc_id}/source.pdf",
        "needs_ocr": False,
        "ocr_used": False,
        "citation_count": 0,
        "error_message": None,
        "uploaded_by": "1",
        "created_at": now,
        "updated_at": now,
    }
    base.update(overrides)
    return base


class FakeDocRepo:
    def __init__(self, docs=None, sections=None):
        self.docs = {d["id"]: dict(d) for d in (docs or [])}
        self.sections = dict(sections or {})
        self.revisions = []
        self.logs = []
        self.deletion_states = {}

    def get_document(self, doc_id):
        return self.docs.get(doc_id)

    def get_documents_by_ids(self, doc_ids):
        return [self.docs[d] for d in doc_ids if d in self.docs]

    def get_sections(self, doc_id):
        return list(self.sections.get(doc_id, []))

    def get_logs(self, _doc_id):
        return list(self.logs)

    def record_revision(self, doc_id, **kwargs):
        self.revisions.append({"document_id": doc_id, **kwargs})

    def update_document_and_sections(self, doc_id, *, sections=None, new_status=None, bump_version=False, **kwargs):
        row = self.docs.get(doc_id)
        if not row:
            return None
        for k, v in kwargs.items():
            if k not in {"log_message"} and v is not None:
                row[k] = v
        if new_status:
            row["status"] = new_status
        if bump_version:
            row["version_number"] = int(row.get("version_number") or 1) + 1
        if sections is not None:
            self.sections[doc_id] = sections
        return row

    def update_workflow(self, doc_id, *, workflow_status, review_status, **kwargs):
        row = self.docs.get(doc_id)
        if not row:
            return None
        row["workflow_status"] = workflow_status
        row["review_status"] = review_status
        return row

    def apply_processing_result(self, doc_id, **kwargs):
        row = self.docs.get(doc_id)
        if not row:
            return None
        for k, v in kwargs.items():
            if k not in {"logs", "sections"}:
                row[k] = v
        return row

    def set_deletion_state(self, doc_id, state, error_message=None):
        self.deletion_states[doc_id] = state

    def delete_document(self, doc_id):
        self.docs.pop(doc_id, None)


def test_document_rbac_scopes_including_legacy_cskh():
    admin = AuthUser("1", "a@k.vn", "Admin", "ADMIN", "Ban Giám hiệu")
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "Phòng Đào tạo")
    emp_daotao = AuthUser("3", "d@k.vn", "Đào tạo", "EMPLOYEE", "Phòng Đào tạo")
    emp_hssv = AuthUser("4", "h@k.vn", "HSSV", "EMPLOYEE", "Phòng CT HSSV")
    emp_hcth = AuthUser("5", "e@k.vn", "HC-TH", "EMPLOYEE", "Phòng HC-TH")
    emp_cskh = AuthUser("6", "c@k.vn", "CSKH", "EMPLOYEE", "Phòng CSKH", department_code="LEGACY_CSKH")

    assert compute_allowed_scopes(admin) == [
        "ALL", "PHONG_DAO_TAO", "PHONG_CT_HSSV", "PHONG_KH_TC", "KHOA_VIEN", "ADMIN_ONLY"
    ]
    assert compute_allowed_scopes(km) == [
        "ALL", "PHONG_DAO_TAO", "PHONG_CT_HSSV", "PHONG_KH_TC", "KHOA_VIEN"
    ]
    assert compute_allowed_scopes(emp_daotao) == ["ALL", "PHONG_DAO_TAO"]
    assert compute_allowed_scopes(emp_hssv) == ["ALL", "PHONG_CT_HSSV"]
    assert compute_allowed_scopes(emp_hcth) == ["ALL"]
    assert compute_allowed_scopes(emp_cskh) == ["ALL"]  # Never auto-grants dept scope
    assert can_manage_document(km, "PHONG_DAO_TAO") is True
    assert can_manage_document(km, "ADMIN_ONLY") is False
    assert can_manage_document(emp_hcth, "ALL") is False


def test_upload_rejects_oversized_and_bad_extension(monkeypatch):
    svc = DocumentService(FakeDocRepo())
    admin = AuthUser("1", "a@k.vn", "Admin", "ADMIN", "Ban Giám hiệu")

    async def fake_perm():
        return "leaders"

    monkeypatch.setattr("app.services.document_service.fetch_upload_permission_setting", fake_perm)

    bad_file = UploadFile(filename="virus.exe", file=BytesIO(b"abc"))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            svc.upload_document(
                admin, file=bad_file, title="Test", category="Bảo hành", access_scope="ALL", needs_ocr=False
            )
        )
    assert exc.value.status_code == 400


def test_upload_50mb_limit_boundary(monkeypatch):
    from app.core.config import get_settings

    assert get_settings().max_file_size_bytes == 50 * 1024 * 1024
    created_sizes: list[int] = []

    class FakeLimitRepo(FakeDocRepo):
        def create_document(self, **kwargs):
            created_sizes.append(kwargs["file_size_bytes"])
            return _make_doc_row(kwargs["doc_id"], title=kwargs["title"], file_size_bytes=kwargs["file_size_bytes"], status="PENDING")

    async def fake_perm():
        return "leaders"

    async def fake_publish(_doc_id: str, mode: str = "full", expected_version=None, **_kw):
        return None

    uploaded_lengths: list[int] = []
    monkeypatch.setattr("app.services.document_service.fetch_upload_permission_setting", fake_perm)
    monkeypatch.setattr("app.services.document_service.minio_client.upload_bytes", lambda *, object_key, data, content_type: uploaded_lengths.append(len(data)))
    monkeypatch.setattr("app.services.document_service.rabbitmq_client.publish_processing_event", fake_publish)

    svc = DocumentService(FakeLimitRepo())
    admin = AuthUser("1", "a@k.vn", "Admin", "ADMIN", "Ban Giám hiệu")

    oversized = UploadFile(filename="too_big.txt", file=BytesIO(b"a" * (50 * 1024 * 1024 + 1)))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(svc.upload_document(admin, file=oversized, title="Quá dung lượng", category="Khác", access_scope="ALL", needs_ocr=False))
    assert exc.value.status_code == 413
    assert "50MB" in exc.value.detail

    valid_45mb = 45 * 1024 * 1024
    ok_file = UploadFile(filename="valid_45mb.txt", file=BytesIO(b"a" * valid_45mb))
    res = asyncio.run(svc.upload_document(admin, file=ok_file, title="Hợp lệ 45MB", category="Khác", access_scope="ALL", needs_ocr=False))
    assert res.fileSizeBytes == valid_45mb
    assert uploaded_lengths == [valid_45mb]
    assert created_sizes == [valid_45mb]


def test_reprocess_document_passes_force_ocr_and_publishes_event(monkeypatch):
    recorded_force_ocr: list[bool] = []
    published_events: list[tuple[str, str]] = []

    class FakeReprocessRepo(FakeDocRepo):
        def mark_for_reprocess(self, doc_id, *, mode="full", force_ocr: bool = False):
            recorded_force_ocr.append(force_ocr)
            self.docs[doc_id]["status"] = "PENDING"
            self.docs[doc_id]["needs_ocr"] = force_ocr
            return self.docs[doc_id]

    async def fake_publish(doc_id: str, mode: str = "full", **_kw):
        published_events.append((doc_id, mode))

    monkeypatch.setattr("app.services.document_service.rabbitmq_client.publish_processing_event", fake_publish)
    svc = DocumentService(FakeReprocessRepo([_make_doc_row("doc-123", access_scope="PHONG_DAO_TAO")]))
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "Phòng Đào tạo")

    res_auto = asyncio.run(svc.reprocess_document("doc-123", km, force_ocr=False))
    res_force = asyncio.run(svc.reprocess_document("doc-123", km, force_ocr=True))
    assert recorded_force_ocr == [False, True]
    assert res_auto.needsOcr is False
    assert res_force.needsOcr is True
    assert published_events == [("doc-123", "full"), ("doc-123", "full")]


def test_compute_validity_exact_boundaries_and_unknown_vs_no_expiry():
    # Key bug fix: on 2026-12-21, window 2027-01-01..2027-01-10 MUST be UPCOMING (not EXPIRING_SOON)!
    assert compute_validity(date(2027, 1, 1), date(2027, 1, 10), today=date(2026, 12, 21)) == ("UPCOMING", "Chưa có hiệu lực")
    # Inclusive end date: still usable ON 2027-01-10 (EXPIRING_SOON), expired ON 2027-01-11
    assert compute_validity(date(2027, 1, 1), date(2027, 1, 10), today=date(2027, 1, 10)) == ("EXPIRING_SOON", "Sắp hết hạn")
    assert compute_validity(date(2027, 1, 1), date(2027, 1, 10), today=date(2027, 1, 11)) == ("EXPIRED", "Hết hiệu lực")
    assert compute_validity(date(2026, 11, 15), date(2027, 3, 15), today=date(2026, 12, 18)) == ("ACTIVE", "Còn hiệu lực")
    assert compute_validity(date(2027, 5, 1), date(2027, 4, 1), today=date(2026, 12, 21)) == ("CONFLICT", "Xung đột ngày hiệu lực")
    # Confirmed unlimited vs missing dates (UNKNOWN)
    assert compute_validity(None, None, "Không thời hạn", validity_mode="CONFIRMED_NO_EXPIRY", today=date(2026, 12, 21)) == ("NO_EXPIRY", "Không thời hạn")
    assert compute_validity(None, None, "Áp dụng học kỳ II năm học 2026 - 2027", today=date(2026, 12, 21)) == ("UNKNOWN", "Chưa rõ thời hạn")

    dto = to_document_response(
        _make_doc_row(
            "doc-meta-1",
            document_code="134/KH-ĐHV",
            document_type="Kế hoạch",
            issued_date=date(2026, 11, 11),
            effective_from=date(2026, 11, 15),
            effective_to=date(2027, 1, 24),
        )
    )
    assert dto.documentCode == "134/KH-ĐHV"
    assert dto.issuedDate == "2026-11-11"

    svc = DocumentService(FakeDocRepo([_make_doc_row("doc-meta-1")]))
    applied = svc.apply_processing_result(
        "doc-meta-1",
        ProcessingResultUpdate(
            status="INDEXED",
            title="Kế hoạch HK II",
            document_code="134/KH-ĐHV",
            issued_date="2026-11-11",
        ),
    )
    assert applied.documentCode == "134/KH-ĐHV"
    assert applied.issuedDate == "2026-11-11"


def test_verify_evidence_legacy_reconciliation_as_of_and_conflict():
    doc_old = _make_doc_row(
        "d-old",
        title="Quy định 2026",
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        workflow_status="SUPERSEDED",
    )
    doc_new = _make_doc_row(
        "d-new",
        title="Quy định 2027",
        effective_from=date(2027, 1, 1),
        workflow_status="PUBLISHED",
        validity_mode="START_ONLY",
    )
    doc_revoked = _make_doc_row("d-rev", workflow_status="REVOKED")
    doc_conf_a = _make_doc_row("d-ca", title="VB A", document_code="10/QĐ-ĐHV")
    doc_conf_b = _make_doc_row("d-cb", title="VB B", document_code="10/QĐ-ĐHV")

    sections = {
        "d-old": [{"id": "s-old", "stable_section_id": "s-old", "source_kind": "EXTRACTED_TEXT", "location": "Mục 1", "heading": "H", "content": "Thời hạn xử lý là 5 ngày làm việc."}],
        "d-new": [{"id": "s-new", "stable_section_id": "s-new", "source_kind": "EXTRACTED_TEXT", "location": "Mục 1", "heading": "H", "content": "Thời hạn xử lý là 7 ngày làm việc."}],
        "d-ca": [{"id": "s-ca", "stable_section_id": "s-ca", "source_kind": "EXTRACTED_TEXT", "location": "Mục 1", "heading": "H", "content": "Nội dung A."}],
        "d-cb": [{"id": "s-cb", "stable_section_id": "s-cb", "source_kind": "EXTRACTED_TEXT", "location": "Mục 1", "heading": "H", "content": "Nội dung B."}],
    }
    svc = DocumentService(FakeDocRepo([doc_old, doc_new, doc_revoked, doc_conf_a, doc_conf_b], sections=sections))

    # Historical as_of = 2026-12-31 -> returns d-old (5 ngày) reconciled from legacy point; drops d-new (UPCOMING) & d-rev (REVOKED)!
    res_hist = svc.verify_evidence(
        VerifyEvidenceRequest(
            user_role="EMPLOYEE",
            as_of_date="2026-12-31",
            include_superseded_for_history=True,
            candidates=[
                EvidenceCandidate(document_id="d-old", source_kind="LEGACY_UNKNOWN", content="Thời hạn xử lý là 5 ngày làm việc.", score=0.9),
                EvidenceCandidate(document_id="d-new", source_kind="EXTRACTED_TEXT", section_id="s-new", content="Thời hạn xử lý là 7 ngày làm việc.", score=0.85),
                EvidenceCandidate(document_id="d-rev", source_kind="EXTRACTED_TEXT", section_id="s-rev", content="Đã thu hồi", score=0.99),
            ],
        )
    )
    assert [v["document_id"] for v in res_hist.verified_chunks] == ["d-old"]
    assert res_hist.verified_chunks[0]["source_kind"] == "EXTRACTED_TEXT"
    assert res_hist.verified_chunks[0]["section_id"] == "s-old"

    # Un-superseded docs with same code -> conflict_groups populated!
    res_conf = svc.verify_evidence(
        VerifyEvidenceRequest(
            user_role="EMPLOYEE",
            as_of_date="2026-12-21",
            candidates=[
                EvidenceCandidate(document_id="d-ca", source_kind="EXTRACTED_TEXT", section_id="s-ca", content="Nội dung A.", score=0.9),
                EvidenceCandidate(document_id="d-cb", source_kind="EXTRACTED_TEXT", section_id="s-cb", content="Nội dung B.", score=0.88),
            ],
        )
    )
    assert len(res_conf.conflict_groups) == 1


def test_workflow_delete_minio_failure_and_manual_lock_update(monkeypatch):
    doc = _make_doc_row("doc-w", access_scope="PHONG_DAO_TAO", status="INDEXED", workflow_status="DRAFT")
    repo = FakeDocRepo(
        [doc],
        sections={"doc-w": [{"id": "s1", "stable_section_id": "s1", "source_kind": "EXTRACTED_TEXT", "location": "Mục 1", "heading": "H", "content": "Nội dung."}]},
    )
    svc = DocumentService(repo)
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "Phòng Đào tạo")
    emp = AuthUser("3", "e@k.vn", "Emp", "EMPLOYEE", "Phòng Đào tạo")

    # Cannot publish if Qdrant has 0 vectors
    async def zero_pts(_id):
        return 0

    monkeypatch.setattr("app.services.document_service.get_document_points_count", zero_pts)
    with pytest.raises(HTTPException) as exc_pub:
        asyncio.run(svc.apply_workflow_action("doc-w", km, WorkflowActionRequest(action="approve_publish")))
    assert exc_pub.value.status_code == 409

    # Publish succeeds once vectors exist, then revoke propagates payload
    async def two_pts(_id):
        return 2

    payload_updates = []

    async def fake_upd_payload(doc_id, pl):
        payload_updates.append((doc_id, pl))

    monkeypatch.setattr("app.services.document_service.get_document_points_count", two_pts)
    monkeypatch.setattr("app.services.document_service.update_document_payload_in_qdrant", fake_upd_payload)

    pub_res = asyncio.run(svc.apply_workflow_action("doc-w", km, WorkflowActionRequest(action="approve_publish")))
    assert pub_res.workflowStatus == "PUBLISHED"
    excerpt = svc.get_document_excerpt("doc-w", emp, section_id="s1")
    assert excerpt.content == "Nội dung."

    rev_res = asyncio.run(svc.apply_workflow_action("doc-w", km, WorkflowActionRequest(action="revoke", note="Hết áp dụng")))
    assert rev_res.workflowStatus == "REVOKED"
    assert payload_updates[-1][1]["workflow_status"] == "REVOKED"

    # check_access blocks EMPLOYEE on REVOKED immediately
    chk = svc.check_access(CheckAccessRequest(user_role="EMPLOYEE", user_department="Phòng Đào tạo", document_ids=["doc-w"]))
    assert chk.statuses["doc-w"].allowed is False

    # Metadata-only update locks edited field & uses update_payload (NOT full reprocess!)
    upd_res = asyncio.run(svc.update_document("doc-w", km, UpdateDocumentRequest(title="Tiêu đề sửa tay")))
    assert "title" in upd_res.manualLockedFields
    assert upd_res.versionNumber == 2

    # delete_document MUST NOT swallow MinIO errors!
    async def ok_del_vec(_id):
        return None

    def fail_minio(_b, _k):
        raise RuntimeError("MinIO unreachable")

    monkeypatch.setattr("app.services.document_service.delete_document_vectors", ok_del_vec)
    monkeypatch.setattr("app.services.document_service.minio_client.delete_object", fail_minio)
    with pytest.raises(HTTPException) as exc_del:
        asyncio.run(svc.delete_document("doc-w", km))
    assert exc_del.value.status_code == 502
    assert "doc-w" in repo.docs  # Postgres row kept so deletion can be retried!
    assert "error:" in repo.deletion_states["doc-w"]["minio"]


def test_document_repository_escapes_ilike_and_parameterizes_sqli():
    from app.repositories.document_repository import DocumentRepository

    executed = []

    class FakeCursor:
        def fetchall(self):
            return []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            executed.append((sql, params))
            return FakeCursor()

    class FakePool:
        def connection(self):
            return FakeConn()

    repo = DocumentRepository(FakePool())
    payload = "100%_test' OR '1'='1; --"
    repo.list_documents(allowed_scopes=["ALL"], search=payload)
    assert len(executed) == 1
    sql, params = executed[0]
    assert payload not in sql
    assert "ESCAPE '\\'" in sql
    assert params[0] == ["ALL"]
    assert params[1] == "%100\\%\\_test' OR '1'='1; --%"
