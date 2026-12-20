import asyncio
import logging
from pathlib import Path
from typing import Any
import httpx

from app.core.config import get_settings
from app.services.chunker import build_chunks_from_sections
from app.services.extractor import extract_document_sections
from app.services.metadata_extractor import extract_document_metadata_with_ai

logger = logging.getLogger("processing-service")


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
        chunk_max = max(200, min(3000, int(rag_cfg.get("chunkMaxChars", default_max))))
        overlap_cap = min(1000, chunk_max - 50)
        chunk_overlap = max(0, min(overlap_cap, int(rag_cfg.get("chunkOverlapChars", default_overlap))))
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


def _build_metadata_section(title: str, doc_type: str, meta: dict[str, Any]) -> dict[str, Any] | None:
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
        lines.append(f"Tóm tắt: {meta['summary']}")

    return {
        "id": None,
        "location": "Thông tin văn bản",
        "heading": f"Hồ sơ & tóm tắt — {title}",
        "content": "\n".join(lines),
    }


async def process_document_event(document_id: str, mode: str = "full") -> None:
    settings = get_settings()
    headers = {"X-Internal-Token": settings.internal_service_token}
    doc_url = settings.document_service_url.rstrip("/")

    logs: list[dict[str, str]] = []

    async with httpx.AsyncClient(timeout=120.0) as client:
        # 1. Fetch document metadata & sections
        doc_resp = await _request_with_retry(
            client,
            "GET",
            f"{doc_url}/internal/documents/{document_id}",
            headers=headers,
        )
        doc = doc_resp.json()
        chunk_max_chars, chunk_overlap_chars, ocr_pdf_dpi = await _fetch_rag_processing_config(
            client, settings, headers
        )

        # Mark PROCESSING immediately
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

        ocr_used = False
        source_label: str | None = None
        extracted_meta: dict[str, Any] | None = None
        resolved_title = doc["title"]
        resolved_type = doc.get("document_type") or doc.get("category") or "Khác"

        try:
            if mode == "reindex_sections":
                sections = doc.get("sections") or []
                if not sections:
                    raise ValueError("Tài liệu chưa có mục nội dung nào để lập chỉ mục.")
                logs.append(
                    {
                        "stage": "EXTRACT",
                        "status": "SKIPPED",
                        "message": f"Sử dụng {len(sections)} mục nội dung đã chỉnh sửa.",
                    }
                )
                meta_source = {
                    "document_code": doc.get("document_code"),
                    "summary": doc.get("summary"),
                    "issuing_body": doc.get("issuing_body"),
                    "issued_date": doc.get("issued_date"),
                    "effective_from": doc.get("effective_from"),
                    "effective_to": doc.get("effective_to"),
                    "validity_note": doc.get("validity_note"),
                    "signer": doc.get("signer"),
                    "recipients": doc.get("recipients"),
                }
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
                extraction = await extract_document_sections(
                    file_bytes,
                    doc["original_filename"],
                    doc["mime_type"],
                    bool(doc.get("needs_ocr")),
                    pdf_dpi=ocr_pdf_dpi,
                )
                sections = extraction.sections
                ocr_used = extraction.ocr_used
                if not sections:
                    raise ValueError(
                        "Không trích xuất được nội dung văn bản (kể cả sau khi kiểm tra OCR tự động). Hãy kiểm tra chất lượng tệp hoặc dùng nút Xử lý lại (ép OCR)."
                    )
                source_label = "Tải lên trực tiếp (OCR)" if ocr_used else "Tải lên trực tiếp"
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
                    ollama_model=settings.ollama_llm_model,
                    timeout_seconds=min(60.0, float(settings.ollama_timeout_seconds)),
                )
                if _should_replace_title(
                    doc["title"], doc["original_filename"], extracted_meta.get("title")
                ):
                    resolved_title = extracted_meta["title"]
                resolved_type = extracted_meta.get("document_type") or "Khác"
                meta_source = extracted_meta
                code_note = f", mã {extracted_meta['document_code']}" if extracted_meta.get("document_code") else ""
                method_note = f"AI ({settings.ollama_llm_model})" if used_llm else "quy tắc tiếng Việt"
                logs.append(
                    {
                        "stage": "METADATA",
                        "status": "COMPLETED",
                        "message": f"Đã tự động phân loại “{resolved_type}”{code_note} và tạo tóm tắt bằng {method_note}.",
                    }
                )

            # 4. Semantic chunking (include metadata & summary section for Qdrant recall)
            meta_section = _build_metadata_section(resolved_title, resolved_type, meta_source)
            chunk_sections = [meta_section, *sections] if meta_section else sections
            chunks = build_chunks_from_sections(
                chunk_sections,
                max_chars=chunk_max_chars,
                overlap_chars=chunk_overlap_chars,
            )
            if not chunks:
                raise ValueError("Không tạo được đoạn văn bản (chunks) hợp lệ để lập chỉ mục.")
            logs.append(
                {
                    "stage": "CHUNKING",
                    "status": "COMPLETED",
                    "message": (
                        f"Đã chia thành {len(chunks)} đoạn ngữ nghĩa "
                        f"(tối đa {chunk_max_chars} ký tự, gối đầu {chunk_overlap_chars} ký tự)."
                    ),
                }
            )

            # 5. Generate embeddings via embedding-service
            embed_resp = await _request_with_retry(
                client,
                "POST",
                f"{settings.embedding_service_url.rstrip('/')}/internal/embed",
                headers=headers,
                json={
                    "texts": [c["content"] for c in chunks],
                    "input_type": "document",
                },
            )
            vectors = embed_resp.json()["embeddings"]
            if len(vectors) != len(chunks):
                raise RuntimeError("Số lượng vector embedding không khớp với số lượng chunks.")
            logs.append(
                {
                    "stage": "EMBEDDING",
                    "status": "COMPLETED",
                    "message": f"Đã tạo {len(vectors)} vector embedding.",
                }
            )

            # 6. Index into Qdrant via retrieval-service
            index_chunks = [
                {
                    "section_id": chunk.get("section_id"),
                    "chunk_index": chunk["chunk_index"],
                    "location": chunk["location"],
                    "heading": chunk["heading"],
                    "content": chunk["content"],
                    "vector": vec,
                }
                for chunk, vec in zip(chunks, vectors)
            ]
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
                    "chunks": index_chunks,
                },
            )
            logs.append(
                {
                    "stage": "INDEXING",
                    "status": "COMPLETED",
                    "message": f"Đã lưu {len(index_chunks)} vector vào Qdrant (scope: {doc['access_scope']}).",
                }
            )

            # 7. Persist INDEXED status, extracted metadata & sections
            payload: dict = {
                "status": "INDEXED",
                "error_message": None,
                "logs": logs,
            }
            if mode == "full":
                payload["ocr_used"] = ocr_used
                payload["source"] = source_label
                payload["sections"] = sections
                if extracted_meta is not None:
                    payload.update(
                        {
                            "title": resolved_title,
                            "document_type": resolved_type,
                            "category": resolved_type,
                            "document_code": extracted_meta.get("document_code"),
                            "summary": extracted_meta.get("summary"),
                            "issuing_body": extracted_meta.get("issuing_body"),
                            "issued_date": extracted_meta.get("issued_date"),
                            "effective_from": extracted_meta.get("effective_from"),
                            "effective_to": extracted_meta.get("effective_to"),
                            "validity_note": extracted_meta.get("validity_note"),
                            "signer": extracted_meta.get("signer"),
                            "recipients": extracted_meta.get("recipients"),
                        }
                    )

            await _request_with_retry(
                client,
                "PUT",
                f"{doc_url}/internal/documents/{document_id}/processing-result",
                headers=headers,
                json=payload,
            )
            logger.info("Document %s processed and INDEXED (%d chunks)", document_id, len(index_chunks))

        except Exception as exc:
            err_msg = str(exc)[:500]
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
