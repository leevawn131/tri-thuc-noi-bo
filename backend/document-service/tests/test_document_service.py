import asyncio
from io import BytesIO
from fastapi import HTTPException, UploadFile
import pytest

from app.services.document_service import (
    AuthUser,
    DocumentService,
    can_manage_document,
    compute_allowed_scopes,
)


class FakeDocRepo:
    def __init__(self):
        self.docs = {}

    def get_document(self, doc_id):
        return self.docs.get(doc_id)


def test_document_rbac_scopes():
    admin = AuthUser("1", "a@k.vn", "Admin", "ADMIN", "Ban Giám hiệu")
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "Phòng Đào tạo")
    emp_daotao = AuthUser("3", "d@k.vn", "Đào tạo", "EMPLOYEE", "Phòng Đào tạo")
    emp_hssv = AuthUser("4", "h@k.vn", "HSSV", "EMPLOYEE", "Phòng CT HSSV")
    emp_hcth = AuthUser("5", "e@k.vn", "HC-TH", "EMPLOYEE", "Phòng HC-TH")

    assert compute_allowed_scopes(admin) == [
        "ALL",
        "PHONG_DAO_TAO",
        "PHONG_CT_HSSV",
        "PHONG_KH_TC",
        "KHOA_VIEN",
        "ADMIN_ONLY",
    ]
    assert compute_allowed_scopes(km) == [
        "ALL",
        "PHONG_DAO_TAO",
        "PHONG_CT_HSSV",
        "PHONG_KH_TC",
        "KHOA_VIEN",
    ]
    assert compute_allowed_scopes(emp_daotao) == ["ALL", "PHONG_DAO_TAO"]
    assert compute_allowed_scopes(emp_hssv) == ["ALL", "PHONG_CT_HSSV"]
    assert compute_allowed_scopes(emp_hcth) == ["ALL"]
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
                admin,
                file=bad_file,
                title="Test",
                category="Bảo hành",
                access_scope="ALL",
                needs_ocr=False,
            )
        )
    assert exc.value.status_code == 400


def test_reprocess_document_passes_force_ocr_and_publishes_event(monkeypatch):
    from datetime import datetime, timezone

    recorded_force_ocr: list[bool] = []
    published_events: list[tuple[str, str]] = []

    class FakeReprocessRepo:
        def __init__(self):
            self.doc = {
                "id": "doc-123",
                "title": "Hợp đồng scan",
                "original_filename": "contract.pdf",
                "category": "Bảo hành",
                "access_scope": "PHONG_DAO_TAO",
                "status": "INDEXED",
                "source": "Tải lên trực tiếp",
                "mime_type": "application/pdf",
                "file_size_bytes": 1024,
                "minio_bucket": "knowdesk-documents",
                "minio_object_key": "doc-123/source.pdf",
                "needs_ocr": False,
                "ocr_used": False,
                "citation_count": 0,
                "error_message": None,
                "uploaded_by": "1",
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }

        def get_document(self, doc_id):
            return self.doc if doc_id == self.doc["id"] else None

        def mark_for_reprocess(self, doc_id, *, force_ocr: bool = False):
            recorded_force_ocr.append(force_ocr)
            self.doc["status"] = "PENDING"
            self.doc["needs_ocr"] = force_ocr
            return self.doc

        def get_sections(self, _doc_id):
            return []

        def get_logs(self, _doc_id):
            return []

    async def fake_publish(doc_id: str, mode: str = "full"):
        published_events.append((doc_id, mode))

    monkeypatch.setattr("app.services.document_service.rabbitmq_client.publish_processing_event", fake_publish)

    svc = DocumentService(FakeReprocessRepo())
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "Phòng Đào tạo")

    res_auto = asyncio.run(svc.reprocess_document("doc-123", km, force_ocr=False))
    res_force = asyncio.run(svc.reprocess_document("doc-123", km, force_ocr=True))

    assert recorded_force_ocr == [False, True]
    assert res_auto.needsOcr is False
    assert res_force.needsOcr is True
    assert published_events == [("doc-123", "full"), ("doc-123", "full")]


def test_compute_validity_all_states_and_metadata_response():
    from datetime import date, datetime, timezone
    from app.schemas.document import ProcessingResultUpdate, compute_validity
    from app.services.document_service import to_document_response

    ref = date(2026, 12, 18)
    assert compute_validity(date(2026, 11, 1), date(2026, 12, 10), today=ref) == ("EXPIRED", "Hết hiệu lực")
    assert compute_validity(date(2026, 11, 1), date(2027, 1, 10), today=ref) == ("EXPIRING_SOON", "Sắp hết hạn")
    assert compute_validity(date(2027, 2, 1), date(2027, 6, 1), today=ref) == ("UPCOMING", "Chưa có hiệu lực")
    assert compute_validity(date(2026, 11, 15), date(2027, 3, 15), today=ref) == ("ACTIVE", "Còn hiệu lực")
    assert compute_validity(None, None, "Không thời hạn", today=ref) == ("NO_EXPIRY", "Không thời hạn")
    assert compute_validity(None, None, "Áp dụng học kỳ II năm học 2026 - 2027", today=ref) == (
        "ACTIVE",
        "Còn hiệu lực",
    )

    recorded_updates: list[dict] = []

    class FakeMetadataRepo:
        def __init__(self):
            self.row = {
                "id": "doc-meta-1",
                "title": "134_KH_DHV.pdf",
                "original_filename": "134_KH_DHV.pdf",
                "category": "Chưa phân loại",
                "document_type": "Chưa phân loại",
                "access_scope": "ALL",
                "status": "PROCESSING",
                "source": "Tải lên trực tiếp",
                "mime_type": "application/pdf",
                "file_size_bytes": 2048,
                "minio_bucket": "knowdesk-documents",
                "minio_object_key": "doc-meta-1/source.pdf",
                "needs_ocr": False,
                "ocr_used": False,
                "citation_count": 0,
                "error_message": None,
                "uploaded_by": "1",
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }

        def apply_processing_result(self, doc_id, **kwargs):
            recorded_updates.append(kwargs)
            for k, v in kwargs.items():
                if k not in {"logs", "sections"}:
                    self.row[k] = v
            return self.row

        def get_sections(self, _doc_id):
            return []

        def get_logs(self, _doc_id):
            return []

    dto = to_document_response(
        {
            **FakeMetadataRepo().row,
            "document_code": "134/KH-ĐHV",
            "document_type": "Kế hoạch",
            "category": "Kế hoạch",
            "summary": "Kế hoạch đăng ký học và thanh toán học phí HK II 2026-2027.",
            "issuing_body": "Trường Đại học Vinh",
            "issued_date": date(2026, 11, 11),
            "effective_from": date(2026, 11, 15),
            "effective_to": date(2027, 1, 24),
            "validity_note": "15/11/2026 - 24/01/2027",
            "signer": "PGS. TS. Trần Bá Tiến",
            "recipients": "Các đơn vị đào tạo, CVHT, Sinh viên",
        }
    )
    assert dto.documentCode == "134/KH-ĐHV"
    assert dto.documentType == "Kế hoạch"
    assert dto.issuedDate == "2026-11-11"
    assert dto.effectiveTo == "2027-01-24"

    svc = DocumentService(FakeMetadataRepo())
    applied = svc.apply_processing_result(
        "doc-meta-1",
        ProcessingResultUpdate(
            status="INDEXED",
            title="Kế hoạch tổ chức đăng ký học HK II",
            document_code="134/KH-ĐHV",
            document_type="Kế hoạch",
            category="Kế hoạch",
            summary="Tóm tắt kế hoạch đăng ký học.",
            issuing_body="Trường Đại học Vinh",
            issued_date="2026-11-11",
            effective_from="2026-11-15",
            effective_to="2027-01-24",
            validity_note="15/11/2026 - 24/01/2027",
            signer="PGS. TS. Trần Bá Tiến",
            recipients="Các đơn vị đào tạo",
        ),
    )
    assert applied.documentCode == "134/KH-ĐHV"
    assert applied.documentType == "Kế hoạch"
    assert applied.issuingBody == "Trường Đại học Vinh"
    assert recorded_updates[0]["issued_date"] == date(2026, 11, 11)
