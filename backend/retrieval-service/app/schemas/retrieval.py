from typing import Any, Literal
from pydantic import BaseModel, Field


AccessScope = Literal[
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
    "ADMIN_ONLY",
]
SourceKind = Literal[
    "EXTRACTED_TEXT",
    "OCR_TEXT",
    "HUMAN_APPROVED",
    "TABLE_ROW",
    "METADATA",
    "AI_SUMMARY",
    "LEGACY_UNKNOWN",
]
WorkflowStatus = Literal["DRAFT", "PENDING_REVIEW", "PUBLISHED", "SUPERSEDED", "REVOKED"]


class ChunkVectorItem(BaseModel):
    chunk_id: str | None = None
    chunk_hash: str | None = None
    section_id: str | None = None
    stable_section_id: str | None = None
    source_kind: SourceKind = "EXTRACTED_TEXT"
    chunk_index: int = Field(ge=0)
    location: str
    heading: str
    content: str
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    vector: list[float] = Field(min_length=1)


class IndexDocumentRequest(BaseModel):
    document_id: str
    title: str
    category: str
    access_scope: AccessScope = "ALL"
    document_version: int = Field(default=1, ge=1)
    index_version: int = Field(default=1, ge=1)
    workflow_status: WorkflowStatus = "PUBLISHED"
    review_status: str = "LEGACY_UNVERIFIED"
    document_code: str | None = None
    issued_date: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    validity_mode: str = "UNKNOWN"
    embedding_provider: str | None = None
    embedding_model: str | None = None
    stage_only: bool = False
    retain_previous_versions: bool = False
    chunks: list[ChunkVectorItem] = Field(min_length=1)


class IndexDocumentResponse(BaseModel):
    document_id: str
    indexed_chunks: int
    index_version: int
    collection: str
    staged: bool = False
    active_version_preserved: bool = False


class PayloadUpdateRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    index_version: int | None = None


class PayloadUpdateResponse(BaseModel):
    document_id: str
    updated_points: int
    previous_payloads: list[dict[str, Any]] = []


class ActivateVersionRequest(BaseModel):
    index_version: int = Field(ge=1)


class DocumentPointsResponse(BaseModel):
    document_id: str
    points: list[dict[str, Any]]


class SearchRequest(BaseModel):
    query_vector: list[float] = Field(min_length=1)
    user_role: str
    user_department: str = ""
    user_department_code: str = ""
    allowed_scopes: list[str] | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.32, ge=0.0, le=1.0)
    source_kinds: list[str] | None = None
    include_legacy: bool = True
    exclude_workflow_statuses: list[str] = Field(
        default_factory=lambda: ["DRAFT", "PENDING_REVIEW", "REVOKED"]
    )
    as_of_date: str | None = None


class SearchResultItem(BaseModel):
    point_id: str = ""
    document_id: str
    doc_title: str
    category: str
    access_scope: str
    chunk_id: str | None = None
    chunk_hash: str | None = None
    section_id: str | None = None
    stable_section_id: str | None = None
    document_version: int = 1
    index_version: int = 1
    source_kind: str = "LEGACY_UNKNOWN"
    workflow_status: str = "PUBLISHED"
    review_status: str = "LEGACY_UNVERIFIED"
    document_code: str | None = None
    issued_date: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    validity_mode: str = "UNKNOWN"
    location: str
    heading: str
    content: str
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    embedding_provider: str | None = None
    embedding_model: str | None = None
    score: float


class SearchResponse(BaseModel):
    results: list[SearchResultItem]
    allowed_scopes: list[str]
