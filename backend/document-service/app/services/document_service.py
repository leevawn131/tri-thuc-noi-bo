from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
from typing import Any
import unicodedata
import uuid
from fastapi import HTTPException, UploadFile, status

from app.clients.internal_clients import (
    delete_document_vectors,
    fetch_upload_permission_setting,
    get_document_points_count,
    update_document_payload_in_qdrant,
)
from app.core.config import get_settings
from app.infrastructure import minio_client, rabbitmq_client
from app.repositories.document_repository import DocumentRepository
from app.schemas.document import (
    CheckAccessRequest,
    CheckAccessResponse,
    CreateRelationRequest,
    ClearPendingCutoverRequest,
    DocumentAccessStatus,
    DocumentExcerptResponse,
    DocumentRelationDTO,
    DocumentRelationsResponse,
    DocumentResponse,
    DocumentRevisionDTO,
    DocumentSectionDTO,
    DocumentStatsResponse,
    InternalDocumentInfo,
    InternalSectionDTO,
    LexicalSearchRequest,
    LexicalSearchResponse,
    PrepareIndexCutoverRequest,
    ProcessingLogDTO,
    ProcessingResultUpdate,
    ResolveEffectiveRequest,
    StructureNodeDTO,
    UpdateDocumentRequest,
    UpdateRelationRequest,
    VALID_ACCESS_SCOPES,
    VerifyEvidenceRequest,
    VerifyEvidenceResponse,
    WorkflowActionRequest,
    business_today,
    compute_validity,
    format_file_size,
    format_iso_date,
    format_vn_date,
    parse_iso_date,
)
from app.services.effective_resolver import (
    amendment_key,
    canonicalize_structure_nodes,
    classify_section_against_changes,
    is_resolved_impact,
    resolve_effective_state,
    resolve_relation_clause_key,
    section_clause_keys,
    select_relevant_primary_sections,
    topic_conflict_key,
)
from app.services.relation_service import (
    EFFECTIVE_IMPACT_TYPES,
    detect_supersede_cycle,
    evidence_hash,
    extract_explicit_vietnamese_point,
    filter_relations_for_user,
    normalize_clause_key,
    normalize_doc_code_key,
    resolve_relation_target,
    strip_accents,
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}
PRIMARY_SOURCE_KINDS = frozenset(
    {"EXTRACTED_TEXT", "OCR_TEXT", "HUMAN_APPROVED", "TABLE_ROW"}
)


@dataclass
class AuthUser:
    id: str
    email: str
    full_name: str
    role: str
    department: str
    department_code: str = ""


ALL_ADMIN_SCOPES: tuple[str, ...] = VALID_ACCESS_SCOPES
MANAGER_SCOPES: tuple[str, ...] = (
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
)
DEPARTMENT_CODE_TO_SCOPE: dict[str, str | None] = {
    "BAN_GIAM_HIEU": "ADMIN_ONLY",
    "PHONG_DAO_TAO": "PHONG_DAO_TAO",
    "PHONG_CT_HSSV": "PHONG_CT_HSSV",
    "PHONG_KH_TC": "PHONG_KH_TC",
    "KHOA_VIEN": "KHOA_VIEN",
    "PHONG_HC_TH": None,
    "LEGACY_CSKH": None,  # Ambiguous legacy CSKH must NOT auto-grant PHONG_DAO_TAO!
}


def _normalize_ascii_upper(value: str) -> str:
    replaced = (value or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().upper()


def _normalize_match_text(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", (value or "").strip().lower())
    return cleaned


def department_to_scope(department: str, department_code: str = "") -> str | None:
    code = (department_code or "").strip().upper()
    if code and code in DEPARTMENT_CODE_TO_SCOPE:
        return DEPARTMENT_CODE_TO_SCOPE[code]
    norm = _normalize_ascii_upper(department)
    if not norm:
        return None
    if norm in DEPARTMENT_CODE_TO_SCOPE:
        return DEPARTMENT_CODE_TO_SCOPE[norm]
    if "DAO TAO" in norm:
        return "PHONG_DAO_TAO"
    if "HSSV" in norm or "CONG TAC" in norm or "SINH VIEN" in norm:
        return "PHONG_CT_HSSV"
    if "KH-TC" in norm or "KH_TC" in norm or "TAI CHINH" in norm or "KE HOACH" in norm:
        return "PHONG_KH_TC"
    if "KHOA" in norm or "VIEN" in norm:
        return "KHOA_VIEN"
    return None


def compute_allowed_scopes(user: AuthUser) -> list[str]:
    role = (user.role or "").upper()
    if role == "ADMIN":
        return list(ALL_ADMIN_SCOPES)
    if role == "KNOWLEDGE_MANAGER":
        return list(MANAGER_SCOPES)
    scopes = ["ALL"]
    dept_scope = department_to_scope(user.department, user.department_code)
    if dept_scope and dept_scope not in scopes:
        scopes.append(dept_scope)
    return scopes


def can_manage_document(user: AuthUser, access_scope: str) -> bool:
    if user.role == "ADMIN":
        return True
    if user.role == "KNOWLEDGE_MANAGER":
        return access_scope != "ADMIN_ONLY"
    return False


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_optional_date(value: Any, *, field_label: str, strict: bool = True):
    try:
        return parse_iso_date(value)
    except ValueError:
        if strict:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Định dạng ngày không hợp lệ cho “{field_label}”. Vui lòng dùng YYYY-MM-DD.",
            )
        return None


def _section_to_dto(s: dict[str, Any]) -> DocumentSectionDTO:
    return DocumentSectionDTO(
        id=s.get("id"),
        stableSectionId=s.get("stable_section_id") or s.get("id"),
        location=s["location"],
        heading=s["heading"],
        displayHeading=s.get("display_heading"),
        content=s["content"],
        sourceKind=s.get("source_kind") or "EXTRACTED_TEXT",
        versionNumber=int(s.get("version_number") or 1),
        pageNumber=s.get("page_number"),
        pageEnd=s.get("page_end"),
        charStart=s.get("char_start"),
        charEnd=s.get("char_end"),
        sheetName=s.get("sheet_name"),
        rowStart=s.get("row_start"),
        rowEnd=s.get("row_end"),
        contentHash=s.get("content_hash"),
        manuallyEdited=bool(s.get("manually_edited", False)),
    )


def _relation_to_dto(r: dict[str, Any], docs_by_id: dict[str, dict[str, Any]] | None = None) -> DocumentRelationDTO:
    cand_ids = list(r.get("candidate_target_ids") or [])
    cand_targets: list[dict[str, Any]] = []
    if docs_by_id and cand_ids:
        for cid in cand_ids:
            d = docs_by_id.get(cid)
            if d:
                cand_targets.append(
                    {
                        "id": d["id"],
                        "title": d.get("title") or "",
                        "documentCode": d.get("document_code"),
                        "issuedDate": format_iso_date(d.get("issued_date")),
                        "issuingBody": d.get("issuing_body"),
                    }
                )
    return DocumentRelationDTO(
        id=str(r["id"]),
        sourceDocumentId=str(r["source_document_id"]),
        sourceVersionNumber=int(r.get("source_version_number") or 1),
        sourceTitle=r.get("source_title"),
        sourceDocumentCode=r.get("source_document_code"),
        sourceStableSectionId=r.get("source_stable_section_id"),
        sourcePage=r.get("source_page"),
        sourceCharStart=r.get("source_char_start"),
        sourceCharEnd=r.get("source_char_end"),
        evidenceExcerpt=r.get("evidence_excerpt") or "",
        evidenceHash=r.get("evidence_hash") or "",
        targetDocumentId=r.get("target_document_id"),
        targetTitle=r.get("target_title"),
        targetDocumentCode=r.get("target_document_code"),
        targetStableNodeId=r.get("target_stable_node_id"),
        targetRawCode=r.get("target_raw_code"),
        targetNormCode=r.get("target_norm_code"),
        targetIssuedDate=format_iso_date(r.get("target_issued_date")),
        targetIssuingBody=r.get("target_issuing_body"),
        targetClausePath=r.get("target_clause_path"),
        targetNormClauseKey=r.get("target_norm_clause_key"),
        targetScope=r.get("target_scope") or "DOCUMENT",
        candidateTargetIds=cand_ids,
        candidateTargets=cand_targets,
        relationType=r["relation_type"],
        replacementText=r.get("replacement_text"),
        replacedPhrase=r.get("replaced_phrase"),
        conditionNote=r.get("condition_note"),
        audienceScope=r.get("audience_scope"),
        effectiveFrom=format_iso_date(r.get("effective_from")),
        effectiveTo=format_iso_date(r.get("effective_to")),
        resolutionStatus=r.get("resolution_status") or "UNRESOLVED",
        approvalStatus=r.get("approval_status") or "PROPOSED",
        confidence=float(r.get("confidence") or 0.8),
        extractionMethod=r.get("extraction_method") or "rule",
        ruleVersion=r.get("rule_version") or "v1",
        approvedBy=r.get("approved_by"),
        approvedAt=r["approved_at"].isoformat() if hasattr(r.get("approved_at"), "isoformat") else r.get("approved_at"),
        changeReason=r.get("change_reason"),
        createdAt=r["created_at"].isoformat() if hasattr(r.get("created_at"), "isoformat") else str(r.get("created_at") or ""),
        updatedAt=r["updated_at"].isoformat() if hasattr(r.get("updated_at"), "isoformat") else str(r.get("updated_at") or ""),
    )


def to_document_response(
    row: dict[str, Any],
    sections: list[dict[str, Any]] | None = None,
    logs: list[dict[str, Any]] | None = None,
    *,
    today: date | None = None,
) -> DocumentResponse:
    doc_type = row.get("document_type") or row.get("category") or "Chưa phân loại"
    v_mode = row.get("validity_mode") or "UNKNOWN"
    v_status, v_label = compute_validity(
        row.get("effective_from"),
        row.get("effective_to"),
        row.get("validity_note"),
        validity_mode=v_mode,
        today=today,
    )
    resolved_sections = sections or []
    section_count = (
        int(row["section_count"])
        if row.get("section_count") is not None
        else len(resolved_sections)
    )
    content_preview = row.get("content_preview")
    if content_preview is None and resolved_sections:
        first_text = str(resolved_sections[0].get("content") or "").strip()
        content_preview = first_text[:200] if first_text else None

    return DocumentResponse(
        id=row["id"],
        title=row["title"],
        originalFilename=row["original_filename"],
        category=row.get("category") or doc_type,
        documentCode=row.get("document_code"),
        documentType=doc_type,
        summary=row.get("summary"),
        issuingBody=row.get("issuing_body"),
        issuedDate=format_iso_date(row.get("issued_date")),
        effectiveFrom=format_iso_date(row.get("effective_from")),
        effectiveTo=format_iso_date(row.get("effective_to")),
        validityNote=row.get("validity_note"),
        validityMode=v_mode,
        validityStatus=v_status,
        validityLabel=v_label,
        signer=row.get("signer"),
        recipients=row.get("recipients"),
        accessScope=row["access_scope"],
        status=row["status"],
        workflowStatus=row.get("workflow_status") or "PUBLISHED",
        reviewStatus=row.get("review_status") or "LEGACY_UNVERIFIED",
        versionNumber=int(row.get("version_number") or 1),
        activeIndexVersion=int(row.get("active_index_version") or 1),
        supersedesDocumentId=row.get("supersedes_document_id"),
        supersededByDocumentId=row.get("superseded_by_document_id"),
        approvedBy=row.get("approved_by"),
        approvedAt=row["approved_at"].isoformat() if row.get("approved_at") else None,
        revokedBy=row.get("revoked_by"),
        revokedAt=row["revoked_at"].isoformat() if row.get("revoked_at") else None,
        revocationReason=row.get("revocation_reason"),
        fieldProvenance=dict(row.get("field_provenance") or {}),
        manualLockedFields=list(row.get("manual_locked_fields") or []),
        sectionsManuallyEdited=bool(row.get("sections_manually_edited", False)),
        extractedMilestones=list(row.get("extracted_milestones") or []),
        referencedDocuments=list(row.get("referenced_documents") or []),
        contentHash=row.get("content_hash"),
        embeddingProvider=row.get("embedding_provider"),
        embeddingModel=row.get("embedding_model"),
        embeddingDim=row.get("embedding_dim"),
        pendingIndexVersion=row.get("pending_index_version"),
        scopeReviewRequired=bool(row.get("scope_review_required", False)),
        source=row["source"],
        sourceUrl=row.get("source_url"),
        fileSize=format_file_size(int(row["file_size_bytes"])),
        fileSizeBytes=int(row["file_size_bytes"]),
        needsOcr=bool(row["needs_ocr"]),
        ocrUsed=bool(row["ocr_used"]),
        citationCount=int(row["citation_count"]),
        errorMessage=row.get("error_message"),
        updatedAt=format_vn_date(row.get("updated_at")),
        createdAt=row["created_at"].isoformat() if row.get("created_at") else "",
        sectionCount=section_count,
        contentPreview=content_preview,
        sections=[_section_to_dto(s) for s in resolved_sections],
        processingLogs=[
            ProcessingLogDTO(
                id=lg["id"],
                stage=lg["stage"],
                status=lg["status"],
                message=lg["message"],
                createdAt=lg["created_at"].strftime("%d/%m/%Y %H:%M:%S")
                if lg.get("created_at")
                else "",
            )
            for lg in (logs or [])
        ],
    )


def _snapshot_doc(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": row.get("title"),
        "document_code": row.get("document_code"),
        "document_type": row.get("document_type"),
        "summary": row.get("summary"),
        "issuing_body": row.get("issuing_body"),
        "issued_date": format_iso_date(row.get("issued_date")),
        "effective_from": format_iso_date(row.get("effective_from")),
        "effective_to": format_iso_date(row.get("effective_to")),
        "validity_note": row.get("validity_note"),
        "validity_mode": row.get("validity_mode"),
        "signer": row.get("signer"),
        "recipients": row.get("recipients"),
        "access_scope": row.get("access_scope"),
        "workflow_status": row.get("workflow_status"),
        "review_status": row.get("review_status"),
        "version_number": int(row.get("version_number") or 1),
        "active_index_version": int(row.get("active_index_version") or 1),
    }


def _topic_key(row: dict[str, Any]) -> str | None:
    return topic_conflict_key(row)


def _validate_relation_approval(rel: dict[str, Any]) -> None:
    """Enforce strict completeness before approving any relation (especially effective-impact edges)."""
    if not str(rel.get("evidence_excerpt") or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể duyệt quan hệ khi thiếu đoạn trích bằng chứng.",
        )
    rel_type = rel.get("relation_type")
    if rel_type in EFFECTIVE_IMPACT_TYPES:
        if not rel.get("target_document_id") or rel.get("resolution_status") != "RESOLVED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quan hệ tác động hiệu lực phải được ghép đúng một văn bản đích (RESOLVED) trước khi duyệt.",
            )
        if (rel.get("target_scope") or "DOCUMENT") == "CLAUSE" and not str(rel.get("target_clause_path") or "").strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quan hệ phạm vi Điều/Khoản bắt buộc phải ghi rõ Điều/Khoản đích trước khi duyệt.",
            )
        if rel_type == "REPLACES_PHRASE" and not str(rel.get("replaced_phrase") or "").strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quan hệ thay thế cụm từ bắt buộc phải ghi rõ cụm từ bị thay thế trước khi duyệt.",
            )


def _compute_section_hash(heading: str, content: str) -> str:
    import hashlib
    norm = re.sub(r"\s+", " ", f"{heading}\n{content}".strip())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _diff_and_merge_sections(
    existing_sections: list[dict[str, Any]],
    *,
    full_sections: list[DocumentSectionDTO] | None,
    section_ops: Any | None,
    doc_version: int,
) -> tuple[list[dict[str, Any]] | None, list[str], bool]:
    """Compare incoming sections/sectionOps against saved sections.

    Guarantees:
    - Unchanged sections KEEP exact id, stable_section_id, source_kind (TABLE_ROW/OCR_TEXT/EXTRACTED_TEXT),
      page/sheet/row metadata, content_hash, and manually_edited flag!
    - Only genuinely added/modified sections become HUMAN_APPROVED + manually_edited=True.
    - Returns (merged_sections_or_None_if_no_change, modified_stable_section_ids, text_changed).
    """
    existing_by_key: dict[str, dict[str, Any]] = {}
    for s in existing_sections:
        if s.get("id"):
            existing_by_key[str(s["id"])] = s
        if s.get("stable_section_id"):
            existing_by_key[str(s["stable_section_id"])] = s

    modified_ids: list[str] = []
    if section_ops is not None:
        merged_list = [dict(s) for s in existing_sections]
        delete_set = {str(d) for d in (section_ops.deleteIds or [])}
        text_changed = False

        if delete_set:
            before_len = len(merged_list)
            for s in merged_list:
                if str(s.get("id")) in delete_set or str(s.get("stable_section_id")) in delete_set:
                    modified_ids.append(str(s.get("stable_section_id") or s.get("id")))
            merged_list = [
                s for s in merged_list
                if str(s.get("id")) not in delete_set and str(s.get("stable_section_id")) not in delete_set
            ]
            if len(merged_list) != before_len:
                text_changed = True

        for inc in (section_ops.upsert or []):
            inc_dict = inc.model_dump()
            lookup_key = str(inc_dict.get("stableSectionId") or inc_dict.get("id") or "")
            old = existing_by_key.get(lookup_key) if lookup_key else None
            if old is None:
                # New section addition
                new_id = lookup_key or str(uuid.uuid4())
                ch = _compute_section_hash(inc_dict["heading"], inc_dict["content"])
                merged_list.append(
                    {
                        "id": new_id,
                        "stable_section_id": new_id,
                        "location": inc_dict["location"],
                        "heading": inc_dict["heading"],
                        "display_heading": inc_dict.get("displayHeading"),
                        "content": inc_dict["content"],
                        "source_kind": "HUMAN_APPROVED",
                        "version_number": doc_version + 1,
                        "page_number": inc_dict.get("pageNumber"),
                        "page_end": inc_dict.get("pageEnd"),
                        "char_start": inc_dict.get("charStart"),
                        "char_end": inc_dict.get("charEnd"),
                        "sheet_name": inc_dict.get("sheetName"),
                        "row_start": inc_dict.get("rowStart"),
                        "row_end": inc_dict.get("rowEnd"),
                        "content_hash": ch,
                        "manually_edited": True,
                    }
                )
                text_changed = True
                continue

            heading_changed = (inc_dict["heading"] or "").strip() != (old.get("heading") or "").strip()
            content_changed = (inc_dict["content"] or "").strip() != (old.get("content") or "").strip()
            disp_changed = (
                "displayHeading" in inc.model_fields_set
                and inc_dict.get("displayHeading") != old.get("display_heading")
            )
            if not heading_changed and not content_changed and not disp_changed:
                continue

            target_sid = str(old.get("stable_section_id") or old.get("id"))
            for i, cur_s in enumerate(merged_list):
                if str(cur_s.get("stable_section_id") or cur_s.get("id")) == target_sid:
                    if heading_changed or content_changed:
                        merged_list[i] = {
                            **cur_s,
                            "heading": inc_dict["heading"],
                            "display_heading": inc_dict.get("displayHeading") if "displayHeading" in inc.model_fields_set else cur_s.get("display_heading"),
                            "content": inc_dict["content"],
                            "source_kind": "HUMAN_APPROVED",
                            "manually_edited": True,
                            "content_hash": _compute_section_hash(inc_dict["heading"], inc_dict["content"]),
                        }
                        modified_ids.append(target_sid)
                        text_changed = True
                    else:
                        merged_list[i] = {**cur_s, "display_heading": inc_dict.get("displayHeading")}
                    break

        if not text_changed:
            return None, [], False
        return merged_list, modified_ids, True

    if full_sections is None:
        return None, [], False

    # Legacy full-array PUT: preserve untouched sections byte-for-byte (including TABLE_ROW/OCR_TEXT)!
    merged_legacy: list[dict[str, Any]] = []
    any_change = len(full_sections) != len(existing_sections)
    seen_old_keys: set[str] = set()

    for idx, inc in enumerate(full_sections):
        inc_dict = inc.model_dump()
        lookup_key = str(inc_dict.get("stableSectionId") or inc_dict.get("id") or "")
        old = existing_by_key.get(lookup_key) if lookup_key else None
        if old is not None:
            sid = str(old.get("stable_section_id") or old.get("id"))
            seen_old_keys.add(sid)
            heading_changed = (inc_dict["heading"] or "").strip() != (old.get("heading") or "").strip()
            content_changed = (inc_dict["content"] or "").strip() != (old.get("content") or "").strip()
            location_changed = (inc_dict["location"] or "").strip() != (old.get("location") or "").strip()
            if not heading_changed and not content_changed and not location_changed:
                merged_legacy.append(dict(old))
                if idx >= len(existing_sections) or str(existing_sections[idx].get("stable_section_id") or existing_sections[idx].get("id")) != sid:
                    any_change = True
                continue
            merged_legacy.append(
                {
                    **old,
                    "location": inc_dict["location"],
                    "heading": inc_dict["heading"],
                    "display_heading": inc_dict.get("displayHeading") if "displayHeading" in inc.model_fields_set else old.get("display_heading"),
                    "content": inc_dict["content"],
                    "source_kind": "HUMAN_APPROVED",
                    "manually_edited": True,
                    "content_hash": _compute_section_hash(inc_dict["heading"], inc_dict["content"]),
                }
            )
            modified_ids.append(sid)
            any_change = True
        else:
            new_id = lookup_key or str(uuid.uuid4())
            merged_legacy.append(
                {
                    "id": new_id,
                    "stable_section_id": new_id,
                    "location": inc_dict["location"],
                    "heading": inc_dict["heading"],
                    "display_heading": inc_dict.get("displayHeading"),
                    "content": inc_dict["content"],
                    "source_kind": "HUMAN_APPROVED",
                    "version_number": doc_version + 1,
                    "page_number": inc_dict.get("pageNumber"),
                    "sheet_name": inc_dict.get("sheetName"),
                    "row_start": inc_dict.get("rowStart"),
                    "row_end": inc_dict.get("rowEnd"),
                    "content_hash": _compute_section_hash(inc_dict["heading"], inc_dict["content"]),
                    "manually_edited": True,
                }
            )
            any_change = True

    for old in existing_sections:
        sid = str(old.get("stable_section_id") or old.get("id"))
        if sid not in seen_old_keys:
            modified_ids.append(sid)
            any_change = True

    if not any_change:
        return None, [], False
    return merged_legacy, modified_ids, True


class DocumentService:
    def __init__(self, repo: DocumentRepository):
        self.repo = repo

    def list_documents(
        self,
        user: AuthUser,
        *,
        search: str | None = None,
        category: str | None = None,
        document_type: str | None = None,
        validity_status: str | None = None,
        doc_status: str | None = None,
        review_status: str | None = None,
        workflow_status: str | None = None,
    ) -> list[DocumentResponse]:
        allowed = compute_allowed_scopes(user)
        rows = self.repo.list_documents(
            allowed_scopes=allowed,
            search=search,
            category=category,
            document_type=document_type,
            status=doc_status,
            review_status=review_status,
            workflow_status=workflow_status,
        )
        items = [to_document_response(r) for r in rows]
        if validity_status and validity_status != "ALL":
            items = [item for item in items if item.validityStatus == validity_status]
        return items

    def get_document_detail(self, doc_id: str, user: AuthUser) -> DocumentResponse:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy tài liệu.",
            )
        allowed = compute_allowed_scopes(user)
        if row["access_scope"] not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập tài liệu này.",
            )
        sections = self.repo.get_sections(doc_id)
        logs = self.repo.get_logs(doc_id) if can_manage_document(user, row["access_scope"]) else []
        return to_document_response(row, sections=sections, logs=logs)

    def get_document_excerpt(
        self,
        doc_id: str,
        user: AuthUser,
        *,
        section_id: str | None = None,
        location: str | None = None,
        content_hash: str | None = None,
        expected_version: int | None = None,
    ) -> DocumentExcerptResponse:
        """Authenticated read-only single-excerpt view anchored by stable ID/hash (never jumps to wrong clause!)."""
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        allowed = compute_allowed_scopes(user)
        if row["access_scope"] not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền xem đoạn trích từ tài liệu này.",
            )
        if (row.get("workflow_status") or "PUBLISHED") == "REVOKED" and user.role == "EMPLOYEE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài liệu này đã bị thu hồi.",
            )

        sections = self.repo.get_sections(doc_id)
        matched = None
        if section_id:
            matched = next(
                (s for s in sections if s.get("id") == section_id or s.get("stable_section_id") == section_id),
                None,
            )
        if matched is None and content_hash:
            matched = next((s for s in sections if s.get("content_hash") == content_hash), None)
        cur_ver = int(row.get("version_number") or 1)
        if matched is None and location and not section_id and (expected_version is None or int(expected_version) == cur_ver):
            matched = next((s for s in sections if s.get("location") == location), None)
        if matched is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy đoạn trích gốc khớp định danh (tài liệu có thể đã được chia lại mục hoặc đổi phiên bản).",
            )
        v_mismatch = bool(expected_version is not None and int(expected_version) != cur_ver)
        v_status, v_label = compute_validity(
            row.get("effective_from"),
            row.get("effective_to"),
            row.get("validity_note"),
            validity_mode=row.get("validity_mode"),
        )
        return DocumentExcerptResponse(
            docId=row["id"],
            docTitle=row["title"],
            documentCode=row.get("document_code"),
            documentVersion=int(expected_version) if expected_version is not None else cur_ver,
            activeDocumentVersion=cur_ver,
            versionMismatch=v_mismatch,
            workflowStatus=row.get("workflow_status") or "PUBLISHED",
            reviewStatus=row.get("review_status") or "LEGACY_UNVERIFIED",
            validityStatus=v_status,
            validityLabel=v_label,
            effectiveFrom=format_iso_date(row.get("effective_from")),
            effectiveTo=format_iso_date(row.get("effective_to")),
            sectionId=matched.get("stable_section_id") or matched.get("id"),
            location=matched["location"],
            heading=matched["heading"],
            displayHeading=matched.get("display_heading"),
            content=matched["content"],
            contentHash=matched.get("content_hash"),
            sourceKind=matched.get("source_kind") or "EXTRACTED_TEXT",
            sheetName=matched.get("sheet_name"),
            rowStart=matched.get("row_start"),
            rowEnd=matched.get("row_end"),
            pageNumber=matched.get("page_number"),
        )

    def get_revisions(self, doc_id: str, user: AuthUser) -> list[DocumentRevisionDTO]:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, row["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xem lịch sử phiên bản.")
        revs = self.repo.get_revisions(doc_id)
        return [
            DocumentRevisionDTO(
                id=r["id"],
                documentId=r["document_id"],
                versionNumber=int(r["version_number"]),
                action=r["action"],
                actorId=r.get("actor_id"),
                actorName=r.get("actor_name"),
                snapshot=dict(r.get("snapshot") or {}),
                note=r.get("note"),
                createdAt=r["created_at"].isoformat() if r.get("created_at") else "",
            )
            for r in revs
        ]

    async def upload_document(
        self,
        user: AuthUser,
        *,
        file: UploadFile,
        title: str,
        category: str = "",
        document_type: str = "",
        document_code: str = "",
        summary: str = "",
        issuing_body: str = "",
        issued_date: str = "",
        effective_from: str = "",
        effective_to: str = "",
        validity_note: str = "",
        signer: str = "",
        recipients: str = "",
        access_scope: str,
        needs_ocr: bool,
        workflow_status: str = "PUBLISHED",
    ) -> DocumentResponse:
        upload_perm = await fetch_upload_permission_setting()
        if upload_perm == "leaders" and user.role not in {"ADMIN", "KNOWLEDGE_MANAGER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Quản trị viên hoặc Quản lý tri thức mới được phép tải tài liệu lên.",
            )
        if access_scope not in set(VALID_ACCESS_SCOPES):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phạm vi truy cập không hợp lệ.",
            )
        if access_scope == "ADMIN_ONLY" and user.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Ban Giám hiệu / Quản trị viên mới được phép tạo tài liệu phạm vi ADMIN_ONLY.",
            )
        if workflow_status not in {"DRAFT", "PENDING_REVIEW", "PUBLISHED"}:
            workflow_status = "PENDING_REVIEW"

        original_filename = Path(file.filename or "document.txt").name
        ext = Path(original_filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Định dạng tệp không hỗ trợ. Chỉ chấp nhận PDF, DOCX, TXT, XLSX, PNG, JPG.",
            )

        content = await file.read()
        if not content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tệp tải lên đang trống.",
            )

        settings = get_settings()
        if len(content) > settings.max_file_size_bytes:
            max_mb = max(1, settings.max_file_size_bytes // (1024 * 1024))
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Dung lượng tệp vượt quá giới hạn tối đa {max_mb}MB.",
            )

        doc_id = str(uuid.uuid4())
        object_key = f"{doc_id}/source{ext}"
        clean_title = (title or "").strip() or original_filename
        resolved_type = (document_type or "").strip() or (category or "").strip() or "Chưa phân loại"
        parsed_issued = _parse_optional_date(issued_date, field_label="Ngày ban hành", strict=True)
        parsed_eff_from = _parse_optional_date(effective_from, field_label="Hiệu lực từ ngày", strict=True)
        parsed_eff_to = _parse_optional_date(effective_to, field_label="Hiệu lực đến ngày", strict=True)
        if parsed_eff_from and parsed_eff_to and parsed_eff_from > parsed_eff_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ngày bắt đầu hiệu lực phải nhỏ hơn hoặc bằng ngày hết hạn.",
            )
        if parsed_eff_from and parsed_eff_to:
            v_mode = "BOUNDED"
        elif parsed_eff_to:
            v_mode = "BOUNDED"
        elif parsed_eff_from:
            v_mode = "START_ONLY"
        else:
            v_mode = "UNKNOWN"

        source_label = "Tải lên trực tiếp (OCR)" if (needs_ocr or ext in {".png", ".jpg", ".jpeg"}) else "Tải lên trực tiếp"

        minio_client.upload_bytes(
            object_key=object_key,
            data=content,
            content_type=file.content_type or "application/octet-stream",
        )

        row = self.repo.create_document(
            doc_id=doc_id,
            title=clean_title,
            original_filename=original_filename,
            category=resolved_type,
            document_type=resolved_type,
            document_code=_clean_optional_text(document_code),
            summary=_clean_optional_text(summary),
            issuing_body=_clean_optional_text(issuing_body),
            issued_date=parsed_issued,
            effective_from=parsed_eff_from,
            effective_to=parsed_eff_to,
            validity_note=_clean_optional_text(validity_note),
            validity_mode=v_mode,
            signer=_clean_optional_text(signer),
            recipients=_clean_optional_text(recipients),
            access_scope=access_scope,
            workflow_status=workflow_status,
            review_status="NEEDS_REVIEW",
            source=source_label,
            mime_type=file.content_type or "application/octet-stream",
            file_size_bytes=len(content),
            minio_bucket=settings.minio_bucket,
            minio_object_key=object_key,
            needs_ocr=needs_ocr,
            uploaded_by=user.id,
        )

        try:
            await rabbitmq_client.publish_processing_event(
                doc_id,
                mode="full",
                expected_version=int(row.get("version_number") or 1),
            )
        except Exception as exc:
            self.repo.apply_processing_result(
                doc_id,
                status="FAILED",
                error_message=f"Không thể đưa tài liệu vào hàng đợi xử lý: {exc}",
                logs=[
                    {
                        "stage": "QUEUE",
                        "status": "FAILED",
                        "message": f"Lỗi gửi hàng đợi RabbitMQ: {exc}",
                    }
                ],
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Không thể gửi tác vụ xử lý tài liệu tới RabbitMQ: {exc}",
            )

        return to_document_response(row, logs=self.repo.get_logs(doc_id))

    async def update_document(
        self,
        doc_id: str,
        user: AuthUser,
        payload: UpdateDocumentRequest,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền sửa tài liệu này.")
        if payload.accessScope == "ADMIN_ONLY" and user.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Ban Giám hiệu / Quản trị viên mới được đặt phạm vi ADMIN_ONLY.",
            )

        cur_version = int(existing.get("version_number") or 1)
        if payload.expectedVersion is not None and int(payload.expectedVersion) != cur_version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Tài liệu đã được cập nhật lên phiên bản v{cur_version} ở tab hoặc phiên khác. "
                    "Vui lòng tải lại trước khi lưu để tránh ghi đè."
                ),
            )

        existing_sections = self.repo.get_sections(doc_id)
        existing_logs = self.repo.get_logs(doc_id)

        # UI-only displayHeading updates: NEVER bump version, lock text, or trigger embedding!
        display_headings_updated = False
        if payload.sectionOps is not None and payload.sectionOps.displayHeadings:
            clean_map = {
                str(k): (_clean_optional_text(v) if v is not None else None)
                for k, v in payload.sectionOps.displayHeadings.items()
            }
            if hasattr(self.repo, "update_display_headings"):
                self.repo.update_display_headings(doc_id, clean_map)
                display_headings_updated = True

        fields_set = payload.model_fields_set
        meta_kwargs: dict[str, Any] = {}
        locked = set(existing.get("manual_locked_fields") or [])
        provenance = dict(existing.get("field_provenance") or {})
        changed_meta_keys: list[str] = []

        if payload.title is not None:
            new_title = payload.title.strip()
            if new_title != (existing.get("title") or "").strip():
                meta_kwargs["title"] = new_title
                locked.add("title")
                changed_meta_keys.append("title")
                provenance["title"] = {"value": new_title, "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        resolved_type = _clean_optional_text(payload.documentType) or _clean_optional_text(payload.category)
        if resolved_type is not None:
            old_type = _clean_optional_text(existing.get("document_type")) or _clean_optional_text(existing.get("category"))
            if resolved_type != old_type:
                meta_kwargs["document_type"] = resolved_type
                meta_kwargs["category"] = resolved_type
                locked.add("document_type")
                changed_meta_keys.append("document_type")
                provenance["document_type"] = {"value": resolved_type, "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        text_field_map = (
            ("documentCode", "document_code"),
            ("summary", "summary"),
            ("issuingBody", "issuing_body"),
            ("validityNote", "validity_note"),
            ("signer", "signer"),
            ("recipients", "recipients"),
        )
        for dto_key, db_col in text_field_map:
            if dto_key in fields_set:
                val = _clean_optional_text(getattr(payload, dto_key))
                old_val = _clean_optional_text(existing.get(db_col))
                if val != old_val:
                    meta_kwargs[db_col] = val
                    locked.add(db_col)
                    changed_meta_keys.append(db_col)
                    provenance[db_col] = {"value": val, "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        if "issuedDate" in fields_set:
            new_issued = _parse_optional_date(
                payload.issuedDate, field_label="Ngày ban hành", strict=True
            )
            old_issued = parse_iso_date(existing.get("issued_date"))
            if new_issued != old_issued:
                meta_kwargs["issued_date"] = new_issued
                locked.add("issued_date")
                changed_meta_keys.append("issued_date")
                provenance["issued_date"] = {
                    "value": format_iso_date(new_issued),
                    "source": "human_approved",
                    "method": "manual",
                    "updated_by": user.email,
                    "status": "APPROVED",
                }

        old_eff_from = parse_iso_date(existing.get("effective_from"))
        old_eff_to = parse_iso_date(existing.get("effective_to"))
        final_eff_from = (
            _parse_optional_date(payload.effectiveFrom, field_label="Hiệu lực từ ngày", strict=True)
            if "effectiveFrom" in fields_set
            else old_eff_from
        )
        final_eff_to = (
            _parse_optional_date(payload.effectiveTo, field_label="Hiệu lực đến ngày", strict=True)
            if "effectiveTo" in fields_set
            else old_eff_to
        )
        if final_eff_from and final_eff_to and final_eff_from > final_eff_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ngày bắt đầu hiệu lực phải nhỏ hơn hoặc bằng ngày hết hạn.",
            )
        if "effectiveFrom" in fields_set and final_eff_from != old_eff_from:
            meta_kwargs["effective_from"] = final_eff_from
            locked.add("effective_from")
            changed_meta_keys.append("effective_from")
            provenance["effective_from"] = {"value": format_iso_date(final_eff_from), "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}
        if "effectiveTo" in fields_set and final_eff_to != old_eff_to:
            meta_kwargs["effective_to"] = final_eff_to
            locked.add("effective_to")
            changed_meta_keys.append("effective_to")
            provenance["effective_to"] = {"value": format_iso_date(final_eff_to), "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        old_vmode = existing.get("validity_mode") or "UNKNOWN"
        if "validityMode" in fields_set and payload.validityMode is not None:
            if payload.validityMode != old_vmode:
                meta_kwargs["validity_mode"] = payload.validityMode
                locked.add("validity_mode")
                changed_meta_keys.append("validity_mode")
        elif "effective_from" in changed_meta_keys or "effective_to" in changed_meta_keys:
            if final_eff_from and final_eff_to:
                derived_mode = "BOUNDED"
            elif final_eff_to:
                derived_mode = "BOUNDED"
            elif final_eff_from:
                derived_mode = "START_ONLY"
            else:
                derived_mode = "UNKNOWN"
            if derived_mode != old_vmode:
                meta_kwargs["validity_mode"] = derived_mode

        scope_changed = payload.accessScope is not None and payload.accessScope != existing.get("access_scope")

        # Diff sections accurately so untouched TABLE_ROW/OCR_TEXT sections stay intact!
        sections_data, modified_section_ids, sections_changed = _diff_and_merge_sections(
            existing_sections,
            full_sections=payload.sections,
            section_ops=payload.sectionOps,
            doc_version=cur_version,
        )

        # TRUE NO-OP: no metadata, no scope, no section text changes -> 0 version bump, 0 job, 0 embedding!
        if not changed_meta_keys and not scope_changed and not sections_changed:
            refreshed_secs = self.repo.get_sections(doc_id) if display_headings_updated else existing_sections
            return to_document_response(existing, sections=refreshed_secs, logs=existing_logs)

        # Save revision snapshot of previous version before updating
        self.repo.record_revision(
            doc_id,
            version_number=cur_version,
            action="BEFORE_UPDATE",
            actor_id=user.id,
            actor_name=user.full_name,
            snapshot={**_snapshot_doc(existing), "changed_fields": changed_meta_keys + (["access_scope"] if scope_changed else []) + (["sections"] if sections_changed else [])},
            note="Bản chụp trước khi chỉnh sửa thủ công.",
        )

        # Pick minimal vector sync mode!
        if payload.syncVectorMode == "auto":
            dispatch_mode = "reindex_sections" if sections_changed else "update_payload"
        else:
            dispatch_mode = payload.syncVectorMode

        target_status = existing["status"] if dispatch_mode in {"update_payload", "none"} else "PROCESSING"
        # NEVER auto-promote entire document review_status to APPROVED just because a user edited a date/scope!
        updated = self.repo.update_document_and_sections(
            doc_id,
            sections=sections_data,
            new_status=target_status,
            bump_version=True,
            manual_locked_fields=sorted(locked),
            sections_manually_edited=True if sections_changed else None,
            field_provenance=provenance,
            review_status=existing.get("review_status"),
            log_message=(
                f"Đã lưu chỉnh sửa thủ công ({', '.join(changed_meta_keys + (['access_scope'] if scope_changed else []) + (['sections'] if sections_changed else []))}; đồng bộ: {dispatch_mode})."
            ),
            **({"access_scope": payload.accessScope} if scope_changed else {}),
            **meta_kwargs,
        )
        assert updated is not None

        # Mark relations referencing edited evidence sections as NEEDS_RECHECK
        if modified_section_ids and hasattr(self.repo, "mark_relations_recheck_for_sections"):
            self.repo.mark_relations_recheck_for_sections(doc_id, modified_section_ids)

        # If document_code changed, try targeted resolution of waiting UNRESOLVED relations
        if "document_code" in changed_meta_keys and updated.get("document_code") and hasattr(self.repo, "resolve_pending_relations_for_code"):
            self.repo.resolve_pending_relations_for_code(
                normalize_doc_code_key(updated["document_code"]),
                doc_id,
            )

        if dispatch_mode != "none":
            if dispatch_mode == "update_payload":
                # Immediate selective Qdrant payload sync (keeps vectors intact!)
                q_payload = {
                    "doc_title": updated["title"],
                    "category": updated.get("document_type") or updated.get("category"),
                    "access_scope": updated["access_scope"],
                    "workflow_status": updated.get("workflow_status") or "PUBLISHED",
                    "review_status": updated.get("review_status") or "LEGACY_UNVERIFIED",
                    "document_code": updated.get("document_code"),
                    "issued_date": format_iso_date(updated.get("issued_date")),
                    "effective_from": format_iso_date(updated.get("effective_from")),
                    "effective_to": format_iso_date(updated.get("effective_to")),
                    "validity_mode": updated.get("validity_mode") or "UNKNOWN",
                    "document_version": int(updated.get("version_number") or 1),
                }
                try:
                    await update_document_payload_in_qdrant(doc_id, q_payload)
                except Exception as exc:
                    # Fallback to queueing selective payload event (never re-embed!)
                    await rabbitmq_client.publish_processing_event(
                        doc_id,
                        mode="update_payload",
                        expected_version=int(updated.get("version_number") or 1),
                    )
                    self.repo.apply_processing_result(
                        doc_id,
                        status=updated["status"],
                        logs=[{"stage": "PAYLOAD_SYNC", "status": "QUEUED", "message": f"Đang thử lại đồng bộ payload: {exc}"}],
                    )
            else:
                try:
                    await rabbitmq_client.publish_processing_event(
                        doc_id,
                        mode=dispatch_mode,
                        expected_version=int(updated.get("version_number") or 1),
                    )
                except Exception as exc:
                    self.repo.apply_processing_result(
                        doc_id,
                        status="FAILED",
                        error_message=f"Lỗi xếp hàng tái lập chỉ mục: {exc}",
                        logs=[{"stage": "QUEUE", "status": "FAILED", "message": str(exc)}],
                    )
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=f"Không thể xếp hàng cập nhật vector: {exc}",
                    )

        return to_document_response(
            updated,
            sections=self.repo.get_sections(doc_id),
            logs=self.repo.get_logs(doc_id),
        )

    async def apply_workflow_action(
        self,
        doc_id: str,
        user: AuthUser,
        payload: WorkflowActionRequest,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền đổi trạng thái văn bản.")
        if payload.action in {"approve_publish", "revoke", "supersede"} and user.role not in {"ADMIN", "KNOWLEDGE_MANAGER"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ Quản trị viên hoặc Quản lý tri thức được duyệt/thu hồi.")

        action_to_status = {
            "submit_review": ("PENDING_REVIEW", "NEEDS_REVIEW", "Đã gửi văn bản chờ duyệt."),
            "approve_publish": ("PUBLISHED", "APPROVED", "Đã duyệt và phát hành văn bản."),
            "revoke": ("REVOKED", existing.get("review_status") or "APPROVED", f"Đã thu hồi văn bản: {payload.note or 'không ghi lý do'}"),
            "supersede": ("SUPERSEDED", existing.get("review_status") or "APPROVED", "Đã đánh dấu văn bản bị thay thế."),
            "restore_draft": ("DRAFT", "NEEDS_REVIEW", "Đã chuyển về bản nháp."),
        }
        new_wf, new_review, msg = action_to_status[payload.action]

        if new_wf == "PUBLISHED":
            if existing.get("status") != "INDEXED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Chỉ được phát hành văn bản đã lập chỉ mục hoàn tất (INDEXED).",
                )
            try:
                pts_count = await get_document_points_count(doc_id)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Không thể xác minh chỉ mục Qdrant trước khi phát hành: {exc}",
                )
            if pts_count <= 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Tài liệu chưa có vector hợp lệ trong Qdrant, không thể phát hành.",
                )

        self.repo.record_revision(
            doc_id,
            version_number=int(existing.get("version_number") or 1),
            action=f"WORKFLOW_{payload.action.upper()}",
            actor_id=user.id,
            actor_name=user.full_name,
            snapshot=_snapshot_doc(existing),
            note=payload.note,
        )

        updated = self.repo.update_workflow(
            doc_id,
            workflow_status=new_wf,
            review_status=new_review,
            actor_id=user.id,
            reason=payload.note if new_wf == "REVOKED" else None,
            supersedes_document_id=payload.supersedesDocumentId,
            superseded_by_document_id=payload.supersededByDocumentId,
            log_message=msg,
        )
        assert updated is not None

        # Immediately propagate workflow_status to Qdrant payload (revocation takes effect right away!)
        try:
            await update_document_payload_in_qdrant(
                doc_id,
                {"workflow_status": new_wf, "review_status": new_review},
            )
        except Exception as exc:
            # Queue selective sync so Qdrant eventually matches; document-service batch verify still enforces immediately!
            try:
                await rabbitmq_client.publish_processing_event(
                    doc_id,
                    mode="update_payload",
                    expected_version=int(updated.get("version_number") or 1),
                )
            except Exception:
                pass
            self.repo.apply_processing_result(
                doc_id,
                status=updated["status"],
                logs=[{"stage": "PAYLOAD_SYNC", "status": "WARNING", "message": f"Đã cập nhật DB ({new_wf}), chờ đồng bộ Qdrant: {exc}"}],
            )

        return to_document_response(
            updated,
            sections=self.repo.get_sections(doc_id),
            logs=self.repo.get_logs(doc_id),
        )

    async def reprocess_document(
        self,
        doc_id: str,
        user: AuthUser,
        *,
        mode: str = "full",
        force_ocr: bool = False,
        override_manual: bool = False,
        target_pages: list[int] | None = None,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xử lý lại tài liệu này.")
        if mode not in {"full", "reindex_sections", "update_payload", "reextract_metadata", "ocr_pages"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Chế độ xử lý '{mode}' không hợp lệ.")
        clean_pages: list[int] | None = None
        if mode == "ocr_pages":
            clean_pages = sorted({int(p) for p in (target_pages or []) if int(p) >= 1})
            if not clean_pages:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Chế độ ocr_pages bắt buộc phải chỉ định danh sách trang cần OCR (targetPages).",
                )
            # Never silently turn selective ocr_pages into whole-file force_ocr!
            force_ocr = False

        updated = self.repo.mark_for_reprocess(doc_id, mode=mode, force_ocr=force_ocr)
        assert updated is not None
        await rabbitmq_client.publish_processing_event(
            doc_id,
            mode=mode,
            expected_version=int(updated.get("version_number") or 1),
            override_manual=override_manual,
            target_pages=clean_pages,
        )
        return to_document_response(
            updated,
            sections=self.repo.get_sections(doc_id),
            logs=self.repo.get_logs(doc_id),
        )

    async def delete_document(self, doc_id: str, user: AuthUser) -> dict[str, Any]:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xóa tài liệu này.")

        del_state = {"qdrant": "pending", "minio": "pending", "postgres": "pending"}
        try:
            await delete_document_vectors(doc_id)
            del_state["qdrant"] = "deleted"
        except Exception as exc:
            del_state["qdrant"] = f"error:{exc}"
            self.repo.set_deletion_state(doc_id, del_state, error_message=f"Lỗi xóa vector Qdrant: {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Không thể xóa vector của tài liệu trong Qdrant: {exc}",
            )

        # NEVER swallow MinIO errors silently!
        try:
            minio_client.delete_object(existing["minio_bucket"], existing["minio_object_key"])
            del_state["minio"] = "deleted"
        except Exception as exc:
            del_state["minio"] = f"error:{exc}"
            self.repo.set_deletion_state(doc_id, del_state, error_message=f"Lỗi xóa tệp gốc MinIO: {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Đã xóa vector Qdrant nhưng không thể xóa tệp gốc trên MinIO: {exc}. Vui lòng kiểm tra và thử lại.",
            )

        self.repo.delete_document(doc_id)
        del_state["postgres"] = "deleted"
        return {"deleted": True, "id": doc_id, "deletionState": del_state}

    def _load_bounded_relation_graph(
        self,
        seed_doc_ids: list[str],
        docs_by_id: dict[str, dict[str, Any]],
        *,
        allowed_scopes: set[str],
        max_hops: int = 6,
        max_docs: int = 25,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Iteratively load multi-hop document relations (e.g., A <- B <- C) within safe bounds."""
        if not seed_doc_ids or not hasattr(self.repo, "get_relations_for_documents"):
            return [], False
        seen_docs: set[str] = set()
        frontier = sorted({did for did in seed_doc_ids if docs_by_id.get(did, {}).get("access_scope") in allowed_scopes})
        rels_by_id: dict[str, dict[str, Any]] = {}
        anon_rels: list[dict[str, Any]] = []
        truncated = False

        for _hop in range(max_hops + 1):
            if not frontier:
                break
            if len(seen_docs) + len(frontier) > max_docs:
                allowed_take = max(0, max_docs - len(seen_docs))
                if allowed_take < len(frontier):
                    truncated = True
                frontier = frontier[:allowed_take]
            if not frontier:
                break
            seen_docs.update(frontier)
            batch_rels = self.repo.get_relations_for_documents(frontier) or []
            next_ids: set[str] = set()
            for r in batch_rels:
                if not is_resolved_impact(r):
                    continue
                if r["target_document_id"] not in frontier and not amendment_key(r):
                    continue
                rid = r.get("id")
                if rid is not None:
                    if str(rid) in rels_by_id:
                        continue
                    rels_by_id[str(rid)] = r
                else:
                    anon_rels.append(r)
                for end_key in ("source_document_id", "target_document_id"):
                    eid = r.get(end_key)
                    if eid and eid not in seen_docs:
                        next_ids.add(eid)
            if next_ids:
                remaining = max_docs - len(seen_docs)
                if len(next_ids) > remaining or _hop == max_hops:
                    truncated = True
                    next_ids = set(sorted(next_ids)[:remaining]) if _hop < max_hops else set()
                missing_docs = sorted(next_ids - docs_by_id.keys())
                if missing_docs:
                    for extra_doc in self.repo.get_documents_by_ids(missing_docs):
                        docs_by_id[extra_doc["id"]] = extra_doc
                frontier = sorted(
                    did for did in next_ids
                    if docs_by_id.get(did, {}).get("access_scope") in allowed_scopes
                )
            else:
                frontier = []

        if frontier:
            truncated = True
        return [*rels_by_id.values(), *anon_rels], truncated

    def verify_evidence(self, payload: VerifyEvidenceRequest) -> VerifyEvidenceResponse:
        """Batch authoritative verification for AI/QA before LLM generation & response delivery.

        Enforces:
        1. Live RBAC access scopes (canonical policy).
        2. Workflow eligibility (DRAFT/PENDING_REVIEW/REVOKED never allowed; SUPERSEDED only for historical queries).
        3. as_of date eligibility (EXPIRED/UPCOMING relative to as_of excluded unless query intent asks about history or applicability).
        4. Provenance separation: legacy points missing source_kind/section_id MUST reconcile against
           documents.document_sections by ID/location/normalized text or be dropped!
        5. Summary candidate expansion: summary_candidate_doc_ids expand to authorized primary sections via structure tree.
        6. Multi-hop clause/whole-doc effective resolution materializing REAL primary sections from amending/superseding docs.
        7. Mid-cutover safety (pending_index_version mismatch is dropped).
        8. Conflict detection across un-superseded documents sharing the same document_code.
        """
        as_of = parse_iso_date(payload.as_of_date) if payload.as_of_date else business_today()
        query_intent = (payload.query_intent or "").strip().upper()
        is_history_mode = query_intent in {"CHANGE_HISTORY", "COMPARE_TIMELINE"}
        is_applicability_mode = query_intent == "DOC_APPLICABILITY_CHECK"
        allow_superseded_flag = bool(is_history_mode or (payload.include_superseded_for_history and query_intent in {"", "CHANGE_HISTORY", "COMPARE_TIMELINE"}))
        requested_clause_keys = [
            ck.strip().lower()
            for ck in ([payload.clause_key] if payload.clause_key else []) + list(payload.clause_keys or [])
            if ck and str(ck).strip()
        ]
        temp_user = AuthUser(
            id="verify",
            email="",
            full_name="",
            role=payload.user_role,
            department=payload.user_department,
            department_code=payload.user_department_code,
        )
        allowed_scopes = compute_allowed_scopes(temp_user)
        allowed_set = set(allowed_scopes)

        all_doc_ids = sorted(
            {
                *(c.document_id for c in payload.candidates if c.document_id),
                *(d for d in payload.summary_candidate_doc_ids if d),
            }
        )
        rows = self.repo.get_documents_by_ids(all_doc_ids)
        docs_by_id = {r["id"]: r for r in rows}
        sections_cache: dict[str, list[dict[str, Any]]] = {}
        nodes_cache: dict[str, list[dict[str, Any]]] = {}

        def _get_doc_sections(doc_id: str) -> list[dict[str, Any]]:
            if doc_id not in sections_cache:
                sections_cache[doc_id] = self.repo.get_sections(doc_id) or []
            return sections_cache[doc_id]

        def _get_doc_nodes(doc_id: str) -> list[dict[str, Any]]:
            if doc_id not in nodes_cache:
                if hasattr(self.repo, "get_structure_nodes"):
                    try:
                        nodes_cache[doc_id] = canonicalize_structure_nodes(
                            self.repo.get_structure_nodes(doc_id) or []
                        )
                    except Exception:
                        nodes_cache[doc_id] = []
                else:
                    nodes_cache[doc_id] = []
            return nodes_cache[doc_id]

        def _nodes_by_section(doc_id: str) -> dict[str, list[dict[str, Any]]]:
            out: dict[str, list[dict[str, Any]]] = {}
            for n in _get_doc_nodes(doc_id):
                sid = n.get("stable_section_id")
                if sid:
                    out.setdefault(str(sid), []).append(n)
            return out

        def _clause_path_for_section(doc_id: str, sec_id: str | None, fallback_heading: str = "") -> str | None:
            if sec_id:
                nlist = _nodes_by_section(doc_id).get(str(sec_id)) or []
                if nlist:
                    return nlist[0].get("clause_path") or nlist[0].get("display_label") or fallback_heading or None
            return fallback_heading or None

        def _section_structure_spans(doc_id: str, sec_id: str | None) -> list[dict[str, Any]]:
            if not sec_id:
                return []
            spans: list[dict[str, Any]] = []
            for n in (_nodes_by_section(doc_id).get(str(sec_id)) or []):
                item = {
                    "node_type": n.get("node_type"),
                    "norm_clause_key": n.get("norm_clause_key"),
                    "raw_heading": n.get("raw_heading"),
                    "char_start": n.get("char_start"),
                    "char_end": n.get("char_end"),
                }
                if n.get("ambiguous_point"):
                    item["ambiguous_point"] = True
                spans.append(item)
            return spans

        req_norm_codes = {
            normalize_doc_code_key(c) for c in (payload.norm_codes or []) if c and str(c).strip()
        }
        req_doc_id_dates = {
            str(d).strip()[:10] for d in (payload.doc_identifier_dates or []) if d and str(d).strip()
        }

        def _is_doc_eligible(doc: dict[str, Any]) -> tuple[bool, str, str, str]:
            if doc["access_scope"] not in allowed_set:
                return False, "ACCESS_DENIED", "UNKNOWN", ""
            wf = doc.get("workflow_status") or "PUBLISHED"
            if wf in {"DRAFT", "PENDING_REVIEW", "REVOKED"}:
                return False, f"WORKFLOW_{wf}", "UNKNOWN", ""
            v_status, v_label = compute_validity(
                doc.get("effective_from"),
                doc.get("effective_to"),
                doc.get("validity_note"),
                validity_mode=doc.get("validity_mode"),
                today=as_of,
            )
            if v_status == "CONFLICT":
                return False, "VALIDITY_CONFLICT", v_status, v_label
            if v_status in {"EXPIRED", "UPCOMING"}:
                if is_history_mode:
                    return True, "", v_status, v_label
                if is_applicability_mode:
                    matches_identifier = (
                        not (req_norm_codes or req_doc_id_dates)
                        or (req_norm_codes and normalize_doc_code_key(doc.get("document_code")) in req_norm_codes)
                        or (req_doc_id_dates and format_iso_date(doc.get("issued_date")) in req_doc_id_dates)
                    )
                    if matches_identifier:
                        return True, "", v_status, v_label
                return False, f"{v_status}_AS_OF", v_status, v_label
            if wf == "SUPERSEDED" and not allow_superseded_flag:
                return False, "SUPERSEDED", v_status, v_label
            return True, "", v_status, v_label

        def _default_role_for_validity(v_status: str, wf: str) -> str:
            if v_status == "UPCOMING":
                return "FUTURE_PENDING"
            if v_status == "EXPIRED":
                return "HISTORICAL_EXPIRED"
            if wf == "SUPERSEDED":
                return "HISTORICAL_SUPERSEDED"
            return "ACTIVE_PRIMARY"

        def _build_verified_from_section(
            doc: dict[str, Any],
            sec: dict[str, Any],
            *,
            evidence_role: str,
            is_mandatory_effect: bool,
            score: float = 0.85,
            supersedes_doc_id: str | None = None,
            condition_note: str | None = None,
            audience_scope: str | None = None,
            superseded_subclauses: list[str] | None = None,
        ) -> dict[str, Any]:
            doc_id = doc["id"]
            cur_version = int(doc.get("version_number") or 1)
            v_status, v_label = compute_validity(
                doc.get("effective_from"),
                doc.get("effective_to"),
                doc.get("validity_note"),
                validity_mode=doc.get("validity_mode"),
                today=as_of,
            )
            sec_id = sec.get("stable_section_id") or sec.get("id")
            return {
                "document_id": doc_id,
                "doc_title": doc["title"],
                "document_code": doc.get("document_code"),
                "document_version": cur_version,
                "workflow_status": doc.get("workflow_status") or "PUBLISHED",
                "review_status": doc.get("review_status") or "LEGACY_UNVERIFIED",
                "validity_status": v_status,
                "validity_label": v_label,
                "issued_date": format_iso_date(doc.get("issued_date")),
                "effective_from": format_iso_date(doc.get("effective_from")),
                "effective_to": format_iso_date(doc.get("effective_to")),
                "access_scope": doc["access_scope"],
                "chunk_id": None,
                "section_id": sec_id,
                "stable_section_id": sec_id,
                "source_kind": sec.get("source_kind") or "EXTRACTED_TEXT",
                "location": sec.get("location") or "",
                "heading": sec.get("heading") or "",
                "display_heading": sec.get("display_heading"),
                "clause_path": _clause_path_for_section(doc_id, sec_id, sec.get("display_heading") or sec.get("heading") or ""),
                "content": sec.get("content") or "",
                "content_hash": sec.get("content_hash"),
                "sheet_name": sec.get("sheet_name"),
                "row_start": sec.get("row_start"),
                "row_end": sec.get("row_end"),
                "page_number": sec.get("page_number"),
                "score": score,
                "rrf_score": None,
                "vector_score": None,
                "lexical_score": None,
                "lanes": ["relation_resolver"],
                "exact_match": False,
                "evidence_role": evidence_role,
                "is_mandatory_effect": is_mandatory_effect,
                "supersedes_doc_id": supersedes_doc_id,
                "condition_note": condition_note,
                "audience_scope": audience_scope,
                "superseded_subclauses": list(superseded_subclauses or []),
                "amends_clause_keys": [],
                "ambiguous_clause_keys": [],
                "structure_nodes": _section_structure_spans(doc_id, sec_id),
            }

        verified: list[dict[str, Any]] = []
        dropped: list[dict[str, Any]] = []
        missing_evidence_notices: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, int, str, str]] = set()

        for cand in payload.candidates:
            doc = docs_by_id.get(cand.document_id)
            if not doc:
                dropped.append({"document_id": cand.document_id, "reason": "DOCUMENT_NOT_FOUND"})
                continue
            ok, reason, v_status, v_label = _is_doc_eligible(doc)
            if not ok:
                dropped.append({"reason": reason} if reason == "ACCESS_DENIED" else {"document_id": cand.document_id, "reason": reason})
                continue

            cur_version = int(doc.get("version_number") or 1)
            cur_index_version = int(doc.get("active_index_version") or 1)
            pending_idx = doc.get("pending_index_version")
            if pending_idx is not None and int(pending_idx) != cur_index_version:
                if cand.index_version is not None and int(cand.index_version) == int(pending_idx):
                    dropped.append({"document_id": cand.document_id, "reason": "INDEX_CUTOVER_IN_PROGRESS"})
                    continue
            if cand.index_version is not None and int(cand.index_version) > 1 and int(cand.index_version) != cur_index_version:
                dropped.append({"document_id": cand.document_id, "reason": "STALE_INDEX_VERSION"})
                continue
            if cand.document_version is not None and int(cand.document_version) > cur_version:
                dropped.append({"document_id": cand.document_id, "reason": "FUTURE_VERSION"})
                continue
            if (
                cand.document_version is not None
                and int(cand.document_version) < cur_version
                and cand.index_version is not None
                and int(cand.index_version) != cur_index_version
            ):
                dropped.append({"document_id": cand.document_id, "reason": "STALE_VERSION"})
                continue

            if cand.source_kind in {"AI_SUMMARY", "METADATA"}:
                dropped.append({"document_id": cand.document_id, "reason": "AUXILIARY_SUMMARY_NOT_PROOF"})
                continue

            # Reconcile legacy points lacking source_kind or section_id against authoritative document_sections!
            matched_sec = None
            if cand.source_kind == "LEGACY_UNKNOWN" or not cand.section_id:
                secs = _get_doc_sections(cand.document_id)
                cand_norm = _normalize_match_text(cand.content)
                for s in secs:
                    if cand.section_id and (s.get("id") == cand.section_id or s.get("stable_section_id") == cand.section_id):
                        matched_sec = s
                        break
                    s_norm = _normalize_match_text(s.get("content") or "")
                    if not s_norm or not cand_norm:
                        continue
                    if s_norm in cand_norm or cand_norm in s_norm or (len(cand_norm) >= 40 and cand_norm[20:80] in s_norm):
                        matched_sec = s
                        break
                if matched_sec is None:
                    dropped.append({"document_id": cand.document_id, "reason": "LEGACY_UNRECONCILED"})
                    continue
                resolved_kind = matched_sec.get("source_kind") or "EXTRACTED_TEXT"
                if resolved_kind not in PRIMARY_SOURCE_KINDS:
                    dropped.append({"document_id": cand.document_id, "reason": "RECONCILED_NON_PRIMARY"})
                    continue
                resolved_sec_id = matched_sec.get("stable_section_id") or matched_sec.get("id")
                resolved_content = matched_sec.get("content") or ""
                resolved_location = cand.location or matched_sec.get("location") or ""
                resolved_heading = cand.heading or matched_sec.get("heading") or ""
                resolved_content_hash = matched_sec.get("content_hash")
                resolved_sheet = cand.sheet_name or matched_sec.get("sheet_name")
                resolved_rstart = cand.row_start if cand.row_start is not None else matched_sec.get("row_start")
                resolved_rend = cand.row_end if cand.row_end is not None else matched_sec.get("row_end")
                resolved_page = cand.page_number if cand.page_number is not None else matched_sec.get("page_number")
            else:
                if cand.source_kind not in PRIMARY_SOURCE_KINDS:
                    dropped.append({"document_id": cand.document_id, "reason": "NON_PRIMARY_SOURCE"})
                    continue
                resolved_sec_id = cand.stable_section_id or cand.section_id
                matched_sec = next((
                    sec for sec in _get_doc_sections(cand.document_id)
                    if resolved_sec_id in (sec.get("stable_section_id"), sec.get("id"))
                ), None)
                if not matched_sec or matched_sec.get("source_kind") not in PRIMARY_SOURCE_KINDS:
                    dropped.append({"document_id": cand.document_id, "reason": "MISSING_PRIMARY_SECTION"})
                    continue
                resolved_sec_id = matched_sec.get("stable_section_id") or matched_sec["id"]
                resolved_kind = matched_sec["source_kind"]
                resolved_content = matched_sec.get("content") or ""
                if not resolved_content.strip():
                    dropped.append({"document_id": cand.document_id, "reason": "EMPTY_PRIMARY_SECTION"})
                    continue
                # Keep the ranked chunk only if it is still part of this section.
                if cand.content and cand.content in resolved_content:
                    resolved_content = cand.content
                resolved_location = matched_sec.get("location") or cand.location
                resolved_heading = matched_sec.get("heading") or cand.heading
                resolved_content_hash = matched_sec.get("content_hash")
                resolved_sheet = cand.sheet_name
                resolved_rstart = cand.row_start
                resolved_rend = cand.row_end
                resolved_page = cand.page_number

            dedup_key = (
                cand.document_id,
                cur_version,
                str(cand.chunk_id or resolved_sec_id or ""),
                resolved_location,
            )
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            clause_path = cand.clause_path or _clause_path_for_section(
                cand.document_id, resolved_sec_id, cand.display_heading or resolved_heading
            )
            ev_role = _default_role_for_validity(v_status, doc.get("workflow_status") or "PUBLISHED")
            verified.append(
                {
                    "document_id": cand.document_id,
                    "doc_title": doc["title"],
                    "document_code": doc.get("document_code"),
                    "document_version": cur_version,
                    "workflow_status": doc.get("workflow_status") or "PUBLISHED",
                    "review_status": doc.get("review_status") or "LEGACY_UNVERIFIED",
                    "validity_status": v_status,
                    "validity_label": v_label,
                    "issued_date": format_iso_date(doc.get("issued_date")),
                    "effective_from": format_iso_date(doc.get("effective_from")),
                    "effective_to": format_iso_date(doc.get("effective_to")),
                    "access_scope": doc["access_scope"],
                    "chunk_id": cand.chunk_id,
                    "section_id": resolved_sec_id,
                    "stable_section_id": resolved_sec_id,
                    "source_kind": resolved_kind,
                    "location": resolved_location,
                    "heading": resolved_heading,
                    "display_heading": cand.display_heading,
                    "clause_path": clause_path,
                    "content": resolved_content,
                    "content_hash": resolved_content_hash,
                    "sheet_name": resolved_sheet,
                    "row_start": resolved_rstart,
                    "row_end": resolved_rend,
                    "page_number": resolved_page,
                    "score": cand.score,
                    "rrf_score": cand.rrf_score,
                    "vector_score": cand.vector_score,
                    "lexical_score": cand.lexical_score,
                    "lanes": list(cand.lanes or []),
                    "exact_match": bool(cand.exact_match),
                    "evidence_role": ev_role,
                    "is_mandatory_effect": ev_role == "FUTURE_PENDING",
                    "superseded_subclauses": [],
                    "amends_clause_keys": [],
                    "ambiguous_clause_keys": [],
                    "structure_nodes": _section_structure_spans(cand.document_id, resolved_sec_id),
                }
            )

        # Expand summary-discovered candidate docs using question- & structure-aware scoring across ALL primary sections!
        existing_verified_docs = {v["document_id"] for v in verified}
        for doc_id in payload.summary_candidate_doc_ids[:3]:
            if doc_id in existing_verified_docs:
                continue
            doc = docs_by_id.get(doc_id)
            if not doc:
                continue
            ok, reason, v_status, v_label = _is_doc_eligible(doc)
            if not ok:
                dropped.append({"reason": reason} if reason == "ACCESS_DENIED" else {"document_id": doc_id, "reason": f"SUMMARY_EXPAND_{reason}"})
                continue
            secs = select_relevant_primary_sections(
                payload.question,
                _get_doc_sections(doc_id),
                limit=4,
                structure_nodes=_get_doc_nodes(doc_id),
                clause_keys=requested_clause_keys,
            )
            for s in secs:
                cur_version = int(doc.get("version_number") or 1)
                sec_id = s.get("stable_section_id") or s.get("id")
                dedup_key = (doc_id, cur_version, str(sec_id or ""), s["location"])
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                ev_role = _default_role_for_validity(v_status, doc.get("workflow_status") or "PUBLISHED")
                item = _build_verified_from_section(
                    doc,
                    s,
                    evidence_role=ev_role,
                    is_mandatory_effect=ev_role == "FUTURE_PENDING",
                    score=0.5,
                )
                item["lanes"] = ["summary_expand"]
                verified.append(item)

        # Multi-hop clause-level & whole-doc effective relation resolution + REAL section materialization!
        effective_states: dict[str, Any] = {}
        chain_truncated = False
        relation_conflicts: list[dict[str, Any]] = []
        settings = get_settings()
        if settings.enable_clause_effective_resolver and hasattr(self.repo, "get_relations_for_documents"):
            verified_doc_ids = sorted({v["document_id"] for v in verified})
            if verified_doc_ids:
                rels, graph_truncated = self._load_bounded_relation_graph(verified_doc_ids, docs_by_id, allowed_scopes=allowed_set)
                eff_res = resolve_effective_state(
                    root_doc_ids=verified_doc_ids,
                    docs_by_id=docs_by_id,
                    relations=rels,
                    as_of_date=as_of,
                    allowed_scopes=allowed_set,
                    clause_key=requested_clause_keys[0] if requested_clause_keys else None,
                )
                effective_states = eff_res["doc_states"]
                chain_truncated = bool(eff_res["chain_truncated"] or graph_truncated)
                relation_conflicts = eff_res["conflict_groups"]

                def _materialize_amendment_chain(
                    by_doc_id: str,
                    *,
                    base_doc_id: str,
                    rel_info: dict[str, Any],
                    role_label: str,
                    depth: int = 0,
                    visited_chain: set[str] | None = None,
                ) -> tuple[list[dict[str, Any]], bool, bool]:
                    """Recursively fetch real primary sections from amending/superseding docs (A <- B <- C).

                    Returns (materialized_chunks, withheld_by_restricted, missing_section).
                    """
                    seen_c = set(visited_chain or ())
                    if by_doc_id in seen_c or depth > 6:
                        return [], False, True
                    seen_c.add(by_doc_id)
                    src_doc = docs_by_id.get(by_doc_id)
                    if not src_doc or src_doc.get("access_scope") not in allowed_set:
                        return [], True, False
                    src_state = effective_states.get(by_doc_id) or {}
                    if not src_state or not _is_doc_eligible(src_doc)[0] or src_state.get("withheld_restricted"):
                        return [], True, False

                    src_secs = _get_doc_sections(by_doc_id)
                    if not src_secs:
                        return [], False, True

                    # Check whether src_doc itself is superseded by a deeper doc (e.g., B superseded by C)
                    deep_items: list[dict[str, Any]] = []
                    if src_state.get("superseded_by"):
                        deep_withheld = False
                        deep_missing = False
                        for sup in src_state["superseded_by"]:
                            if sup.get("withheld_restricted"):
                                deep_withheld = True
                                continue
                            di, dw, dm = _materialize_amendment_chain(
                                sup["by_document_id"],
                                base_doc_id=by_doc_id,
                                rel_info=sup,
                                role_label="SUPERSEDING_PRIMARY",
                                depth=depth + 1,
                                visited_chain=seen_c,
                            )
                            deep_items.extend(di)
                            deep_withheld = deep_withheld or dw
                            deep_missing = deep_missing or dm
                        if deep_withheld and not is_history_mode:
                            return [], True, False
                        if deep_missing or not deep_items:
                            return [], False, True
                        if not is_history_mode:
                            return deep_items, False, False

                    # Pick real primary sections on src_doc matching the amending clause / question
                    preferred_sids: set[str] = set()
                    rel_id = rel_info.get("relation_id")
                    if rel_id:
                        matched_rel = next((rr for rr in rels if rr.get("id") == rel_id), None)
                        if matched_rel and matched_rel.get("source_stable_section_id"):
                            preferred_sids.add(str(matched_rel["source_stable_section_id"]))

                    is_whole_supersede = role_label == "SUPERSEDING_PRIMARY"
                    chosen_secs = select_relevant_primary_sections(
                        payload.question,
                        src_secs,
                        limit=3,
                        structure_nodes=_get_doc_nodes(by_doc_id),
                        clause_keys=requested_clause_keys if is_whole_supersede else None,
                        preferred_section_ids=preferred_sids if preferred_sids else None,
                        require_positive_match=is_whole_supersede,
                    )
                    if not is_whole_supersede:
                        chosen_secs = [s for s in chosen_secs if (s.get("stable_section_id") or s.get("id")) in preferred_sids]
                    chosen_secs = [s for s in chosen_secs if (s.get("content") or "").strip()]
                    if not chosen_secs:
                        return [], False, True

                    out_chunks = deep_items
                    src_nodes_by_sec = _nodes_by_section(by_doc_id)
                    src_changes = src_state.get("active_clause_changes") or []
                    for cs in chosen_secs:
                        if _withheld_section(cs, src_state):
                            return [], True, False
                        cls_status, hit_changes = classify_section_against_changes(
                            cs, src_changes, structure_nodes_by_section=src_nodes_by_sec
                        )
                        if cls_status in {"REPLACED", "PARTIAL"}:
                            any_withheld = any(hc.get("withheld_restricted") for hc in hit_changes)
                            if any_withheld:
                                return [], True, False
                            deeper_out: list[dict[str, Any]] = []
                            deeper_missing = False
                            for hc in hit_changes:
                                di, dw, dm = _materialize_amendment_chain(
                                    hc["by_document_id"],
                                    base_doc_id=by_doc_id,
                                    rel_info=hc,
                                    role_label="ACTIVE_AMENDMENT",
                                    depth=depth + 1,
                                    visited_chain=seen_c,
                                )
                                if dw:
                                    return [], True, False
                                if dm:
                                    deeper_missing = True
                                deeper_out.extend(di)
                            if deeper_missing:
                                return [], False, True
                            if deeper_out:
                                out_chunks.extend(deeper_out)
                                if cls_status == "PARTIAL" or is_history_mode:
                                    out_chunks.append(
                                        _build_verified_from_section(
                                            src_doc,
                                            cs,
                                            evidence_role="HISTORICAL_BASE" if is_history_mode else "PARTIAL_BASE",
                                            is_mandatory_effect=True,
                                            supersedes_doc_id=base_doc_id,
                                            condition_note=rel_info.get("condition_note"),
                                            audience_scope=rel_info.get("audience_scope"),
                                            superseded_subclauses=[hc.get("target_clause_key") for hc in hit_changes if hc.get("target_clause_key")],
                                        )
                                    )
                                continue

                        out_chunks.append(
                            _build_verified_from_section(
                                src_doc,
                                cs,
                                evidence_role="HISTORICAL_SUPERSEDED" if src_state.get("superseded_by") else role_label,
                                is_mandatory_effect=True,
                                supersedes_doc_id=base_doc_id,
                                condition_note=rel_info.get("condition_note"),
                                audience_scope=rel_info.get("audience_scope"),
                            )
                        )
                    return out_chunks, False, False

                filtered_verified: list[dict[str, Any]] = []
                materialized_extra: list[dict[str, Any]] = []
                seen_notice_keys: set[tuple[str, str, str]] = set()

                def _add_notice(doc_id: str, by_doc_id: str | None, ck: str | None, reason: str, msg: str) -> None:
                    nk = (doc_id, str(by_doc_id or ""), reason)
                    if nk not in seen_notice_keys:
                        seen_notice_keys.add(nk)
                        missing_evidence_notices.append({
                            "document_id": doc_id,
                            "by_document_id": by_doc_id,
                            "clause_key": ck,
                            "reason": reason,
                            "message": msg,
                        })

                def _withheld_section(sec: dict[str, Any], state: dict[str, Any]) -> bool:
                    keys = state.get("withheld_clause_keys") or []
                    if not keys:
                        return False
                    status, _ = classify_section_against_changes(
                        sec, [{"target_clause_key": k} for k in keys],
                        structure_nodes_by_section=_nodes_by_section(state["document_id"]),
                    )
                    return status != "UNAFFECTED"

                # Route an amendment hit to the original clause before processing ANY
                # branch. A hit on another section of the same document stays independent.
                by_anchor: dict[tuple[str, str], list[dict[str, Any]]] = {}
                unanchored = set()
                for rel in rels:
                    if not amendment_key(rel):
                        continue
                    src = rel["source_document_id"]
                    if src not in effective_states:
                        continue
                    if not rel.get("source_stable_section_id"):
                        # Manual relations may only carry a verbatim evidence excerpt.
                        excerpt = _normalize_match_text(rel.get("evidence_excerpt") or "").rstrip(".")
                        matches = [
                            sec for sec in _get_doc_sections(src)
                            if excerpt and excerpt in _normalize_match_text(sec.get("content") or "")
                        ]
                        if len(matches) != 1:
                            unanchored.add(src)
                            continue
                        rel["source_stable_section_id"] = matches[0].get("stable_section_id") or matches[0]["id"]
                    anchor = (src, str(rel["source_stable_section_id"]))
                    by_anchor.setdefault(anchor, []).append(rel)

                def _clause_has_dd_point(sec: dict[str, Any], clause_prefix: str, sec_nodes: list[dict[str, Any]]) -> bool:
                    dd_key = f"{clause_prefix}diem_dd"
                    d_key = f"{clause_prefix}diem_d"
                    for n in sec_nodes:
                        nk = str(n.get("norm_clause_key") or "").strip().lower()
                        if nk == dd_key or (nk == d_key and n.get("ambiguous_point")):
                            return True
                    body = sec.get("content") or ""
                    return bool(re.search(r"(?:^|(?<=[.;:!?\n])\s*)[ \t]*(?:điểm\s+đ[.):]?|\(đ\)|đ[.)])(?=\s|$)", body, flags=re.I | re.M))

                def _resolve_change_against_source(hc: dict[str, Any], base_sec: dict[str, Any], base_nodes: list[dict[str, Any]]) -> None:
                    ck = str(hc.get("target_clause_key") or "").strip().lower()
                    if not (hc.get("ambiguous_target_point") and (ck == "diem_d" or ck.endswith(".diem_d"))):
                        return
                    rel_id = hc.get("relation_id")
                    matched_rel = next((rr for rr in rels if rr.get("id") == rel_id), None) if rel_id else None
                    pref_sid = str(matched_rel.get("source_stable_section_id")) if (matched_rel and matched_rel.get("source_stable_section_id")) else None
                    src_secs = _get_doc_sections(hc["by_document_id"])
                    if pref_sid:
                        src_secs = sorted(
                            src_secs,
                            key=lambda s: 0 if str(s.get("stable_section_id") or s.get("id")) == pref_sid else 1,
                        )
                    for s in src_secs:
                        pt = extract_explicit_vietnamese_point(f"{s.get('heading') or ''}\n{s.get('content') or ''}")
                        if pt == "dd":
                            hc["target_clause_key"] = f"{ck[:-6]}diem_dd"
                            hc["ambiguous_target_point"] = False
                            return
                        if pt == "d":
                            hc["target_clause_key"] = ck
                            hc["ambiguous_target_point"] = False
                            return
                    if not _clause_has_dd_point(base_sec, ck[:-6], base_nodes):
                        hc["ambiguous_target_point"] = False

                def _base_sections(item: dict[str, Any], path: tuple[str, ...] = ()) -> list[dict[str, Any]]:
                    did = item["document_id"]
                    if did in path or len(path) > 6 or did in unanchored:
                        return []
                    edges = by_anchor.get((did, str(item["section_id"])))
                    if not edges:
                        return [item]
                    roots = []
                    for edge in edges:
                        target_id = edge["target_document_id"]
                        target = docs_by_id.get(target_id)
                        state = effective_states.get(target_id)
                        if not state or not target:
                            return []
                        if not _is_doc_eligible(target)[0] and not state["superseded_by"]:
                            return []
                        src_sec_texts = [
                            f"{s.get('heading') or ''}\n{s.get('content') or ''}"
                            for s in _get_doc_sections(did)
                            if str(s.get("stable_section_id") or s.get("id")) == str(item["section_id"])
                        ]
                        key, is_ambig = resolve_relation_clause_key(edge, source_section_texts=src_sec_texts)
                        match_changes = [{"target_clause_key": key}]
                        if is_ambig and (key == "diem_d" or key.endswith(".diem_d")):
                            match_changes.append({"target_clause_key": f"{key}d"})
                        matches = []
                        target_nodes = _nodes_by_section(target_id)
                        for sec in _get_doc_sections(target_id):
                            if (sec.get("source_kind") not in PRIMARY_SOURCE_KINDS
                                    or not (sec.get("content") or "").strip()):
                                continue
                            match, _ = classify_section_against_changes(
                                sec, match_changes, structure_nodes_by_section=target_nodes,
                            )
                            if match != "UNAFFECTED":
                                base = _build_verified_from_section(
                                    target, sec, evidence_role="ACTIVE_PRIMARY", is_mandatory_effect=True,
                                )
                                matches.extend(_base_sections(base, (*path, did)))
                        if not matches:
                            return []
                        roots.extend(matches)
                    return roots

                seeds: dict[tuple[str, str], dict[str, Any]] = {}
                for hit in verified:
                    roots = _base_sections(hit)
                    if not roots:
                        dropped.append({"document_id": hit["document_id"], "reason": "UNRESOLVED_AMENDMENT_CHAIN"})
                    for root in roots:
                        key = (root["document_id"], root["section_id"] or root["location"])
                        seeds.setdefault(key, root)

                for v in seeds.values():
                    vid = v["document_id"]
                    st = effective_states.get(vid) or {}
                    v["effective_status"] = st.get("effective_status", "ACTIVE")
                    v["active_clause_changes"] = st.get("active_clause_changes") or []
                    v["future_supersedes"] = st.get("future_supersedes") or []

                    if not st or st.get("withheld_restricted") or _withheld_section(v, st):
                        dropped.append({"document_id": vid, "reason": "SUPERSEDED_BY_RESTRICTED_DOC"})
                        continue

                    # 1. Whole-document active supersede (e.g., d100 -> d400 on 2027-01-01)
                    if st.get("superseded_by"):
                        sup_chunks: list[dict[str, Any]] = []
                        sup_withheld = False
                        sup_missing = False
                        for sup in st["superseded_by"]:
                            if sup.get("withheld_restricted"):
                                sup_withheld = True
                                continue
                            sc, sw, sm = _materialize_amendment_chain(
                                sup["by_document_id"],
                                base_doc_id=vid,
                                rel_info=sup,
                                role_label="SUPERSEDING_PRIMARY",
                            )
                            sup_chunks.extend(sc)
                            sup_withheld = sup_withheld or sw
                            sup_missing = sup_missing or sm
                        if sup_withheld:
                            dropped.append({"document_id": vid, "reason": "SUPERSEDED_BY_RESTRICTED_DOC"})
                            continue
                        materialized_extra.extend(sup_chunks)
                        if is_history_mode:
                            _, prior_changes = classify_section_against_changes(
                                v, st.get("historical_clause_changes") or [],
                                structure_nodes_by_section=_nodes_by_section(vid),
                            )
                            before = min((x["effective_from"] for x in st["superseded_by"] if x.get("effective_from")), default=None)
                            v["applies_before"] = min(
                                (x["effective_from"] for x in prior_changes if x.get("effective_from")), default=before,
                            )
                            for change in prior_changes:
                                prior, hidden, missing = _materialize_amendment_chain(
                                    change["by_document_id"], base_doc_id=vid, rel_info=change,
                                    role_label="HISTORICAL_SUPERSEDED",
                                )
                                if not hidden and not missing:
                                    for chunk in prior:
                                        chunk["applies_before"] = before
                                    materialized_extra.extend(prior)
                            v["evidence_role"] = "HISTORICAL_SUPERSEDED"
                            v["is_mandatory_effect"] = True
                            filtered_verified.append(v)
                        else:
                            if not sup_chunks:
                                dropped.append({"document_id": vid, "reason": "SUPERSEDING_DOC_LACKS_CLAUSE" if sup_missing else "SUPERSEDED_AS_OF"})
                                _add_notice(
                                    vid,
                                    st["superseded_by"][0].get("by_document_id"),
                                    requested_clause_keys[0] if requested_clause_keys else None,
                                    "SUPERSEDING_DOC_LACKS_CLAUSE",
                                    "Văn bản gốc đã hết hiệu lực và văn bản thay thế không có đoạn gốc tương ứng với nội dung được hỏi.",
                                )
                            else:
                                dropped.append({"document_id": vid, "reason": "SUPERSEDED_BY_NEW_DOC"})
                        continue

                    # 2. Clause-level active amendments (exact/REPLACED vs sub-clause/PARTIAL)
                    active_changes = st.get("active_clause_changes") or []
                    if active_changes:
                        vid_nodes = _nodes_by_section(vid)
                        cls_status, hit_changes = classify_section_against_changes(
                            v,
                            active_changes,
                            structure_nodes_by_section=vid_nodes,
                        )
                        if cls_status in {"REPLACED", "PARTIAL"}:
                            if any(hc.get("withheld_restricted") for hc in hit_changes):
                                dropped.append({"document_id": vid, "reason": "SUPERSEDED_BY_RESTRICTED_DOC"})
                                continue
                            v_sec_nodes = vid_nodes.get(str(v.get("section_id") or "")) or []
                            for hc in hit_changes:
                                _resolve_change_against_source(hc, v, v_sec_nodes)
                            am_chunks: list[dict[str, Any]] = []
                            missing_any = False
                            superseded_keys: list[str] = []
                            ambiguous_keys: list[str] = []
                            for hc in hit_changes:
                                ac, aw, am = _materialize_amendment_chain(
                                    hc["by_document_id"],
                                    base_doc_id=vid,
                                    rel_info=hc,
                                    role_label="ACTIVE_AMENDMENT",
                                )
                                if aw:
                                    am_chunks = []
                                    dropped.append({"document_id": vid, "reason": "SUPERSEDED_BY_RESTRICTED_DOC"})
                                    missing_any = False
                                    break
                                if am:
                                    missing_any = True
                                    _add_notice(
                                        vid,
                                        hc.get("by_document_id"),
                                        hc.get("target_clause_key"),
                                        "MISSING_AMENDING_SECTION",
                                        f"Văn bản sửa đổi {hc.get('by_document_code') or ''} chưa có đoạn văn bản gốc đầy đủ để xác nhận.",
                                    )
                                ck = str(hc.get("target_clause_key") or "").strip().lower()
                                if ck:
                                    if hc.get("ambiguous_target_point") and (ck == "diem_d" or ck.endswith(".diem_d")):
                                        pair = [ck, f"{ck}d"]
                                        superseded_keys.extend(pair)
                                        ambiguous_keys.extend(pair)
                                        for ac_item in ac:
                                            ac_item["ambiguous_clause_keys"] = sorted(
                                                set((ac_item.get("ambiguous_clause_keys") or []) + pair)
                                            )
                                    else:
                                        superseded_keys.append(ck)
                                        for ac_item in ac:
                                            ac_item["amends_clause_keys"] = sorted(
                                                set((ac_item.get("amends_clause_keys") or []) + [ck])
                                            )
                                am_chunks.extend(ac)
                            else:
                                materialized_extra.extend(am_chunks)
                                if cls_status == "REPLACED":
                                    if is_history_mode:
                                        v["evidence_role"] = "HISTORICAL_BASE"
                                        v["applies_before"] = min(
                                            (x["effective_from"] for x in hit_changes if x.get("effective_from")), default=None,
                                        )
                                        v["is_mandatory_effect"] = True
                                        filtered_verified.append(v)
                                    else:
                                        # Drop stale base clause (even if amending doc is missing section!)
                                        dropped.append({
                                            "document_id": vid,
                                            "reason": "MISSING_AMENDING_SECTION" if (missing_any and not am_chunks) else "REPLACED_BY_AMENDMENT",
                                        })
                                else:
                                    # PARTIAL (e.g. Điều 4 khoản 2 amended, Điều 4 khoản 1 still valid!)
                                    v["evidence_role"] = "HISTORICAL_BASE" if is_history_mode else "PARTIAL_BASE"
                                    v["is_mandatory_effect"] = True
                                    v["superseded_subclauses"] = sorted(set(superseded_keys))
                                    if ambiguous_keys:
                                        v["ambiguous_clause_keys"] = sorted(set(ambiguous_keys))
                                    filtered_verified.append(v)
                            continue
                    filtered_verified.append(v)

                # Merge materialized amendment/superseding sections cleanly (avoid duplicates, upgrade existing vector hit!)
                by_merge_key: dict[tuple[str, int, str], dict[str, Any]] = {}
                final_verified: list[dict[str, Any]] = []
                for item in filtered_verified:
                    mk = (item["document_id"], int(item.get("document_version") or 1), str(item.get("section_id") or item.get("location") or ""))
                    by_merge_key[mk] = item
                    final_verified.append(item)
                for extra in materialized_extra:
                    mk = (extra["document_id"], int(extra.get("document_version") or 1), str(extra.get("section_id") or extra.get("location") or ""))
                    existing = by_merge_key.get(mk)
                    if existing is not None:
                        # Use the original section, never a stale or truncated search snippet.
                        for field in ("content", "content_hash", "heading", "location", "clause_path", "page_number", "evidence_role"):
                            existing[field] = extra[field]
                        existing["is_mandatory_effect"] = True
                        if extra.get("applies_before"):
                            existing["applies_before"] = extra["applies_before"]
                        if extra.get("supersedes_doc_id"):
                            existing["supersedes_doc_id"] = extra["supersedes_doc_id"]
                        if extra.get("condition_note") and not existing.get("condition_note"):
                            existing["condition_note"] = extra["condition_note"]
                        if extra.get("audience_scope") and not existing.get("audience_scope"):
                            existing["audience_scope"] = extra["audience_scope"]
                        if extra.get("superseded_subclauses"):
                            existing["superseded_subclauses"] = sorted(
                                set((existing.get("superseded_subclauses") or []) + extra["superseded_subclauses"])
                            )
                        if extra.get("amends_clause_keys"):
                            existing["amends_clause_keys"] = sorted(
                                set((existing.get("amends_clause_keys") or []) + extra["amends_clause_keys"])
                            )
                        if extra.get("ambiguous_clause_keys"):
                            existing["ambiguous_clause_keys"] = sorted(
                                set((existing.get("ambiguous_clause_keys") or []) + extra["ambiguous_clause_keys"])
                            )
                        if extra.get("structure_nodes") and not existing.get("structure_nodes"):
                            existing["structure_nodes"] = extra["structure_nodes"]
                        continue
                    by_merge_key[mk] = extra
                    final_verified.append(extra)
                verified = [] if chain_truncated else final_verified

        # Detect un-superseded conflicting active documents sharing (norm_code, issuing_body)
        active_by_topic: dict[str, list[dict[str, Any]]] = {}
        seen_doc_ids = {v["document_id"] for v in verified}
        for doc_id in seen_doc_ids:
            doc = docs_by_id.get(doc_id)
            if not doc:
                continue
            tkey = _topic_key(doc)
            if tkey:
                active_by_topic.setdefault(tkey, []).append(doc)
        conflict_groups = list(relation_conflicts)
        for tkey, group_docs in active_by_topic.items():
            if len(group_docs) <= 1:
                continue
            group_ids = {d["id"] for d in group_docs}
            has_pairwise_sup = any(
                d.get("supersedes_document_id") in group_ids
                for d in group_docs
            )
            if not has_pairwise_sup:
                conflict_groups.append(
                    {
                        "key": tkey,
                        "document_ids": [d["id"] for d in group_docs],
                        "titles": [d["title"] for d in group_docs],
                        "reason": "Trùng mã văn bản cùng đơn vị ban hành mà chưa xác định quan hệ thay thế.",
                    }
                )

        return VerifyEvidenceResponse(
            as_of_date=as_of.isoformat(),
            allowed_scopes=allowed_scopes,
            verified_chunks=verified,
            dropped=dropped,
            conflict_groups=conflict_groups,
            effective_states=effective_states,
            missing_evidence_notices=missing_evidence_notices,
            chain_truncated=chain_truncated,
        )

    def prepare_index_cutover(self, doc_id: str, payload: PrepareIndexCutoverRequest) -> dict[str, Any]:
        row = self.repo.prepare_index_cutover(
            doc_id,
            expected_version=payload.expected_version,
            pending_index_version=payload.pending_index_version,
        )
        if not row:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Phiên bản tài liệu đã thay đổi hoặc tài liệu đã bị thu hồi; hủy kích hoạt chỉ mục.",
            )
        return dict(row)

    def clear_pending_cutover(self, doc_id: str, payload: ClearPendingCutoverRequest) -> dict[str, Any]:
        row = self.repo.clear_pending_index_version(
            doc_id,
            pending_index_version=payload.pending_index_version,
            active_index_version=payload.active_index_version,
        )
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu hoặc pending_index_version không khớp.")
        return dict(row)

    def check_access(self, payload: CheckAccessRequest) -> CheckAccessResponse:
        temp_user = AuthUser(
            id="check",
            email="",
            full_name="",
            role=payload.user_role,
            department=payload.user_department,
            department_code=payload.user_department_code,
        )
        allowed_scopes = compute_allowed_scopes(temp_user)
        allowed_set = set(allowed_scopes)
        rows = self.repo.get_documents_by_ids(payload.document_ids)
        by_id = {r["id"]: r for r in rows}

        statuses: dict[str, DocumentAccessStatus] = {}
        for doc_id in payload.document_ids:
            row = by_id.get(doc_id)
            if not row:
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=False,
                    allowed=False,
                    workflow_status="DELETED",
                    reason="Tài liệu đã bị xóa hoặc không còn tồn tại.",
                )
                continue
            wf = row.get("workflow_status") or "PUBLISHED"
            v_status, _ = compute_validity(
                row.get("effective_from"),
                row.get("effective_to"),
                row.get("validity_note"),
                validity_mode=row.get("validity_mode"),
            )
            if row["access_scope"] not in allowed_set:
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=True,
                    allowed=False,
                    workflow_status=wf,
                    validity_status=v_status,
                    reason="Bạn không còn quyền truy cập phạm vi đơn vị của tài liệu này.",
                )
            elif wf == "REVOKED" and payload.user_role == "EMPLOYEE":
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=True,
                    allowed=False,
                    workflow_status=wf,
                    validity_status=v_status,
                    reason="Văn bản này đã bị thu hồi.",
                )
            else:
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=True,
                    allowed=True,
                    workflow_status=wf,
                    validity_status=v_status,
                    reason="",
                )
        return CheckAccessResponse(allowed_scopes=allowed_scopes, statuses=statuses)

    def get_internal_document(self, doc_id: str) -> InternalDocumentInfo:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        sections = self.repo.get_sections(doc_id)
        doc_type = row.get("document_type") or row.get("category") or "Chưa phân loại"
        return InternalDocumentInfo(
            id=row["id"],
            title=row["title"],
            original_filename=row["original_filename"],
            category=row.get("category") or doc_type,
            document_code=row.get("document_code"),
            document_type=doc_type,
            summary=row.get("summary"),
            issuing_body=row.get("issuing_body"),
            issued_date=format_iso_date(row.get("issued_date")),
            effective_from=format_iso_date(row.get("effective_from")),
            effective_to=format_iso_date(row.get("effective_to")),
            validity_note=row.get("validity_note"),
            validity_mode=row.get("validity_mode") or "UNKNOWN",
            signer=row.get("signer"),
            recipients=row.get("recipients"),
            access_scope=row["access_scope"],
            status=row["status"],
            workflow_status=row.get("workflow_status") or "PUBLISHED",
            review_status=row.get("review_status") or "LEGACY_UNVERIFIED",
            version_number=int(row.get("version_number") or 1),
            active_index_version=int(row.get("active_index_version") or 1),
            manual_locked_fields=list(row.get("manual_locked_fields") or []),
            sections_manually_edited=bool(row.get("sections_manually_edited", False)),
            embedding_provider=row.get("embedding_provider"),
            embedding_model=row.get("embedding_model"),
            embedding_dim=row.get("embedding_dim"),
            content_hash=row.get("content_hash"),
            mime_type=row["mime_type"],
            minio_bucket=row["minio_bucket"],
            minio_object_key=row["minio_object_key"],
            needs_ocr=bool(row["needs_ocr"]),
            ocr_used=bool(row.get("ocr_used", False)),
            sections=[
                InternalSectionDTO(
                    id=s.get("id"),
                    stable_section_id=s.get("stable_section_id") or s.get("id"),
                    location=s["location"],
                    heading=s["heading"],
                    content=s["content"],
                    source_kind=s.get("source_kind") or "EXTRACTED_TEXT",
                    version_number=int(s.get("version_number") or 1),
                    page_number=s.get("page_number"),
                    sheet_name=s.get("sheet_name"),
                    row_start=s.get("row_start"),
                    row_end=s.get("row_end"),
                    content_hash=s.get("content_hash"),
                    manually_edited=bool(s.get("manually_edited", False)),
                )
                for s in sections
            ],
        )

    def download_internal_file(self, doc_id: str) -> tuple[bytes, str, str]:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        data = minio_client.download_bytes(row["minio_bucket"], row["minio_object_key"])
        return data, row["original_filename"], row["mime_type"]

    def apply_processing_result(self, doc_id: str, payload: ProcessingResultUpdate) -> DocumentResponse:
        fields_set = payload.model_fields_set
        meta_kwargs: dict[str, Any] = {}

        if "title" in fields_set and _clean_optional_text(payload.title):
            meta_kwargs["title"] = _clean_optional_text(payload.title)

        resolved_type = _clean_optional_text(payload.document_type) or _clean_optional_text(payload.category)
        if ("document_type" in fields_set or "category" in fields_set) and resolved_type:
            meta_kwargs["document_type"] = resolved_type
            meta_kwargs["category"] = resolved_type

        for key in ("document_code", "summary", "issuing_body", "validity_note", "signer", "recipients"):
            if key in fields_set:
                meta_kwargs[key] = _clean_optional_text(getattr(payload, key))

        for date_key in ("issued_date", "effective_from", "effective_to"):
            if date_key in fields_set:
                meta_kwargs[date_key] = _parse_optional_date(
                    getattr(payload, date_key), field_label=date_key, strict=False
                )

        for direct_key in (
            "validity_mode",
            "review_status",
            "active_index_version",
            "embedding_provider",
            "embedding_model",
            "embedding_dim",
            "content_hash",
            "chunking_config",
            "field_provenance",
            "extracted_milestones",
            "referenced_documents",
        ):
            if direct_key in fields_set:
                meta_kwargs[direct_key] = getattr(payload, direct_key)

        if "ocr_used" in fields_set and payload.ocr_used is not None:
            meta_kwargs["ocr_used"] = payload.ocr_used
        if "source" in fields_set and payload.source is not None:
            meta_kwargs["source"] = payload.source

        row = self.repo.apply_processing_result(
            doc_id,
            status=payload.status,
            error_message=payload.error_message,
            sections=[s.model_dump() for s in payload.sections] if payload.sections is not None else None,
            logs=[lg.model_dump() for lg in payload.logs],
            **meta_kwargs,
        )
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        doc_ver = int(row.get("version_number") or 1)
        if payload.structure_nodes is not None and hasattr(self.repo, "replace_structure_nodes"):
            self.repo.replace_structure_nodes(doc_id, doc_ver, payload.structure_nodes)
        if payload.proposed_relations is not None and hasattr(self.repo, "upsert_relations"):
            all_headers = self.repo.list_all_document_headers() if hasattr(self.repo, "list_all_document_headers") else []
            existing_rels = self.repo.get_relations_for_document(doc_id) if hasattr(self.repo, "get_relations_for_document") else []
            prepared = []
            for raw_rel in payload.proposed_relations:
                r = dict(raw_rel)
                r["source_document_id"] = doc_id
                resolved = resolve_relation_target(r, all_headers, existing_edges=existing_rels)
                r.update(resolved)
                r["approval_status"] = "PROPOSED"
                prepared.append(r)
            self.repo.upsert_relations(doc_id, doc_ver, prepared)
        if row.get("document_code") and hasattr(self.repo, "resolve_pending_relations_for_code"):
            self.repo.resolve_pending_relations_for_code(normalize_doc_code_key(row["document_code"]), doc_id)

        return to_document_response(row, sections=self.repo.get_sections(doc_id), logs=self.repo.get_logs(doc_id))

    def get_structure_nodes(self, doc_id: str, user: AuthUser) -> list[StructureNodeDTO]:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if row["access_scope"] not in compute_allowed_scopes(user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền truy cập tài liệu này.")
        nodes = self.repo.get_structure_nodes(doc_id)
        return [
            StructureNodeDTO(
                id=n.get("id"),
                documentId=n.get("document_id"),
                versionNumber=int(n.get("version_number") or 1),
                stableNodeId=n["stable_node_id"],
                parentStableNodeId=n.get("parent_stable_node_id"),
                nodeType=n["node_type"],
                ordinalLabel=n.get("ordinal_label"),
                clausePath=n["clause_path"],
                normClauseKey=n["norm_clause_key"],
                rawHeading=n.get("raw_heading"),
                displayLabel=n["display_label"],
                stableSectionId=n.get("stable_section_id"),
                charStart=n.get("char_start"),
                charEnd=n.get("char_end"),
                pageStart=n.get("page_start"),
                pageEnd=n.get("page_end"),
                nodeOrder=int(n.get("node_order") or 1),
                sourceMethod=n.get("source_method") or "rule",
                confidence=float(n.get("confidence") or 1.0),
            )
            for n in nodes
        ]

    def get_relations(self, doc_id: str, user: AuthUser) -> DocumentRelationsResponse:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        allowed = set(compute_allowed_scopes(user))
        if row["access_scope"] not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền truy cập tài liệu này.")
        raw_rels = self.repo.get_relations_for_document(doc_id)
        doc_ids = sorted(
            {
                doc_id,
                *(r["source_document_id"] for r in raw_rels if r.get("source_document_id")),
                *(r["target_document_id"] for r in raw_rels if r.get("target_document_id")),
                *(cid for r in raw_rels for cid in (r.get("candidate_target_ids") or [])),
            }
        )
        docs_by_id = {d["id"]: d for d in self.repo.get_documents_by_ids(doc_ids)}
        # Dual-end RBAC filtering (counts ONLY reflect visible relations!)
        visible = filter_relations_for_user(raw_rels, docs_by_id, allowed, user.role)
        outgoing = [_relation_to_dto(r, docs_by_id) for r in visible if r["source_document_id"] == doc_id]
        incoming = [_relation_to_dto(r, docs_by_id) for r in visible if r.get("target_document_id") == doc_id and r["source_document_id"] != doc_id]
        return DocumentRelationsResponse(
            outgoing=outgoing,
            incoming=incoming,
            counts={
                "outgoing": len(outgoing),
                "incoming": len(incoming),
                "pendingReview": sum(1 for r in visible if r.get("approval_status") in {"PROPOSED", "NEEDS_RECHECK"}),
            },
        )

    def create_relation(self, doc_id: str, user: AuthUser, payload: CreateRelationRequest) -> DocumentRelationDTO:
        src = self.repo.get_document(doc_id)
        if not src:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy văn bản nguồn.")
        if not can_manage_document(user, src["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền thêm quan hệ cho văn bản này.")
        allowed = set(compute_allowed_scopes(user))
        if payload.targetDocumentId:
            tgt = self.repo.get_document(payload.targetDocumentId)
            if not tgt or tgt["access_scope"] not in allowed:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không tìm thấy hoặc không có quyền với văn bản đích.")
            if payload.relationType == "SUPERSEDES":
                edges = self.repo.get_relations_for_documents([doc_id, payload.targetDocumentId])
                if detect_supersede_cycle(edges, doc_id, payload.targetDocumentId):
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Không thể tạo vòng lặp thay thế (SUPERSEDES cycle).")
        norm_code = normalize_doc_code_key(payload.targetRawCode) if payload.targetRawCode else None
        norm_ck = normalize_clause_key(payload.targetClausePath) if payload.targetClausePath else None
        ev_h = evidence_hash(payload.evidenceExcerpt)
        rel_obj: dict[str, Any] = {
            "source_document_id": doc_id,
            "source_stable_section_id": payload.sourceStableSectionId,
            "source_page": payload.sourcePage,
            "evidence_excerpt": payload.evidenceExcerpt.strip(),
            "evidence_hash": ev_h,
            "target_document_id": payload.targetDocumentId,
            "target_raw_code": _clean_optional_text(payload.targetRawCode),
            "target_norm_code": norm_code,
            "target_issued_date": _parse_optional_date(payload.targetIssuedDate, field_label="Ngày VB đích", strict=True),
            "target_issuing_body": _clean_optional_text(payload.targetIssuingBody),
            "target_clause_path": _clean_optional_text(payload.targetClausePath),
            "target_norm_clause_key": norm_ck or None,
            "target_scope": payload.targetScope,
            "relation_type": payload.relationType,
            "replacement_text": _clean_optional_text(payload.replacementText),
            "replaced_phrase": _clean_optional_text(payload.replacedPhrase),
            "condition_note": _clean_optional_text(payload.conditionNote),
            "audience_scope": _clean_optional_text(payload.audienceScope),
            "effective_from": _parse_optional_date(payload.effectiveFrom, field_label="Hiệu lực từ", strict=True),
            "effective_to": _parse_optional_date(payload.effectiveTo, field_label="Hiệu lực đến", strict=True),
            "resolution_status": "RESOLVED" if payload.targetDocumentId else "UNRESOLVED",
            "approval_status": "APPROVED" if (payload.approveImmediately and user.role in {"ADMIN", "KNOWLEDGE_MANAGER"}) else "PROPOSED",
            "confidence": 1.0,
            "extraction_method": "manual",
            "rule_version": "manual",
            "change_reason": _clean_optional_text(payload.changeReason),
        }
        if not payload.targetDocumentId and norm_code:
            res = resolve_relation_target(rel_obj, self.repo.list_all_document_headers(), existing_edges=self.repo.get_relations_for_document(doc_id))
            rel_obj.update(res)
        if rel_obj["approval_status"] == "APPROVED":
            _validate_relation_approval(rel_obj)
        self.repo.upsert_relations(doc_id, int(src.get("version_number") or 1), [rel_obj])
        self.repo.record_revision(
            doc_id,
            version_number=int(src.get("version_number") or 1),
            action="RELATION_CREATED",
            actor_id=user.id,
            actor_name=user.full_name,
            snapshot={"relation_type": payload.relationType, "target_code": norm_code, "target_id": rel_obj.get("target_document_id")},
            note=payload.changeReason,
        )
        matched = next(
            (r for r in self.repo.get_relations_for_document(doc_id) if r["evidence_hash"] == ev_h and r["relation_type"] == payload.relationType),
            None,
        )
        if not matched:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Quan hệ này đã tồn tại.")
        return _relation_to_dto(matched)

    def update_relation(self, doc_id: str, rel_id: str, user: AuthUser, payload: UpdateRelationRequest) -> DocumentRelationDTO:
        rel = self.repo.get_relation_by_id(rel_id)
        if not rel or (rel["source_document_id"] != doc_id and rel.get("target_document_id") != doc_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy quan hệ văn bản.")
        src = self.repo.get_document(rel["source_document_id"])
        if not src or not can_manage_document(user, src["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền duyệt hoặc sửa quan hệ này.")

        allowed = set(compute_allowed_scopes(user))
        updates: dict[str, Any] = {}
        fields_set = payload.model_fields_set
        if "targetDocumentId" in fields_set:
            if payload.targetDocumentId:
                tgt = self.repo.get_document(payload.targetDocumentId)
                if not tgt or tgt["access_scope"] not in allowed:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền với văn bản đích được chọn.")
                if (payload.relationType or rel["relation_type"]) == "SUPERSEDES":
                    edges = self.repo.get_relations_for_documents([rel["source_document_id"], payload.targetDocumentId])
                    if detect_supersede_cycle(edges, rel["source_document_id"], payload.targetDocumentId):
                        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Phát hiện vòng lặp thay thế (SUPERSEDES cycle).")
                updates["target_document_id"] = payload.targetDocumentId
                updates["resolution_status"] = "RESOLVED"
                updates["candidate_target_ids"] = []
            else:
                updates["target_document_id"] = None
                updates["resolution_status"] = "UNRESOLVED"
        for dto_k, col_k in (
            ("targetRawCode", "target_raw_code"),
            ("targetClausePath", "target_clause_path"),
            ("targetScope", "target_scope"),
            ("relationType", "relation_type"),
            ("replacementText", "replacement_text"),
            ("replacedPhrase", "replaced_phrase"),
            ("conditionNote", "condition_note"),
            ("audienceScope", "audience_scope"),
            ("changeReason", "change_reason"),
        ):
            if dto_k in fields_set:
                updates[col_k] = getattr(payload, dto_k)
        if "targetRawCode" in fields_set:
            updates["target_norm_code"] = normalize_doc_code_key(payload.targetRawCode) or None
        if "targetClausePath" in fields_set:
            updates["target_norm_clause_key"] = normalize_clause_key(payload.targetClausePath) or None
        if "evidenceExcerpt" in fields_set and payload.evidenceExcerpt is not None:
            cleaned_ev = payload.evidenceExcerpt.strip()
            updates["evidence_excerpt"] = cleaned_ev
            updates["evidence_hash"] = evidence_hash(cleaned_ev)
        if "effectiveFrom" in fields_set:
            updates["effective_from"] = _parse_optional_date(payload.effectiveFrom, field_label="Hiệu lực từ", strict=True)
        if "effectiveTo" in fields_set:
            updates["effective_to"] = _parse_optional_date(payload.effectiveTo, field_label="Hiệu lực đến", strict=True)

        if payload.action == "approve":
            if user.role not in {"ADMIN", "KNOWLEDGE_MANAGER"}:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ Quản trị viên hoặc Quản lý tri thức được duyệt quan hệ.")
            merged_for_check = {**rel, **updates}
            _validate_relation_approval(merged_for_check)
            updates["approval_status"] = "APPROVED"
            updates["approved_by"] = user.id
            from datetime import datetime, timezone
            updates["approved_at"] = datetime.now(timezone.utc)
        elif payload.action == "reject":
            updates["approval_status"] = "REJECTED"
        elif payload.action == "mark_recheck":
            updates["approval_status"] = "NEEDS_RECHECK"

        updated = self.repo.update_relation(rel_id, **updates)
        assert updated is not None
        self.repo.record_revision(
            rel["source_document_id"],
            version_number=int(src.get("version_number") or 1),
            action=f"RELATION_{(payload.action or 'update').upper()}",
            actor_id=user.id,
            actor_name=user.full_name,
            snapshot={"relation_id": rel_id, "updates": {k: str(v) for k, v in updates.items()}},
            note=payload.changeReason,
        )
        return _relation_to_dto(updated)

    def search_lexical(self, payload: LexicalSearchRequest) -> LexicalSearchResponse:
        temp_user = AuthUser(
            id="lexical",
            email="",
            full_name="",
            role=payload.user_role,
            department=payload.user_department,
            department_code=payload.user_department_code,
        )
        allowed = compute_allowed_scopes(temp_user)
        as_of = parse_iso_date(payload.as_of_date) if payload.as_of_date else business_today()
        norm_codes = [normalize_doc_code_key(c) for c in payload.norm_codes if c]
        raw_hits = self.repo.search_documents_lexical(
            allowed_scopes=allowed,
            query=payload.query,
            norm_codes=norm_codes,
            clause_keys=payload.clause_keys,
            exclude_workflow_statuses=payload.exclude_workflow_statuses,
            limit=payload.limit,
        )
        q_ascii = strip_accents(payload.query).lower()
        q_tokens = [w for w in re.split(r"[^a-z0-9]+", q_ascii) if len(w) >= 2]
        scored: list[dict[str, Any]] = []
        for h in raw_hits:
            v_status, v_label = compute_validity(
                h.get("effective_from"),
                h.get("effective_to"),
                None,
                validity_mode=h.get("validity_mode"),
                today=as_of,
            )
            doc_code_norm = normalize_doc_code_key(h.get("document_code"))
            heading_ascii = strip_accents(h.get("heading") or "").lower()
            content_ascii = strip_accents(h.get("content") or "").lower()
            title_ascii = strip_accents(h.get("doc_title") or "").lower()
            lex_score = 0.0
            exact_match = False
            for nc in norm_codes:
                if nc and doc_code_norm == nc:
                    lex_score += 50.0
                    exact_match = True
                elif nc and nc in doc_code_norm:
                    lex_score += 20.0
            raw_unicode = unicodedata.normalize("NFC", f"{h.get('heading') or ''}\n{h.get('content') or ''}").lower()
            for ck in payload.clause_keys:
                if ck and normalize_clause_key(h.get("heading") or "") == ck:
                    lex_score += 30.0
                    exact_match = True
                elif ck and ck.split(".")[0].replace("dieu_", "dieu ") in content_ascii:
                    lex_score += 10.0
                if ck and ck.endswith(".diem_dd"):
                    if re.search(r"(?:^|(?<=[.;:!?\n])\s*)[ \t]*(?:điểm\s+đ[.):]?|\(đ\)|đ[.)])(?=\s|$)", raw_unicode, flags=re.M) or re.search(r"\bđiểm\s+đ(?=\b|[).,:;]|$)", raw_unicode):
                        lex_score += 8.0
                elif ck and ck.endswith(".diem_d"):
                    if re.search(r"(?:^|(?<=[.;:!?\n])\s*)[ \t]*(?:điểm\s+d[.):]?|\(d\)|d[.)])(?=\s|$)", raw_unicode, flags=re.M) or re.search(r"\bđiểm\s+d(?=\b|[).,:;]|$)", raw_unicode):
                        lex_score += 8.0
            for tok in q_tokens:
                if tok in title_ascii:
                    lex_score += 3.0
                if tok in heading_ascii:
                    lex_score += 4.0
                if tok in content_ascii:
                    lex_score += 1.5
            if lex_score <= 0:
                continue
            scored.append(
                {
                    "document_id": h["document_id"],
                    "doc_title": h["doc_title"],
                    "document_code": h.get("document_code"),
                    "category": h.get("category") or "",
                    "access_scope": h["access_scope"],
                    "section_id": h.get("stable_section_id") or h.get("section_id"),
                    "stable_section_id": h.get("stable_section_id") or h.get("section_id"),
                    "document_version": int(h.get("document_version") or 1),
                    "index_version": int(h.get("index_version") or 1),
                    "source_kind": h.get("source_kind") or "EXTRACTED_TEXT",
                    "workflow_status": h.get("workflow_status") or "PUBLISHED",
                    "review_status": h.get("review_status") or "LEGACY_UNVERIFIED",
                    "validity_status": v_status,
                    "validity_label": v_label,
                    "issued_date": format_iso_date(h.get("issued_date")),
                    "effective_from": format_iso_date(h.get("effective_from")),
                    "effective_to": format_iso_date(h.get("effective_to")),
                    "location": h["location"],
                    "heading": h["heading"],
                    "display_heading": h.get("display_heading"),
                    "content": h["content"],
                    "content_hash": h.get("content_hash"),
                    "page_number": h.get("page_number"),
                    "sheet_name": h.get("sheet_name"),
                    "row_start": h.get("row_start"),
                    "row_end": h.get("row_end"),
                    "score": round(lex_score, 3),
                    "lexical_score": round(lex_score, 3),
                    "clause_path": h.get("clause_path"),
                    "exact_match": exact_match,
                }
            )
        scored.sort(key=lambda x: (-float(x["score"]), x["document_id"]))
        return LexicalSearchResponse(allowed_scopes=allowed, results=scored[: payload.limit])

    def resolve_effective(self, payload: ResolveEffectiveRequest) -> dict[str, Any]:
        temp_user = AuthUser(
            id="resolve",
            email="",
            full_name="",
            role=payload.user_role,
            department=payload.user_department,
            department_code=payload.user_department_code,
        )
        allowed = set(compute_allowed_scopes(temp_user))
        as_of = parse_iso_date(payload.as_of_date) if payload.as_of_date else business_today()
        docs_by_id = {d["id"]: d for d in self.repo.get_documents_by_ids(payload.document_ids)}
        rels, truncated = self._load_bounded_relation_graph(
            payload.document_ids, docs_by_id, allowed_scopes=allowed,
            max_hops=payload.max_depth, max_docs=payload.max_sources,
        )
        result = resolve_effective_state(
            root_doc_ids=payload.document_ids,
            docs_by_id=docs_by_id,
            relations=rels,
            as_of_date=as_of,
            allowed_scopes=allowed,
            clause_key=payload.clause_key,
            max_depth=payload.max_depth,
            max_sources=payload.max_sources,
        )
        result["chain_truncated"] |= truncated
        return result

    def increment_citation(self, doc_id: str) -> None:
        self.repo.increment_citation(doc_id)

    def get_stats(self) -> DocumentStatsResponse:
        stats = self.repo.get_stats()
        return DocumentStatsResponse(
            totalDocuments=stats["total_documents"],
            indexedCount=stats["indexed_count"],
            processingCount=stats["processing_count"],
            failedCount=stats["failed_count"],
            needsReviewCount=stats.get("needs_review_count", 0),
            conflictCount=stats.get("conflict_count", 0),
            revokedCount=stats.get("revoked_count", 0),
        )
