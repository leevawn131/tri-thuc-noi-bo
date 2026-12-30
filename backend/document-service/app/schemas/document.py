from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo
from pydantic import BaseModel, Field

BUSINESS_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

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
WorkflowStatus = Literal["DRAFT", "PENDING_REVIEW", "PUBLISHED", "SUPERSEDED", "REVOKED"]
ReviewStatus = Literal["LEGACY_UNVERIFIED", "NEEDS_REVIEW", "APPROVED", "CONFLICT"]
ValidityMode = Literal["UNKNOWN", "CONFIRMED_NO_EXPIRY", "START_ONLY", "BOUNDED", "CONFLICT"]
ValidityStatus = Literal[
    "ACTIVE",
    "EXPIRING_SOON",
    "EXPIRED",
    "UPCOMING",
    "NO_EXPIRY",
    "UNKNOWN",
    "CONFLICT",
]
SourceKind = Literal[
    "EXTRACTED_TEXT",
    "OCR_TEXT",
    "HUMAN_APPROVED",
    "TABLE_ROW",
    "METADATA",
    "AI_SUMMARY",
]
ProcessingMode = Literal[
    "full",
    "reindex_sections",
    "update_payload",
    "reextract_metadata",
    "ocr_pages",
]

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

_CONFIRMED_UNLIMITED_KEYWORDS = ("không thời hạn", "vô thời hạn", "hiệu lực lâu dài")


class DocumentSectionDTO(BaseModel):
    id: str | None = None
    stableSectionId: str | None = None
    location: str
    heading: str
    displayHeading: str | None = None
    content: str
    sourceKind: str = "EXTRACTED_TEXT"
    versionNumber: int = 1
    pageNumber: int | None = None
    pageEnd: int | None = None
    charStart: int | None = None
    charEnd: int | None = None
    sheetName: str | None = None
    rowStart: int | None = None
    rowEnd: int | None = None
    contentHash: str | None = None
    manuallyEdited: bool = False


class InternalSectionDTO(BaseModel):
    id: str | None = None
    stable_section_id: str | None = None
    location: str
    heading: str
    display_heading: str | None = None
    content: str
    source_kind: str = "EXTRACTED_TEXT"
    version_number: int = 1
    page_number: int | None = None
    page_end: int | None = None
    char_start: int | None = None
    char_end: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    content_hash: str | None = None
    manually_edited: bool = False


class StructureNodeDTO(BaseModel):
    id: str | None = None
    documentId: str | None = None
    versionNumber: int = 1
    stableNodeId: str
    parentStableNodeId: str | None = None
    nodeType: str
    ordinalLabel: str | None = None
    clausePath: str
    normClauseKey: str
    rawHeading: str | None = None
    displayLabel: str
    stableSectionId: str | None = None
    charStart: int | None = None
    charEnd: int | None = None
    pageStart: int | None = None
    pageEnd: int | None = None
    nodeOrder: int = 1
    sourceMethod: str = "rule"
    confidence: float = 1.0


class DocumentRelationDTO(BaseModel):
    id: str
    sourceDocumentId: str
    sourceVersionNumber: int = 1
    sourceTitle: str | None = None
    sourceDocumentCode: str | None = None
    sourceStableSectionId: str | None = None
    sourcePage: int | None = None
    sourceCharStart: int | None = None
    sourceCharEnd: int | None = None
    evidenceExcerpt: str
    evidenceHash: str
    targetDocumentId: str | None = None
    targetTitle: str | None = None
    targetDocumentCode: str | None = None
    targetStableNodeId: str | None = None
    targetRawCode: str | None = None
    targetNormCode: str | None = None
    targetIssuedDate: str | None = None
    targetIssuingBody: str | None = None
    targetClausePath: str | None = None
    targetNormClauseKey: str | None = None
    targetScope: str = "DOCUMENT"
    candidateTargetIds: list[str] = Field(default_factory=list)
    candidateTargets: list[dict[str, Any]] = Field(default_factory=list)
    relationType: str
    replacementText: str | None = None
    replacedPhrase: str | None = None
    conditionNote: str | None = None
    audienceScope: str | None = None
    effectiveFrom: str | None = None
    effectiveTo: str | None = None
    resolutionStatus: str = "UNRESOLVED"
    approvalStatus: str = "PROPOSED"
    confidence: float = 0.8
    extractionMethod: str = "rule"
    ruleVersion: str = "v1"
    approvedBy: str | None = None
    approvedAt: str | None = None
    changeReason: str | None = None
    createdAt: str = ""
    updatedAt: str = ""


class DocumentRelationsResponse(BaseModel):
    outgoing: list[DocumentRelationDTO] = Field(default_factory=list)
    incoming: list[DocumentRelationDTO] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)


class CreateRelationRequest(BaseModel):
    targetDocumentId: str | None = None
    targetRawCode: str | None = Field(default=None, max_length=120)
    targetIssuedDate: str | None = None
    targetIssuingBody: str | None = Field(default=None, max_length=255)
    targetClausePath: str | None = Field(default=None, max_length=200)
    targetScope: Literal["DOCUMENT", "CLAUSE", "PHRASE", "APPENDIX"] = "DOCUMENT"
    relationType: Literal[
        "CITES", "BASIS", "AMENDS", "SUPPLEMENTS", "REPEALS", "SUPERSEDES",
        "REPLACES_PHRASE", "CORRIGENDUM", "EXTENDS", "SUSPENDS", "RESTORES",
        "ATTACHED_REGULATION", "HAS_APPENDIX", "CANDIDATE_SIMILAR",
    ]
    sourceStableSectionId: str | None = None
    sourcePage: int | None = None
    evidenceExcerpt: str = Field(min_length=1, max_length=2000)
    replacementText: str | None = Field(default=None, max_length=2000)
    replacedPhrase: str | None = Field(default=None, max_length=500)
    conditionNote: str | None = Field(default=None, max_length=500)
    audienceScope: str | None = Field(default=None, max_length=200)
    effectiveFrom: str | None = None
    effectiveTo: str | None = None
    approveImmediately: bool = False
    changeReason: str | None = Field(default=None, max_length=500)


class UpdateRelationRequest(BaseModel):
    action: Literal["approve", "reject", "update", "mark_recheck"] | None = None
    targetDocumentId: str | None = None
    targetRawCode: str | None = Field(default=None, max_length=120)
    targetClausePath: str | None = Field(default=None, max_length=200)
    targetScope: Literal["DOCUMENT", "CLAUSE", "PHRASE", "APPENDIX"] | None = None
    relationType: Literal[
        "CITES", "BASIS", "AMENDS", "SUPPLEMENTS", "REPEALS", "SUPERSEDES",
        "REPLACES_PHRASE", "CORRIGENDUM", "EXTENDS", "SUSPENDS", "RESTORES",
        "ATTACHED_REGULATION", "HAS_APPENDIX", "CANDIDATE_SIMILAR",
    ] | None = None
    replacementText: str | None = Field(default=None, max_length=2000)
    replacedPhrase: str | None = Field(default=None, max_length=500)
    conditionNote: str | None = Field(default=None, max_length=500)
    audienceScope: str | None = Field(default=None, max_length=200)
    effectiveFrom: str | None = None
    effectiveTo: str | None = None
    evidenceExcerpt: str | None = Field(default=None, min_length=1, max_length=2000)
    changeReason: str | None = Field(default=None, max_length=500)


class SectionOperationsPayload(BaseModel):
    upsert: list[DocumentSectionDTO] = Field(default_factory=list)
    deleteIds: list[str] = Field(default_factory=list)
    displayHeadings: dict[str, str | None] = Field(default_factory=dict)


class ProcessingLogDTO(BaseModel):
    id: str
    stage: str
    status: str
    message: str
    createdAt: str


class DocumentRevisionDTO(BaseModel):
    id: str
    documentId: str
    versionNumber: int
    action: str
    actorId: str | None = None
    actorName: str | None = None
    snapshot: dict[str, Any] = Field(default_factory=dict)
    note: str | None = None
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
    validityMode: ValidityMode = "UNKNOWN"
    validityStatus: ValidityStatus = "UNKNOWN"
    validityLabel: str = "Chưa rõ thời hạn"
    signer: str | None = None
    recipients: str | None = None
    accessScope: AccessScope
    status: DocumentStatus
    workflowStatus: WorkflowStatus = "PUBLISHED"
    reviewStatus: ReviewStatus = "LEGACY_UNVERIFIED"
    versionNumber: int = 1
    activeIndexVersion: int = 1
    supersedesDocumentId: str | None = None
    supersededByDocumentId: str | None = None
    approvedBy: str | None = None
    approvedAt: str | None = None
    revokedBy: str | None = None
    revokedAt: str | None = None
    revocationReason: str | None = None
    fieldProvenance: dict[str, Any] = Field(default_factory=dict)
    manualLockedFields: list[str] = Field(default_factory=list)
    sectionsManuallyEdited: bool = False
    extractedMilestones: list[dict[str, Any]] = Field(default_factory=list)
    referencedDocuments: list[dict[str, Any]] = Field(default_factory=list)
    contentHash: str | None = None
    embeddingProvider: str | None = None
    embeddingModel: str | None = None
    embeddingDim: int | None = None
    pendingIndexVersion: int | None = None
    scopeReviewRequired: bool = False
    source: str
    sourceUrl: str | None = None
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


class DocumentExcerptResponse(BaseModel):
    docId: str
    docTitle: str
    documentCode: str | None = None
    documentVersion: int = 1
    activeDocumentVersion: int = 1
    versionMismatch: bool = False
    workflowStatus: str = "PUBLISHED"
    reviewStatus: str = "LEGACY_UNVERIFIED"
    validityStatus: ValidityStatus = "UNKNOWN"
    validityLabel: str = "Chưa rõ thời hạn"
    effectiveFrom: str | None = None
    effectiveTo: str | None = None
    sectionId: str | None = None
    location: str
    heading: str
    displayHeading: str | None = None
    content: str
    contentHash: str | None = None
    sourceKind: str = "EXTRACTED_TEXT"
    sheetName: str | None = None
    rowStart: int | None = None
    rowEnd: int | None = None
    pageNumber: int | None = None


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
    validityMode: ValidityMode | None = None
    signer: str | None = Field(default=None, max_length=255)
    recipients: str | None = Field(default=None, max_length=1000)
    accessScope: AccessScope | None = None
    sections: list[DocumentSectionDTO] | None = None
    sectionOps: SectionOperationsPayload | None = None
    expectedVersion: int | None = None
    syncVectorMode: Literal["auto", "update_payload", "reindex_sections", "none"] = "auto"


class ReprocessDocumentRequest(BaseModel):
    mode: ProcessingMode = "full"
    forceOcr: bool = False
    overrideManual: bool = False
    targetPages: list[int] | None = None


class WorkflowActionRequest(BaseModel):
    action: Literal["submit_review", "approve_publish", "revoke", "supersede", "restore_draft"]
    note: str | None = Field(default=None, max_length=1000)
    supersedesDocumentId: str | None = None
    supersededByDocumentId: str | None = None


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
    validity_mode: ValidityMode | None = None
    signer: str | None = None
    recipients: str | None = None
    ocr_used: bool | None = None
    source: str | None = None
    error_message: str | None = None
    review_status: ReviewStatus | None = None
    active_index_version: int | None = None
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dim: int | None = None
    content_hash: str | None = None
    chunking_config: dict[str, Any] | None = None
    field_provenance: dict[str, Any] | None = None
    extracted_milestones: list[dict[str, Any]] | None = None
    referenced_documents: list[dict[str, Any]] | None = None
    sections: list[InternalSectionDTO] | None = None
    structure_nodes: list[dict[str, Any]] | None = None
    proposed_relations: list[dict[str, Any]] | None = None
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
    validity_mode: str = "UNKNOWN"
    signer: str | None = None
    recipients: str | None = None
    access_scope: AccessScope
    status: DocumentStatus
    workflow_status: str = "PUBLISHED"
    review_status: str = "LEGACY_UNVERIFIED"
    version_number: int = 1
    active_index_version: int = 1
    manual_locked_fields: list[str] = Field(default_factory=list)
    sections_manually_edited: bool = False
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dim: int | None = None
    content_hash: str | None = None
    mime_type: str
    minio_bucket: str
    minio_object_key: str
    needs_ocr: bool
    ocr_used: bool = False
    sections: list[InternalSectionDTO] = []


class EvidenceCandidate(BaseModel):
    document_id: str
    point_id: str | None = None
    chunk_id: str | None = None
    section_id: str | None = None
    stable_section_id: str | None = None
    document_version: int | None = None
    index_version: int | None = None
    source_kind: str = "LEGACY_UNKNOWN"
    location: str = ""
    heading: str = ""
    content: str = ""
    page_number: int | None = None
    sheet_name: str | None = None
    row_start: int | None = None
    row_end: int | None = None
    score: float = 0.0
    rrf_score: float | None = None
    vector_score: float | None = None
    lexical_score: float | None = None
    lanes: list[str] = Field(default_factory=list)
    exact_match: bool = False
    display_heading: str | None = None
    clause_path: str | None = None


class VerifyEvidenceRequest(BaseModel):
    user_role: str
    user_department: str = ""
    user_department_code: str = ""
    as_of_date: str | None = None
    question: str = ""
    clause_key: str | None = None
    query_intent: str | None = None
    doc_identifier_dates: list[str] = Field(default_factory=list)
    norm_codes: list[str] = Field(default_factory=list)
    clause_keys: list[str] = Field(default_factory=list)
    subqueries: list[str] = Field(default_factory=list)
    include_superseded_for_history: bool = True
    candidates: list[EvidenceCandidate] = Field(default_factory=list)
    summary_candidate_doc_ids: list[str] = Field(default_factory=list)


class VerifyEvidenceResponse(BaseModel):
    as_of_date: str
    allowed_scopes: list[str]
    verified_chunks: list[dict[str, Any]]
    dropped: list[dict[str, Any]]
    conflict_groups: list[dict[str, Any]] = Field(default_factory=list)
    effective_states: dict[str, Any] = Field(default_factory=dict)
    missing_evidence_notices: list[dict[str, Any]] = Field(default_factory=list)
    chain_truncated: bool = False


class PrepareIndexCutoverRequest(BaseModel):
    expected_version: int = Field(ge=1)
    pending_index_version: int = Field(ge=1)


class ClearPendingCutoverRequest(BaseModel):
    pending_index_version: int | None = Field(default=None, ge=1)
    active_index_version: int | None = Field(default=None, ge=1)


class LexicalSearchRequest(BaseModel):
    user_role: str
    user_department: str = ""
    user_department_code: str = ""
    query: str = ""
    norm_codes: list[str] = Field(default_factory=list)
    clause_keys: list[str] = Field(default_factory=list)
    exclude_workflow_statuses: list[str] = Field(
        default_factory=lambda: ["DRAFT", "PENDING_REVIEW", "REVOKED"]
    )
    as_of_date: str | None = None
    limit: int = Field(default=10, ge=1, le=40)


class LexicalSearchResponse(BaseModel):
    allowed_scopes: list[str]
    results: list[dict[str, Any]] = Field(default_factory=list)


class ResolveEffectiveRequest(BaseModel):
    user_role: str
    user_department: str = ""
    user_department_code: str = ""
    document_ids: list[str] = Field(default_factory=list)
    as_of_date: str | None = None
    clause_key: str | None = None
    max_depth: int = Field(default=6, ge=1, le=12)
    max_sources: int = Field(default=25, ge=1, le=60)


class CheckAccessRequest(BaseModel):
    user_role: str
    user_department: str = ""
    user_department_code: str = ""
    document_ids: list[str] = Field(default_factory=list)


class DocumentAccessStatus(BaseModel):
    document_id: str
    exists: bool
    allowed: bool
    workflow_status: str = "UNKNOWN"
    validity_status: str = "UNKNOWN"
    reason: str = ""


class CheckAccessResponse(BaseModel):
    allowed_scopes: list[str]
    statuses: dict[str, DocumentAccessStatus]


class DocumentStatsResponse(BaseModel):
    totalDocuments: int
    indexedCount: int
    processingCount: int
    failedCount: int
    needsReviewCount: int = 0
    conflictCount: int = 0
    revokedCount: int = 0


def business_today() -> date:
    return datetime.now(BUSINESS_TZ).date()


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
    validity_mode: str | None = None,
    today: date | None = None,
) -> tuple[ValidityStatus, str]:
    """Canonical validity computation in Asia/Ho_Chi_Minh timezone.

    Order:
    1. Invalid / inverted range -> CONFLICT
    2. Already ended (end < today) -> EXPIRED
    3. Not yet started (start > today) -> UPCOMING  (checked BEFORE expiring soon!)
    4. Within 30 days of end (still valid on end date inclusive) -> EXPIRING_SOON
    5. Bounded or open start already started -> ACTIVE
    6. Explicitly confirmed unlimited -> NO_EXPIRY
    7. Missing dates without confirmation -> UNKNOWN (never fake NO_EXPIRY!)
    """
    ref_today = today or business_today()
    try:
        start_date = parse_iso_date(effective_from)
        end_date = parse_iso_date(effective_to)
    except ValueError:
        return "CONFLICT", "Ngày không hợp lệ"

    if (validity_mode or "").upper() == "CONFLICT":
        return "CONFLICT", "Xung đột ngày hiệu lực"
    if start_date is not None and end_date is not None and start_date > end_date:
        return "CONFLICT", "Xung đột ngày hiệu lực"

    if end_date is not None and end_date < ref_today:
        return "EXPIRED", "Hết hiệu lực"

    if start_date is not None and start_date > ref_today:
        return "UPCOMING", "Chưa có hiệu lực"

    if end_date is not None and end_date <= ref_today + timedelta(days=30):
        return "EXPIRING_SOON", "Sắp hết hạn"

    if end_date is not None or start_date is not None:
        return "ACTIVE", "Còn hiệu lực"

    if (validity_mode or "").upper() == "CONFIRMED_NO_EXPIRY":
        return "NO_EXPIRY", "Không thời hạn"

    note = (validity_note or "").strip().lower()
    if note and any(kw in note for kw in _CONFIRMED_UNLIMITED_KEYWORDS):
        return "NO_EXPIRY", "Không thời hạn"

    return "UNKNOWN", "Chưa rõ thời hạn"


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
    return dt.astimezone(BUSINESS_TZ).strftime("%d/%m/%Y")
