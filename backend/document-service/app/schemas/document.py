from datetime import date, datetime, timedelta
from typing import Literal
from pydantic import BaseModel, Field


VALID_ACCESS_SCOPES: tuple[str, ...] = (
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
    "ADMIN_ONLY",
)
AccessScope = Literal[
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
    "ADMIN_ONLY",
]
DocumentStatus = Literal["PENDING", "PROCESSING", "INDEXED", "FAILED"]
ValidityStatus = Literal["ACTIVE", "EXPIRING_SOON", "EXPIRED", "UPCOMING", "NO_EXPIRY"]

DOCUMENT_TYPES: tuple[str, ...] = (
    "Kế hoạch",
    "Quy định",
    "Thông báo",
    "Quyết định",
    "Hướng dẫn",
    "Công văn",
    "Quy trình",
    "Biên bản",
    "Khác",
)

_UNLIMITED_NOTE_KEYWORDS = ("không thời hạn", "vô thời hạn", "chưa xác định")


class DocumentSectionDTO(BaseModel):
    id: str | None = None
    location: str
    heading: str
    content: str


class ProcessingLogDTO(BaseModel):
    id: str
    stage: str
    status: str
    message: str
    createdAt: str


class DocumentResponse(BaseModel):
    id: str
    title: str
    originalFilename: str
    category: str
    documentCode: str | None = None
    documentType: str = "Chưa phân loại"
    summary: str | None = None
    issuingBody: str | None = None
    issuedDate: str | None = None
    effectiveFrom: str | None = None
    effectiveTo: str | None = None
    validityNote: str | None = None
    validityStatus: ValidityStatus = "NO_EXPIRY"
    validityLabel: str = "Không thời hạn"
    signer: str | None = None
    recipients: str | None = None
    accessScope: AccessScope
    status: DocumentStatus
    source: str
    fileSize: str
    fileSizeBytes: int
    needsOcr: bool
    ocrUsed: bool
    citationCount: int
    errorMessage: str | None = None
    updatedAt: str
    createdAt: str
    sectionCount: int = 0
    contentPreview: str | None = None
    sections: list[DocumentSectionDTO] = []
    processingLogs: list[ProcessingLogDTO] = []


class UpdateDocumentRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=120)
    documentCode: str | None = Field(default=None, max_length=120)
    documentType: str | None = Field(default=None, min_length=1, max_length=120)
    summary: str | None = Field(default=None, max_length=4000)
    issuingBody: str | None = Field(default=None, max_length=255)
    issuedDate: str | None = Field(default=None, max_length=32)
    effectiveFrom: str | None = Field(default=None, max_length=32)
    effectiveTo: str | None = Field(default=None, max_length=32)
    validityNote: str | None = Field(default=None, max_length=500)
    signer: str | None = Field(default=None, max_length=255)
    recipients: str | None = Field(default=None, max_length=1000)
    accessScope: AccessScope | None = None
    sections: list[DocumentSectionDTO] | None = None


class ReprocessDocumentRequest(BaseModel):
    forceOcr: bool = False


class ProcessingLogInput(BaseModel):
    stage: str
    status: str
    message: str


class ProcessingResultUpdate(BaseModel):
    status: DocumentStatus
    title: str | None = None
    document_code: str | None = None
    document_type: str | None = None
    category: str | None = None
    summary: str | None = None
    issuing_body: str | None = None
    issued_date: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    validity_note: str | None = None
    signer: str | None = None
    recipients: str | None = None
    ocr_used: bool | None = None
    source: str | None = None
    error_message: str | None = None
    sections: list[DocumentSectionDTO] | None = None
    logs: list[ProcessingLogInput] = []


class InternalDocumentInfo(BaseModel):
    id: str
    title: str
    original_filename: str
    category: str
    document_code: str | None = None
    document_type: str = "Chưa phân loại"
    summary: str | None = None
    issuing_body: str | None = None
    issued_date: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    validity_note: str | None = None
    signer: str | None = None
    recipients: str | None = None
    access_scope: AccessScope
    status: DocumentStatus
    mime_type: str
    minio_bucket: str
    minio_object_key: str
    needs_ocr: bool
    sections: list[DocumentSectionDTO] = []


class DocumentStatsResponse(BaseModel):
    totalDocuments: int
    indexedCount: int
    processingCount: int
    failedCount: int


def parse_iso_date(val: str | date | datetime | None) -> date | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    raw = str(val).strip()
    if not raw:
        return None
    return date.fromisoformat(raw[:10])


def format_iso_date(val: str | date | datetime | None) -> str | None:
    parsed = parse_iso_date(val)
    return parsed.isoformat() if parsed else None


def compute_validity(
    effective_from: str | date | datetime | None,
    effective_to: str | date | datetime | None,
    validity_note: str | None = None,
    *,
    today: date | None = None,
) -> tuple[ValidityStatus, str]:
    ref_today = today or date.today()
    start_date = parse_iso_date(effective_from)
    end_date = parse_iso_date(effective_to)
    note = (validity_note or "").strip().lower()

    if end_date is not None:
        if end_date < ref_today:
            return "EXPIRED", "Hết hiệu lực"
        if end_date <= ref_today + timedelta(days=30):
            return "EXPIRING_SOON", "Sắp hết hạn"

    if start_date is not None and start_date > ref_today:
        return "UPCOMING", "Chưa có hiệu lực"

    if end_date is not None or start_date is not None:
        return "ACTIVE", "Còn hiệu lực"

    if note and not any(kw in note for kw in _UNLIMITED_NOTE_KEYWORDS):
        return "ACTIVE", "Còn hiệu lực"

    return "NO_EXPIRY", "Không thời hạn"


def format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024
    if kb < 1024:
        return f"{max(1, round(kb))} KB"
    return f"{kb / 1024:.1f} MB"


def format_vn_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.strftime("%d/%m/%Y")
