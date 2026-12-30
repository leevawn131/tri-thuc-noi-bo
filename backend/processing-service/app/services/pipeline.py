import asyncio
import logging
from pathlib import Path
from typing import Any
import uuid
import httpx

from app.core.config import get_settings
from app.services.chunker import build_chunks_from_sections, compute_content_hash
from app.services.extractor import extract_document_sections
from app.services.metadata_extractor import extract_document_metadata_with_ai
from app.services.relation_extractor import extract_relations_from_sections
from app.services.structure_analyzer import build_logical_structure_nodes

logger = logging.getLogger("processing-service")

ALLOWED_MODES = frozenset(
    {"full", "reindex_sections", "update_payload", "reextract_metadata", "ocr_pages"}
)
PRIMARY_SOURCE_KINDS = frozenset(
    {"EXTRACTED_TEXT", "OCR_TEXT", "HUMAN_APPROVED", "TABLE_ROW"}
)
EMBED_BATCH_SIZE = 64


def _format_pipeline_error(exc: Exception) -> str:
    """Extract clean root-cause message (including HTTP body detail) without MDN boilerplate."""
    if isinstance(exc, httpx.HTTPStatusError):
        resp = exc.response
        path = resp.request.url.path if resp.request else ""
        detail = ""
        try:
            body = resp.json()
            if isinstance(body, dict) and body.get("detail") is not None:
                detail = str(body["detail"])
            else:
                detail = str(body)
        except Exception:
            detail = (resp.text or "").strip()
        detail = detail[:320]
        prefix = f"HTTP {resp.status_code}" + (f" ({path})" if path else "")
        return f"{prefix}: {detail}" if detail else prefix
    raw = str(exc).strip()
    cleaned_lines = [
        ln.strip()
        for ln in raw.splitlines()
        if ln.strip() and not ln.strip().lower().startswith("for more information check:")
    ]
    return " ".join(cleaned_lines) or exc.__class__.__name__


async def _request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    retries: int = 3,
    **kwargs,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = await client.request(method, url, **kwargs)
            resp.raise_for_status()
            return resp
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if isinstance(exc, httpx.HTTPStatusError) and 400 <= exc.response.status_code < 500:
                raise
            if attempt < retries:
                await asyncio.sleep(1.5 * attempt)
    assert last_exc is not None
    raise last_exc


async def _fetch_rag_processing_config(
    client: httpx.AsyncClient,
    settings: Any,
    headers: dict[str, str],
) -> tuple[int, int, int | None]:
    default_max = settings.chunk_max_chars
    default_overlap = settings.chunk_overlap_chars
    try:
        resp = await client.get(
            f"{settings.identity_service_url.rstrip('/')}/internal/settings",
            headers=headers,
            timeout=5.0,
        )
        if resp.status_code != 200:
            return default_max, default_overlap, None
        rag_cfg = resp.json().get("ragConfig") or {}
        raw_max = rag_cfg.get("chunkMaxChars")
        chunk_max = max(200, min(3000, int(raw_max if raw_max is not None else default_max)))
        overlap_cap = min(1000, chunk_max - 50)
        raw_overlap = rag_cfg.get("chunkOverlapChars")
        chunk_overlap = max(
            0, min(overlap_cap, int(raw_overlap if raw_overlap is not None else default_overlap))
        )
        ocr_dpi: int | None = None
        if rag_cfg.get("ocrPdfDpi") is not None:
            ocr_dpi = max(100, min(400, int(rag_cfg["ocrPdfDpi"])))
        return chunk_max, chunk_overlap, ocr_dpi
    except Exception:
        return default_max, default_overlap, None


def _should_replace_title(current_title: str, original_filename: str, extracted_title: str | None) -> bool:
    candidate = (extracted_title or "").strip()
    if not candidate:
        return False
    cur = (current_title or "").strip().lower()
    orig = (original_filename or "").strip().lower()
    stem = Path(original_filename or "").stem.strip().lower()
    stem_spaced = stem.replace("_", " ").strip()
    return cur in {"", orig, stem, stem_spaced}


def _ensure_stable_section_ids(document_id: str, sections: list[dict[str, Any]], version_number: int) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for idx, sec in enumerate(sections, start=1):
        copy_sec = dict(sec)
        existing_id = copy_sec.get("stable_section_id") or copy_sec.get("id")
        if not existing_id:
            content_digest = compute_content_hash(
                f"{copy_sec.get('location', '')}\n{copy_sec.get('heading', '')}\n{copy_sec.get('content', '')}"
            )
            existing_id = str(
                uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk-sec:{document_id}:v{version_number}:{idx}:{content_digest[:12]}")
            )
        copy_sec["stable_section_id"] = str(existing_id)
        if not copy_sec.get("id"):
            copy_sec["id"] = str(existing_id)
        if not copy_sec.get("source_kind"):
            copy_sec["source_kind"] = "EXTRACTED_TEXT"
        if not copy_sec.get("content_hash"):
            copy_sec["content_hash"] = compute_content_hash(
                f"{copy_sec.get('heading', '')}\n{copy_sec.get('content', '')}"
            )
        copy_sec["version_number"] = int(copy_sec.get("version_number") or version_number)
        normalized.append(copy_sec)
    return normalized


def _build_auxiliary_summary_section(
    document_id: str,
    title: str,
    doc_type: str,
    meta: dict[str, Any],
    *,
    version_number: int,
) -> dict[str, Any] | None:
    """Build a strictly isolated AI_SUMMARY/METADATA candidate-discovery section.

    NEVER merged into primary document sections or returned as primary proof!
    """
    has_rich_meta = any(
        meta.get(k)
        for k in (
            "document_code",
            "summary",
            "issuing_body",
            "issued_date",
            "effective_from",
            "effective_to",
            "validity_note",
            "signer",
            "recipients",
        )
    )
    if not has_rich_meta:
        return None

    lines = [f"Tiêu đề: {title}", f"Loại văn bản: {doc_type}"]
    if meta.get("document_code"):
        lines.append(f"Mã văn bản: {meta['document_code']}")
    if meta.get("issuing_body"):
        lines.append(f"Đơn vị ban hành: {meta['issuing_body']}")
    if meta.get("issued_date"):
        lines.append(f"Ngày ban hành: {meta['issued_date']}")
    if meta.get("effective_from") or meta.get("effective_to") or meta.get("validity_note"):
        period_parts = []
        if meta.get("effective_from") and meta.get("effective_to"):
            period_parts.append(f"{meta['effective_from']} đến {meta['effective_to']}")
        elif meta.get("effective_from"):
            period_parts.append(f"Từ {meta['effective_from']}")
        elif meta.get("effective_to"):
            period_parts.append(f"Đến {meta['effective_to']}")
        if meta.get("validity_note"):
            period_parts.append(str(meta["validity_note"]))
        lines.append(f"Thời hạn & hiệu lực: {' — '.join(period_parts)}")
    if meta.get("signer"):
        lines.append(f"Người ký: {meta['signer']}")
    if meta.get("recipients"):
        lines.append(f"Nơi nhận / Đối tượng áp dụng: {meta['recipients']}")
    if meta.get("summary"):
        lines.append(f"Tóm tắt (AI/tự động - chỉ dùng tìm ứng viên): {meta['summary']}")

    kind = "AI_SUMMARY" if meta.get("summary") else "METADATA"
    content = "\n".join(lines)
    return {
        "id": None,
        "stable_section_id": f"aux:{document_id}:v{version_number}:{kind.lower()}",
        "source_kind": kind,
        "version_number": version_number,
        "location": "Tóm tắt & hồ sơ văn bản (phụ trợ)",
        "heading": f"Hồ sơ & tóm tắt — {title}",
        "content": content,
        "content_hash": compute_content_hash(content),
    }


def _build_payload_fields(doc: dict[str, Any], *, title: str, doc_type: str, meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_title": title,
        "category": doc_type,
        "access_scope": doc["access_scope"],
        "workflow_status": doc.get("workflow_status") or "PUBLISHED",
        "review_status": doc.get("review_status") or "LEGACY_UNVERIFIED",
        "document_code": meta.get("document_code"),
        "issued_date": meta.get("issued_date"),
        "effective_from": meta.get("effective_from"),
        "effective_to": meta.get("effective_to"),
        "validity_mode": meta.get("validity_mode") or doc.get("validity_mode") or "UNKNOWN",
        "document_version": int(doc.get("version_number") or 1),
    }


async def _fetch_existing_points(
    client: httpx.AsyncClient,
    settings: Any,
    headers: dict[str, str],
    document_id: str,
) -> list[dict[str, Any]]:
    """Fetch existing Qdrant points strictly; NEVER swallow errors into [] (would trigger blind full re-embed!)."""
    resp = await _request_with_retry(
        client,
        "GET",
        f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{document_id}/points",
        headers=headers,
        params={"with_vectors": "true"},
        timeout=30.0,
    )
    return resp.json().get("points") or []


async def _fetch_active_embedding_info(
    client: httpx.AsyncClient,
    settings: Any,
    headers: dict[str, str],
) -> tuple[str | None, str | None, int | None]:
    try:
        resp = await client.get(
            f"{settings.embedding_service_url.rstrip('/')}/health",
            headers=headers,
            timeout=5.0,
        )
        if resp.status_code == 200:
            body = resp.json()
            dim = body.get("dimension")
            return body.get("provider"), body.get("model"), int(dim) if dim is not None else None
    except Exception:
        pass
    return None, None, None


def _merge_selective_ocr_sections(
    existing_sections: list[dict[str, Any]],
    ocr_sections: list[dict[str, Any]],
    target_pages: list[int],
    *,
    override_manual: bool = False,
) -> list[dict[str, Any]]:
    """Replace ONLY non-manually-edited sections on target_pages; keep all other pages untouched!"""
    target_set = {int(p) for p in target_pages}
    preserved: list[dict[str, Any]] = []
    manual_pages: set[int] = set()
    for sec in existing_sections:
        p_num = sec.get("page_number")
        if p_num is not None and int(p_num) in target_set:
            if sec.get("manually_edited") and not override_manual:
                preserved.append(dict(sec))
                manual_pages.add(int(p_num))
            continue
        preserved.append(dict(sec))
    new_additions = [
        dict(sec)
        for sec in ocr_sections
        if int(sec.get("page_number") or 0) not in manual_pages
    ]
    merged = preserved + new_additions
    merged.sort(key=lambda s: int(s.get("page_number") or 1))
    return merged


async def process_document_event(
    document_id: str,
    mode: str = "full",
    *,
    expected_version: int | None = None,
    override_manual: bool = False,
    target_pages: list[int] | None = None,
) -> None:
    if mode not in ALLOWED_MODES:
        raise ValueError(
            f"Chế độ xử lý không hợp lệ: '{mode}'. Chỉ chấp nhận: {sorted(ALLOWED_MODES)}"
        )

    settings = get_settings()
    headers = {"X-Internal-Token": settings.internal_service_token}
    doc_url = settings.document_service_url.rstrip("/")

    logs: list[dict[str, str]] = []

    async with httpx.AsyncClient(timeout=300.0) as client:
        # 1. Fetch document metadata & sections; skip cleanly if document was deleted
        try:
            doc_resp = await _request_with_retry(
                client,
                "GET",
                f"{doc_url}/internal/documents/{document_id}",
                headers=headers,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                logger.warning("Skipping processing event for deleted document %s (mode=%s)", document_id, mode)
                return
            raise

        doc = doc_resp.json()
        doc_version = int(doc.get("version_number") or 1)
        workflow_status = str(doc.get("workflow_status") or "PUBLISHED")

        # Stale event guard: never overwrite a newer version!
        if expected_version is not None and int(expected_version) != doc_version:
            logger.info(
                "Skipping stale event for %s: event_version=%s != current_version=%s",
                document_id,
                expected_version,
                doc_version,
            )
            return

        # Revocation guard: revoked docs must NEVER be re-activated by queued full/reindex jobs!
        if workflow_status == "REVOKED" and mode != "update_payload":
            logger.info("Skipping %s job for REVOKED document %s", mode, document_id)
            return

        chunk_max_chars, chunk_overlap_chars, ocr_pdf_dpi = await _fetch_rag_processing_config(
            client, settings, headers
        )
        locked_fields = set(doc.get("manual_locked_fields") or [])
        sections_manually_edited = bool(doc.get("sections_manually_edited"))

        resolved_title = doc["title"]
        resolved_type = doc.get("document_type") or doc.get("category") or "Khác"
        meta_source = {
            "document_code": doc.get("document_code"),
            "summary": doc.get("summary"),
            "issuing_body": doc.get("issuing_body"),
            "issued_date": doc.get("issued_date"),
            "effective_from": doc.get("effective_from"),
            "effective_to": doc.get("effective_to"),
            "validity_note": doc.get("validity_note"),
            "validity_mode": doc.get("validity_mode") or "UNKNOWN",
            "signer": doc.get("signer"),
            "recipients": doc.get("recipients"),
        }

        # FAST PATH: selective Qdrant payload update (0 OCR, 0 embedding, 0 MinIO download!)
        if mode == "update_payload":
            payload_fields = _build_payload_fields(doc, title=resolved_title, doc_type=resolved_type, meta=meta_source)
            await _request_with_retry(
                client,
                "POST",
                f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{document_id}/payload",
                headers=headers,
                json={"payload": payload_fields},
            )
            logs.append(
                {
                    "stage": "PAYLOAD_SYNC",
                    "status": "COMPLETED",
                    "message": "Đã cập nhật chọn lọc payload quyền/hiệu lực/metadata trên Qdrant (giữ nguyên vector).",
                }
            )
            await _request_with_retry(
                client,
                "PUT",
                f"{doc_url}/internal/documents/{document_id}/processing-result",
                headers=headers,
                json={
                    "status": doc.get("status") if doc.get("status") == "INDEXED" else "INDEXED",
                    "error_message": None,
                    "logs": logs,
                },
            )
            return

        # Mark PROCESSING only for active indexing / metadata extraction paths
        await _request_with_retry(
            client,
            "PUT",
            f"{doc_url}/internal/documents/{document_id}/processing-result",
            headers=headers,
            json={
                "status": "PROCESSING",
                "logs": [
                    {
                        "stage": "PROCESSING",
                        "status": "STARTED",
                        "message": f"Bắt đầu xử lý tài liệu (chế độ: {mode}).",
                    }
                ],
            },
        )

        ocr_used = bool(doc.get("ocr_used"))
        source_label: str | None = None
        extracted_meta: dict[str, Any] | None = None
        content_hash_val: str | None = doc.get("content_hash")

        try:
            # FAST PATH 2: re-extract metadata proposals from saved sections (0 MinIO, 0 OCR, 0 embedding!)
            if mode == "reextract_metadata":
                sections = doc.get("sections") or []
                if not sections:
                    raise ValueError("Tài liệu chưa có mục nội dung nào để trích xuất lại metadata.")
                full_text = "\n\n".join(
                    f"{sec.get('heading', '')}\n{sec.get('content', '')}" for sec in sections
                )
                extracted_meta, used_llm = await extract_document_metadata_with_ai(
                    full_text,
                    sections,
                    doc["original_filename"],
                    ollama_base_url=settings.ollama_base_url,
                    ollama_model=settings.effective_metadata_model,
                    timeout_seconds=min(300.0, max(120.0, float(settings.ollama_timeout_seconds))),
                    existing_doc=doc,
                    manual_locked_fields=locked_fields,
                    override_manual=override_manual,
                )
                if "title" not in locked_fields and _should_replace_title(
                    doc["title"], doc["original_filename"], extracted_meta.get("title")
                ):
                    resolved_title = extracted_meta["title"]
                if "document_type" not in locked_fields:
                    resolved_type = extracted_meta.get("document_type") or resolved_type
                has_conflicts = bool(extracted_meta.get("conflicts"))
                method_note = f"AI ({settings.effective_metadata_model})" if used_llm else "quy tắc tiếng Việt"
                logs.append(
                    {
                        "stage": "METADATA",
                        "status": "COMPLETED",
                        "message": f"Đã trích xuất lại metadata từ sections bằng {method_note} (không chạy OCR/embedding).",
                    }
                )
                meta_payload = _build_payload_fields(
                    doc, title=resolved_title, doc_type=resolved_type, meta=extracted_meta
                )
                try:
                    await _request_with_retry(
                        client,
                        "POST",
                        f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{document_id}/payload",
                        headers=headers,
                        json={"payload": meta_payload},
                    )
                except Exception as exc:
                    logs.append(
                        {
                            "stage": "PAYLOAD_SYNC",
                            "status": "WARNING",
                            "message": f"Chưa đồng bộ được payload lên Qdrant: {exc}",
                        }
                    )

                update_body: dict[str, Any] = {
                    "status": "INDEXED" if doc.get("status") == "INDEXED" else "INDEXED",
                    "error_message": None,
                    "logs": logs,
                    "review_status": "CONFLICT" if has_conflicts else ("APPROVED" if doc.get("review_status") == "APPROVED" else "NEEDS_REVIEW"),
                    "extracted_milestones": extracted_meta.get("extracted_milestones") or [],
                    "referenced_documents": extracted_meta.get("referenced_documents") or [],
                    "field_provenance": extracted_meta.get("field_provenance") or {},
                    "validity_mode": extracted_meta.get("validity_mode") or "UNKNOWN",
                }
                if settings.enable_logical_structure:
                    update_body["structure_nodes"] = build_logical_structure_nodes(document_id, doc_version, sections)
                if settings.enable_document_relations:
                    update_body["proposed_relations"] = extract_relations_from_sections(
                        sections,
                        own_doc_code=extracted_meta.get("document_code") or doc.get("document_code"),
                        own_effective_from=extracted_meta.get("effective_from") or doc.get("effective_from"),
                    )
                for k in (
                    "document_code",
                    "summary",
                    "issuing_body",
                    "issued_date",
                    "effective_from",
                    "effective_to",
                    "validity_note",
                    "signer",
                    "recipients",
                ):
                    if override_manual or k not in locked_fields:
                        update_body[k] = extracted_meta.get(k)
                if override_manual or "title" not in locked_fields:
                    update_body["title"] = resolved_title
                if override_manual or "document_type" not in locked_fields:
                    update_body["document_type"] = resolved_type
                    update_body["category"] = resolved_type
                await _request_with_retry(
                    client,
                    "PUT",
                    f"{doc_url}/internal/documents/{document_id}/processing-result",
                    headers=headers,
                    json=update_body,
                )
                return

            if mode == "reindex_sections":
                sections = _ensure_stable_section_ids(
                    document_id, doc.get("sections") or [], doc_version
                )
                if not sections:
                    raise ValueError("Tài liệu chưa có mục nội dung nào để lập chỉ mục.")
                logs.append(
                    {
                        "stage": "EXTRACT",
                        "status": "SKIPPED",
                        "message": f"Sử dụng {len(sections)} mục nội dung đã lưu (không tải lại tệp gốc).",
                    }
                )
            else:
                # 2. Download original file from document-service (MinIO)
                dl_resp = await _request_with_retry(
                    client,
                    "GET",
                    f"{doc_url}/internal/documents/{document_id}/download",
                    headers=headers,
                )
                file_bytes = dl_resp.content
                logs.append(
                    {
                        "stage": "DOWNLOAD",
                        "status": "COMPLETED",
                        "message": f"Đã tải tệp gốc ({len(file_bytes)} bytes) từ MinIO.",
                    }
                )

                # 3. Extract text (+ automatic per-page OCR & stamped header OCR)
                if mode == "ocr_pages":
                    if not target_pages:
                        raise ValueError(
                            "Chế độ 'ocr_pages' yêu cầu danh sách target_pages hợp lệ (không tự động ép OCR toàn bộ tệp)."
                        )
                    extraction = await extract_document_sections(
                        file_bytes,
                        doc["original_filename"],
                        doc["mime_type"],
                        False,
                        pdf_dpi=ocr_pdf_dpi,
                        target_ocr_pages=target_pages,
                    )
                    merged_raw = _merge_selective_ocr_sections(
                        doc.get("sections") or [],
                        extraction.sections,
                        extraction.ocr_pages or target_pages,
                        override_manual=override_manual,
                    )
                    if not merged_raw:
                        raise ValueError(
                            f"Không nhận dạng được nội dung từ các trang OCR yêu cầu ({target_pages})."
                        )
                    sections = _ensure_stable_section_ids(document_id, merged_raw, doc_version)
                else:
                    force_ocr_flag = bool(doc.get("needs_ocr"))
                    extraction = await extract_document_sections(
                        file_bytes,
                        doc["original_filename"],
                        doc["mime_type"],
                        force_ocr_flag,
                        pdf_dpi=ocr_pdf_dpi,
                    )
                    raw_sections = extraction.sections
                    if not raw_sections:
                        raise ValueError(
                            "Không trích xuất được nội dung văn bản (kể cả sau khi kiểm tra OCR tự động). Hãy kiểm tra chất lượng tệp hoặc dùng nút Xử lý lại (ép OCR)."
                        )

                    if sections_manually_edited and not override_manual and doc.get("sections"):
                        sections = _ensure_stable_section_ids(document_id, doc["sections"], doc_version)
                        logs.append(
                            {
                                "stage": "EXTRACT",
                                "status": "PRESERVED",
                                "message": "Giữ nguyên các mục nội dung đã chỉnh sửa thủ công (không ghi đè bằng bản trích xuất mới).",
                            }
                        )
                    else:
                        sections = _ensure_stable_section_ids(document_id, raw_sections, doc_version)

                ocr_used = extraction.ocr_used
                source_label = "Tải lên trực tiếp (OCR)" if ocr_used else "Tải lên trực tiếp"
                content_hash_val = compute_content_hash(
                    "\n\n".join(f"{s.get('heading', '')}\n{s.get('content', '')}" for s in sections)
                )
                logs.append(
                    {
                        "stage": "OCR" if ocr_used else "EXTRACT",
                        "status": "COMPLETED",
                        "message": extraction.summary
                        or (
                            f"Đã nhận dạng OCR và trích xuất {len(sections)} mục nội dung."
                            if ocr_used
                            else f"Đã trích xuất {len(sections)} mục nội dung từ tệp văn bản."
                        ),
                    }
                )

                # 3b. Extract metadata, auto-classify type & generate summary via Ollama + rules
                full_text = "\n\n".join(
                    f"{sec.get('heading', '')}\n{sec.get('content', '')}" for sec in sections
                )
                extracted_meta, used_llm = await extract_document_metadata_with_ai(
                    full_text,
                    sections,
                    doc["original_filename"],
                    header_ocr_text=extraction.header_ocr_text,
                    ollama_base_url=settings.ollama_base_url,
                    ollama_model=settings.effective_metadata_model,
                    timeout_seconds=min(300.0, max(120.0, float(settings.ollama_timeout_seconds))),
                    existing_doc=doc,
                    manual_locked_fields=locked_fields,
                    override_manual=override_manual,
                )
                if (override_manual or "title" not in locked_fields) and _should_replace_title(
                    doc["title"], doc["original_filename"], extracted_meta.get("title")
                ):
                    resolved_title = extracted_meta["title"]
                if override_manual or "document_type" not in locked_fields:
                    resolved_type = extracted_meta.get("document_type") or "Khác"
                meta_source = extracted_meta
                code_note = f", mã {extracted_meta['document_code']}" if extracted_meta.get("document_code") else ""
                method_note = f"AI ({settings.effective_metadata_model})" if used_llm else "quy tắc tiếng Việt"
                logs.append(
                    {
                        "stage": "METADATA",
                        "status": "COMPLETED",
                        "message": f"Đã tự động phân loại “{resolved_type}”{code_note} và tạo tóm tắt bằng {method_note}.",
                    }
                )

            # 4. Separate primary chunks from auxiliary AI_SUMMARY/METADATA chunk!
            primary_chunks = build_chunks_from_sections(
                sections,
                max_chars=chunk_max_chars,
                overlap_chars=chunk_overlap_chars,
                document_version=doc_version,
            )
            aux_section = _build_auxiliary_summary_section(
                document_id,
                resolved_title,
                resolved_type,
                meta_source,
                version_number=doc_version,
            )
            aux_chunks = (
                build_chunks_from_sections(
                    [aux_section],
                    max_chars=chunk_max_chars,
                    overlap_chars=0,
                    document_version=doc_version,
                )
                if aux_section
                else []
            )
            # Re-index chunk_index sequentially across primary + auxiliary
            chunks = [*primary_chunks, *aux_chunks]
            for seq_idx, ch in enumerate(chunks):
                ch["chunk_index"] = seq_idx
            if not primary_chunks:
                raise ValueError("Không tạo được đoạn văn bản gốc (chunks) hợp lệ để lập chỉ mục.")

            logs.append(
                {
                    "stage": "CHUNKING",
                    "status": "COMPLETED",
                    "message": (
                        f"Đã chia thành {len(primary_chunks)} đoạn gốc + {len(aux_chunks)} đoạn tóm tắt phụ trợ "
                        f"(tối đa {chunk_max_chars} ký tự, gối đầu {chunk_overlap_chars} ký tự)."
                    ),
                }
            )

            # 5. Reuse compatible existing vectors strictly (no silent fallback on cache read failure,
            #    and NEVER reuse AI_SUMMARY/METADATA vectors for primary chunks!)
            active_provider, active_model, active_dim = await _fetch_active_embedding_info(client, settings, headers)
            reusable_vectors: dict[str, list[float]] = {}
            if mode in {"reindex_sections", "ocr_pages"} and active_provider and active_model:
                existing_points = await _fetch_existing_points(client, settings, headers, document_id)
                for pt in existing_points:
                    pl = pt.get("payload") or {}
                    vec = pt.get("vector")
                    ch_hash = pl.get("chunk_hash")
                    src_kind = pl.get("source_kind") or ""
                    if src_kind in {"AI_SUMMARY", "METADATA"}:
                        continue
                    dim_ok = active_dim is None or (isinstance(vec, list) and len(vec) == active_dim)
                    if (
                        isinstance(vec, list)
                        and vec
                        and dim_ok
                        and ch_hash
                        and pl.get("embedding_provider") == active_provider
                        and pl.get("embedding_model") == active_model
                    ):
                        reusable_vectors[ch_hash] = vec

            vectors_by_idx: dict[int, list[float]] = {}
            missing_indices: list[int] = []
            for idx, ch in enumerate(chunks):
                cached = reusable_vectors.get(ch["chunk_hash"])
                if cached is not None:
                    vectors_by_idx[idx] = cached
                else:
                    missing_indices.append(idx)

            emb_provider = active_provider or doc.get("embedding_provider")
            emb_model = active_model or doc.get("embedding_model")
            emb_dim = doc.get("embedding_dim")

            if missing_indices:
                new_vectors: list[list[float]] = []
                for start in range(0, len(missing_indices), EMBED_BATCH_SIZE):
                    batch_indices = missing_indices[start : start + EMBED_BATCH_SIZE]
                    embed_resp = await _request_with_retry(
                        client,
                        "POST",
                        f"{settings.embedding_service_url.rstrip('/')}/internal/embed",
                        headers=headers,
                        timeout=600.0,
                        json={
                            "texts": [chunks[i]["content"] for i in batch_indices],
                            "input_type": "document",
                        },
                    )
                    emb_body = embed_resp.json()
                    batch_vectors = emb_body["embeddings"]
                    if len(batch_vectors) != len(batch_indices):
                        raise RuntimeError("Số lượng vector embedding không khớp với số lượng chunks.")
                    emb_provider = emb_body.get("provider") or emb_provider
                    emb_model = emb_body.get("model") or emb_model
                    emb_dim = emb_body.get("dimension") or (len(batch_vectors[0]) if batch_vectors else emb_dim)
                    for i, vec in zip(batch_indices, batch_vectors):
                        vectors_by_idx[i] = vec
                    new_vectors.extend(batch_vectors)
            elif vectors_by_idx:
                emb_dim = len(next(iter(vectors_by_idx.values())))

            vectors = [vectors_by_idx[i] for i in range(len(chunks))]
            logs.append(
                {
                    "stage": "EMBEDDING",
                    "status": "COMPLETED",
                    "message": (
                        f"Đã tạo mới {len(missing_indices)} vector, tái sử dụng {len(chunks) - len(missing_indices)} vector tương thích "
                        f"({emb_provider or 'unknown'}/{emb_model or 'unknown'})."
                    ),
                }
            )

            # 6. Recoverable 4-step index cutover:
            #    (1) Stage hidden v_new in Qdrant
            #    (2) Fence DB pending_index_version (verifies version & not REVOKED!)
            #    (3) Activate v_new in Qdrant (deactivates v_old without deleting it)
            #    (4) Commit DB active_index_version=v_new and clear pending_index_version
            #    On failure after step (3), compensate back to v_old and clear pending fence!
            prev_index_version = int(doc.get("active_index_version") or 1)
            new_index_version = prev_index_version + 1
            index_chunks = [
                {
                    "chunk_id": chunk["chunk_id"],
                    "chunk_hash": chunk["chunk_hash"],
                    "section_id": chunk.get("section_id"),
                    "stable_section_id": chunk.get("stable_section_id"),
                    "source_kind": chunk["source_kind"],
                    "chunk_index": chunk["chunk_index"],
                    "location": chunk["location"],
                    "heading": chunk["heading"],
                    "content": chunk["content"],
                    "page_number": chunk.get("page_number"),
                    "sheet_name": chunk.get("sheet_name"),
                    "row_start": chunk.get("row_start"),
                    "row_end": chunk.get("row_end"),
                    "vector": vec,
                }
                for chunk, vec in zip(chunks, vectors)
            ]
            staged_cutover = bool(settings.enable_staged_index_cutover)
            prepared_cutover = False
            activated_qdrant = False
            await _request_with_retry(
                client,
                "POST",
                f"{settings.retrieval_service_url.rstrip('/')}/internal/index",
                headers=headers,
                json={
                    "document_id": document_id,
                    "title": resolved_title,
                    "category": resolved_type,
                    "access_scope": doc["access_scope"],
                    "document_version": doc_version,
                    "index_version": new_index_version,
                    "workflow_status": workflow_status,
                    "review_status": doc.get("review_status") or "LEGACY_UNVERIFIED",
                    "document_code": meta_source.get("document_code"),
                    "issued_date": meta_source.get("issued_date"),
                    "effective_from": meta_source.get("effective_from"),
                    "effective_to": meta_source.get("effective_to"),
                    "validity_mode": meta_source.get("validity_mode") or "UNKNOWN",
                    "embedding_provider": emb_provider,
                    "embedding_model": emb_model,
                    "stage_only": staged_cutover,
                    "retain_previous_versions": staged_cutover,
                    "chunks": index_chunks,
                },
            )
            if staged_cutover:
                # Step (2): atomic DB fence before touching active Qdrant flag
                await _request_with_retry(
                    client,
                    "POST",
                    f"{doc_url}/internal/documents/{document_id}/prepare-index-cutover",
                    headers=headers,
                    json={
                        "expected_version": doc_version,
                        "pending_index_version": new_index_version,
                    },
                )
                prepared_cutover = True
                try:
                    # Step (3): activate v_new in Qdrant
                    await _request_with_retry(
                        client,
                        "POST",
                        f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{document_id}/activate-version",
                        headers=headers,
                        json={"index_version": new_index_version},
                    )
                    activated_qdrant = True
                except Exception:
                    # Compensate DB fence & best-effort restore v_old in Qdrant
                    try:
                        await _request_with_retry(
                            client,
                            "POST",
                            f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{document_id}/activate-version",
                            headers=headers,
                            json={"index_version": prev_index_version},
                        )
                    except Exception:
                        pass
                    try:
                        await _request_with_retry(
                            client,
                            "POST",
                            f"{doc_url}/internal/documents/{document_id}/clear-pending-cutover",
                            headers=headers,
                            json={
                                "pending_index_version": new_index_version,
                                "active_index_version": prev_index_version,
                            },
                        )
                    except Exception:
                        pass
                    raise
            logs.append(
                {
                    "stage": "INDEXING",
                    "status": "COMPLETED",
                    "message": (
                        f"Đã lưu an toàn {len(index_chunks)} vector (v{new_index_version}) vào Qdrant "
                        f"({'4-step staged cutover' if staged_cutover else 'direct'}, scope: {doc['access_scope']}, workflow: {workflow_status})."
                    ),
                }
            )

            # 6b. Derive logical structure nodes and proposed relations (without re-embedding)
            structure_nodes: list[dict[str, Any]] | None = None
            proposed_relations: list[dict[str, Any]] | None = None
            if mode in {"full", "ocr_pages"}:
                if settings.enable_logical_structure:
                    structure_nodes = build_logical_structure_nodes(document_id, doc_version, sections)
                if settings.enable_document_relations:
                    proposed_relations = extract_relations_from_sections(
                        sections,
                        own_doc_code=meta_source.get("document_code"),
                        own_effective_from=meta_source.get("effective_from"),
                    )

            # 7. Persist INDEXED status, version metadata, sections, structure, relations & provenance
            payload: dict[str, Any] = {
                "status": "INDEXED",
                "error_message": None,
                "logs": logs,
                "active_index_version": new_index_version,
                "pending_index_version": None,
                "embedding_provider": emb_provider,
                "embedding_model": emb_model,
                "embedding_dim": emb_dim,
                "content_hash": content_hash_val,
                "chunking_config": {
                    "chunkMaxChars": chunk_max_chars,
                    "chunkOverlapChars": chunk_overlap_chars,
                    "ocrPdfDpi": ocr_pdf_dpi,
                },
            }
            if mode in {"full", "ocr_pages"}:
                payload["ocr_used"] = ocr_used
                payload["source"] = source_label
                if not sections_manually_edited or override_manual or mode == "ocr_pages":
                    payload["sections"] = sections
                if structure_nodes is not None:
                    payload["structure_nodes"] = structure_nodes
                if proposed_relations is not None:
                    payload["proposed_relations"] = proposed_relations
                if extracted_meta is not None:
                    has_conflicts = bool(extracted_meta.get("conflicts"))
                    payload["extracted_milestones"] = extracted_meta.get("extracted_milestones") or []
                    payload["referenced_documents"] = extracted_meta.get("referenced_documents") or []
                    payload["field_provenance"] = extracted_meta.get("field_provenance") or {}
                    payload["validity_mode"] = extracted_meta.get("validity_mode") or "UNKNOWN"
                    if has_conflicts:
                        payload["review_status"] = "CONFLICT"
                    elif doc.get("review_status") == "LEGACY_UNVERIFIED":
                        payload["review_status"] = "NEEDS_REVIEW"

                    if override_manual or "title" not in locked_fields:
                        payload["title"] = resolved_title
                    if override_manual or "document_type" not in locked_fields:
                        payload["document_type"] = resolved_type
                        payload["category"] = resolved_type
                    for key in (
                        "document_code",
                        "summary",
                        "issuing_body",
                        "issued_date",
                        "effective_from",
                        "effective_to",
                        "validity_note",
                        "signer",
                        "recipients",
                    ):
                        if override_manual or key not in locked_fields:
                            payload[key] = extracted_meta.get(key)
            elif mode == "reindex_sections":
                # Keep stable_section_id and provenance synced in Postgres
                payload["sections"] = sections

            try:
                await _request_with_retry(
                    client,
                    "PUT",
                    f"{doc_url}/internal/documents/{document_id}/processing-result",
                    headers=headers,
                    json=payload,
                )
            except Exception:
                # Step (4) failed after Qdrant activation: compensate back to prev_index_version!
                if staged_cutover and (activated_qdrant or prepared_cutover):
                    if activated_qdrant:
                        try:
                            await _request_with_retry(
                                client,
                                "POST",
                                f"{settings.retrieval_service_url.rstrip('/')}/internal/documents/{document_id}/activate-version",
                                headers=headers,
                                json={"index_version": prev_index_version},
                            )
                        except Exception:
                            logger.exception("Compensation failed restoring Qdrant v%s for %s", prev_index_version, document_id)
                    try:
                        await _request_with_retry(
                            client,
                            "POST",
                            f"{doc_url}/internal/documents/{document_id}/clear-pending-cutover",
                            headers=headers,
                            json={
                                "pending_index_version": new_index_version,
                                "active_index_version": prev_index_version,
                            },
                        )
                    except Exception:
                        logger.exception("Compensation failed clearing pending_index_version for %s", document_id)
                raise
            logger.info(
                "Document %s processed and INDEXED (%d primary + %d aux chunks, index v%d)",
                document_id,
                len(primary_chunks),
                len(aux_chunks),
                new_index_version,
            )

        except Exception as exc:
            err_msg = _format_pipeline_error(exc)[:500]
            logger.exception("Failed processing document %s: %s", document_id, err_msg)
            logs.append(
                {
                    "stage": "PIPELINE",
                    "status": "FAILED",
                    "message": err_msg,
                }
            )
            try:
                await _request_with_retry(
                    client,
                    "PUT",
                    f"{doc_url}/internal/documents/{document_id}/processing-result",
                    headers=headers,
                    json={
                        "status": "FAILED",
                        "error_message": err_msg,
                        "logs": logs,
                    },
                )
            except Exception:
                logger.exception("Could not update FAILED state for document %s", document_id)
            raise
