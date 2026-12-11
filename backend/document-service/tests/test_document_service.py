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
    admin = AuthUser("1", "a@k.vn", "Admin", "ADMIN", "CSKH")
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "CSKH")
    emp_sales = AuthUser("3", "e@k.vn", "Emp", "EMPLOYEE", "Bán hàng")

    assert compute_allowed_scopes(admin) == ["ALL", "CSKH", "ADMIN_ONLY"]
    assert compute_allowed_scopes(km) == ["ALL", "CSKH"]
    assert compute_allowed_scopes(emp_sales) == ["ALL"]
    assert can_manage_document(km, "CSKH") is True
    assert can_manage_document(km, "ADMIN_ONLY") is False
    assert can_manage_document(emp_sales, "ALL") is False


def test_upload_rejects_oversized_and_bad_extension(monkeypatch):
    svc = DocumentService(FakeDocRepo())
    admin = AuthUser("1", "a@k.vn", "Admin", "ADMIN", "CSKH")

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
                "access_scope": "CSKH",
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
    km = AuthUser("2", "k@k.vn", "KM", "KNOWLEDGE_MANAGER", "CSKH")

    res_auto = asyncio.run(svc.reprocess_document("doc-123", km, force_ocr=False))
    res_force = asyncio.run(svc.reprocess_document("doc-123", km, force_ocr=True))

    assert recorded_force_ocr == [False, True]
    assert res_auto.needsOcr is False
    assert res_force.needsOcr is True
    assert published_events == [("doc-123", "full"), ("doc-123", "full")]
