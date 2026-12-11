import asyncio
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
import re
from docx import Document as DocxDocument
import httpx
from openpyxl import load_workbook
from pypdf import PdfReader

from app.core.config import get_settings
from app.services.chunker import clean_text

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_CID_PATTERN = re.compile(r"\(cid:\d+\)")


@dataclass
class ExtractionResult:
    sections: list[dict]
    ocr_used: bool
    ocr_pages: list[int] = field(default_factory=list)
    total_pages: int = 1
    summary: str = ""


def _looks_garbled_text(text: str) -> bool:
    if not text:
        return False
    if len(_CID_PATTERN.findall(text)) >= 2:
        return True
    if text.count("\ufffd") >= 2:
        return True
    non_space = [ch for ch in text if not ch.isspace()]
    if not non_space:
        return False
    pua_or_ctrl = sum(
        1
        for ch in non_space
        if (0xE000 <= ord(ch) <= 0xF8FF) or ord(ch) < 32 or (0x7F <= ord(ch) <= 0x9F)
    )
    if pua_or_ctrl / len(non_space) >= 0.10:
        return True
    if len(non_space) >= 20:
        alnum_ratio = sum(1 for ch in non_space if ch.isalnum()) / len(non_space)
        if alnum_ratio < 0.35:
            return True
    return False


def _page_has_images(page) -> bool:
    try:
        return len(page.images) > 0
    except Exception:
        return False


def _page_needs_ocr(cleaned_text: str, has_images: bool) -> bool:
    if len(cleaned_text) < 50:
        return True
    if has_images and len(cleaned_text) < 200:
        return True
    return _looks_garbled_text(cleaned_text)


def _inspect_pdf_pages(file_bytes: bytes) -> list[tuple[int, str, bool]]:
    reader = PdfReader(BytesIO(file_bytes))
    pages: list[tuple[int, str, bool]] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = clean_text(page.extract_text() or "")
        pages.append((idx, text, _page_has_images(page)))
    return pages


async def _call_ocr_service(
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    page_numbers: list[int] | None = None,
) -> list[dict]:
    settings = get_settings()
    data = {"pages": ",".join(str(p) for p in page_numbers)} if page_numbers else None
    async with httpx.AsyncClient(timeout=180.0) as client:
        resp = await client.post(
            f"{settings.ocr_service_url.rstrip('/')}/internal/ocr/extract",
            headers={"X-Internal-Token": settings.internal_service_token},
            files={"file": (filename, file_bytes, mime_type or "application/octet-stream")},
            data=data,
        )
        resp.raise_for_status()
        payload = resp.json()
        return payload.get("pages") or []


def _split_heading_and_body(page_text: str, page_num: int) -> list[dict]:
    cleaned = clean_text(page_text)
    if not cleaned:
        return []

    blocks = [b.strip() for b in re.split(r"\n(?=#{1,3}\s|Mục\s+\d+|Điều\s+\d+|\d+\.\s+[A-ZÀ-Ỹ])", cleaned) if b.strip()]
    if not blocks:
        blocks = [cleaned]

    sections: list[dict] = []
    for idx, block in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if len(lines) >= 2 and len(lines[0]) <= 110:
            heading = lines[0].lstrip("# ").strip()
            body = "\n".join(lines[1:]).strip()
        else:
            heading = f"Nội dung trang {page_num} (Mục {idx})"
            body = block

        if body:
            sections.append(
                {
                    "location": f"Trang {page_num} · Mục {idx}",
                    "heading": heading,
                    "content": body,
                }
            )
    return sections


def _extract_txt(file_bytes: bytes) -> list[dict]:
    try:
        raw = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raw = file_bytes.decode("latin-1", errors="replace")

    cleaned = clean_text(raw)
    if not cleaned:
        return []

    blocks = [b.strip() for b in re.split(r"\n(?=#{1,3}\s|Mục\s+\d+|Điều\s+\d+|\d+\.\s+)", cleaned) if b.strip()]
    if len(blocks) == 1:
        blocks = [p.strip() for p in cleaned.split("\n\n") if p.strip()]

    sections: list[dict] = []
    for idx, block in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if len(lines) >= 2 and len(lines[0]) <= 110:
            heading = lines[0].lstrip("# ").strip()
            body = "\n".join(lines[1:]).strip()
        else:
            heading = f"Mục nội dung {idx}"
            body = block
        if body:
            sections.append(
                {
                    "location": f"Trang 1 · Mục {idx}",
                    "heading": heading,
                    "content": body,
                }
            )
    return sections


def _extract_docx(file_bytes: bytes) -> list[dict]:
    doc = DocxDocument(BytesIO(file_bytes))
    sections: list[dict] = []
    current_heading = "Nội dung tài liệu"
    current_lines: list[str] = []
    sec_idx = 1

    def flush():
        nonlocal sec_idx, current_lines
        body = clean_text("\n".join(current_lines))
        if body:
            sections.append(
                {
                    "location": f"Mục {sec_idx}",
                    "heading": current_heading,
                    "content": body,
                }
            )
            sec_idx += 1
        current_lines = []

    for para in doc.paragraphs:
        text = clean_text(para.text)
        if not text:
            continue
        style_name = (para.style.name if para.style else "") or ""
        if style_name.lower().startswith("heading"):
            flush()
            current_heading = text
        else:
            current_lines.append(text)

    for table in doc.tables:
        table_lines = []
        for row in table.rows:
            cells = [clean_text(cell.text) for cell in row.cells]
            if any(cells):
                table_lines.append(" | ".join(cells))
        if table_lines:
            current_lines.append("\n".join(table_lines))

    flush()
    return sections


def _extract_xlsx(file_bytes: bytes) -> list[dict]:
    wb = load_workbook(BytesIO(file_bytes), data_only=True, read_only=True)
    sections: list[dict] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_text: list[str] = []
            headers: list[str] = []
            for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                values = [clean_text(str(cell)) if cell is not None else "" for cell in row]
                if not any(values):
                    continue
                if row_idx == 1:
                    headers = values
                    rows_text.append("Cột dữ liệu: " + " | ".join(v for v in values if v))
                else:
                    if headers and len(headers) == len(values):
                        pairs = [
                            f"{headers[i] or f'Cột {i + 1}'}: {values[i]}"
                            for i in range(len(values))
                            if values[i]
                        ]
                        rows_text.append(" ; ".join(pairs))
                    else:
                        rows_text.append(" | ".join(v for v in values if v))

            if rows_text:
                sections.append(
                    {
                        "location": f"Trang tính {sheet_name}",
                        "heading": f"Bảng dữ liệu — {sheet_name}",
                        "content": "\n".join(rows_text),
                    }
                )
    finally:
        wb.close()
    return sections


async def extract_document_sections(
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    needs_ocr: bool,
) -> ExtractionResult:
    ext = Path(filename or "").suffix.lower()

    if ext in IMAGE_EXTENSIONS:
        ocr_pages = await _call_ocr_service(file_bytes, filename, mime_type)
        sections: list[dict] = []
        page_nums: list[int] = []
        for p in ocr_pages:
            page_num = int(p.get("page_number", 1))
            page_nums.append(page_num)
            sections.extend(_split_heading_and_body(p.get("text", ""), page_num))
        return ExtractionResult(
            sections=sections,
            ocr_used=True,
            ocr_pages=page_nums or [1],
            total_pages=len(ocr_pages) or 1,
            summary=f"Tệp hình ảnh: tự động nhận dạng OCR và trích xuất {len(sections)} mục nội dung.",
        )

    if ext == ".txt":
        sections = await asyncio.to_thread(_extract_txt, file_bytes)
        return ExtractionResult(
            sections=sections,
            ocr_used=False,
            total_pages=1,
            summary=f"Đã trích xuất {len(sections)} mục nội dung từ tệp văn bản (.txt).",
        )

    if ext == ".docx":
        sections = await asyncio.to_thread(_extract_docx, file_bytes)
        return ExtractionResult(
            sections=sections,
            ocr_used=False,
            total_pages=1,
            summary=f"Đã trích xuất {len(sections)} mục nội dung từ tệp Word (.docx).",
        )

    if ext == ".xlsx":
        sections = await asyncio.to_thread(_extract_xlsx, file_bytes)
        return ExtractionResult(
            sections=sections,
            ocr_used=False,
            total_pages=1,
            summary=f"Đã trích xuất {len(sections)} trang tính từ tệp Excel (.xlsx).",
        )

    if ext == ".pdf":
        inspected = await asyncio.to_thread(_inspect_pdf_pages, file_bytes)
        total_pages = len(inspected)
        if total_pages == 0:
            return ExtractionResult(
                sections=[],
                ocr_used=False,
                ocr_pages=[],
                total_pages=0,
                summary="Tệp PDF không có trang nào để trích xuất.",
            )

        if needs_ocr:
            all_pages = [p for p, _, _ in inspected]
            ocr_pages_data = await _call_ocr_service(
                file_bytes,
                filename,
                "application/pdf",
                page_numbers=all_pages,
            )
            sections = []
            for p in ocr_pages_data:
                sections.extend(_split_heading_and_body(p.get("text", ""), int(p.get("page_number", 1))))
            return ExtractionResult(
                sections=sections,
                ocr_used=True,
                ocr_pages=all_pages,
                total_pages=total_pages,
                summary=f"Đã ép chạy OCR toàn bộ {total_pages}/{total_pages} trang PDF ({len(sections)} mục nội dung).",
            )

        pages_to_ocr = [idx for idx, text, has_img in inspected if _page_needs_ocr(text, has_img)]
        if pages_to_ocr:
            ocr_pages_data = await _call_ocr_service(
                file_bytes,
                filename,
                "application/pdf",
                page_numbers=pages_to_ocr,
            )
            ocr_text_by_page = {
                int(p.get("page_number", 0)): p.get("text", "") for p in ocr_pages_data
            }
            ocr_set = set(pages_to_ocr)
            sections = []
            for idx, pypdf_text, _ in inspected:
                page_text = ocr_text_by_page.get(idx, "") if idx in ocr_set else pypdf_text
                sections.extend(_split_heading_and_body(page_text, idx))

            pages_label = ", ".join(str(p) for p in pages_to_ocr)
            if len(pages_to_ocr) == total_pages:
                summary = (
                    f"Tự động phát hiện toàn bộ {total_pages}/{total_pages} trang PDF là bản scan/thiếu chữ "
                    f"và đã chạy OCR ({len(sections)} mục nội dung)."
                )
            else:
                summary = (
                    f"Tự động phát hiện {len(pages_to_ocr)}/{total_pages} trang PDF cần OCR "
                    f"(trang {pages_label}); các trang còn lại đọc trực tiếp lớp văn bản."
                )
            return ExtractionResult(
                sections=sections,
                ocr_used=True,
                ocr_pages=pages_to_ocr,
                total_pages=total_pages,
                summary=summary,
            )

        sections = []
        for idx, page_text, _ in inspected:
            sections.extend(_split_heading_and_body(page_text, idx))
        return ExtractionResult(
            sections=sections,
            ocr_used=False,
            ocr_pages=[],
            total_pages=total_pages,
            summary=f"Tự động kiểm tra {total_pages}/{total_pages} trang PDF có lớp văn bản chuẩn (không cần OCR).",
        )

    raise ValueError(f"Định dạng tài liệu không được hỗ trợ xử lý: {ext or filename}")
