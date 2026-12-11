import asyncio
import logging
import httpx

from app.core.config import get_settings
from app.services.chunker import build_chunks_from_sections
from app.services.extractor import extract_document_sections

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

                # 3. Extract text (+ automatic per-page OCR detection)
                extraction = await extract_document_sections(
                    file_bytes,
                    doc["original_filename"],
                    doc["mime_type"],
                    bool(doc.get("needs_ocr")),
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

            # 4. Semantic chunking
            chunks = build_chunks_from_sections(
                sections,
                max_chars=settings.chunk_max_chars,
                overlap_chars=settings.chunk_overlap_chars,
            )
            if not chunks:
                raise ValueError("Không tạo được đoạn văn bản (chunks) hợp lệ để lập chỉ mục.")
            logs.append(
                {
                    "stage": "CHUNKING",
                    "status": "COMPLETED",
                    "message": f"Đã chia thành {len(chunks)} đoạn ngữ nghĩa.",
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
                    "title": doc["title"],
                    "category": doc["category"],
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

            # 7. Persist INDEXED status & extracted sections
            payload: dict = {
                "status": "INDEXED",
                "error_message": None,
                "logs": logs,
            }
            if mode == "full":
                payload["ocr_used"] = ocr_used
                payload["source"] = source_label
                payload["sections"] = sections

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
