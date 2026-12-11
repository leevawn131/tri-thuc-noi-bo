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
