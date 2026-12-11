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


async def _call_ocr_service(file_bytes: bytes, filename: str, mime_type: str) -> list[dict]:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{settings.ocr_service_url.rstrip('/')}/internal/ocr/extract",
            headers={"X-Internal-Token": settings.internal_service_token},
            files={"file": (filename, file_bytes, mime_type or "application/octet-stream")},
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("pages") or []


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
) -> tuple[list[dict], bool]:
    ext = Path(filename or "").suffix.lower()

    if ext in IMAGE_EXTENSIONS:
        ocr_pages = await _call_ocr_service(file_bytes, filename, mime_type)
        sections: list[dict] = []
        for p in ocr_pages:
            sections.extend(_split_heading_and_body(p.get("text", ""), p.get("page_number", 1)))
        return sections, True

    if ext == ".txt":
        return _extract_txt(file_bytes), False

    if ext == ".docx":
        return _extract_docx(file_bytes), False

    if ext == ".xlsx":
        return _extract_xlsx(file_bytes), False

    if ext == ".pdf":
        reader = PdfReader(BytesIO(file_bytes))
        page_texts = [clean_text(page.extract_text() or "") for page in reader.pages]
        total_chars = sum(len(t) for t in page_texts)
        avg_chars = (total_chars / len(page_texts)) if page_texts else 0

        # Conditional OCR: only call ocr-service when requested or PDF lacks a text layer
        if needs_ocr or (len(page_texts) > 0 and avg_chars < 30):
            ocr_pages = await _call_ocr_service(file_bytes, filename, "application/pdf")
            sections = []
            for p in ocr_pages:
                sections.extend(_split_heading_and_body(p.get("text", ""), p.get("page_number", 1)))
            return sections, True

        sections = []
        for idx, page_text in enumerate(page_texts, start=1):
            sections.extend(_split_heading_and_body(page_text, idx))
        return sections, False

    raise ValueError(f"Định dạng tài liệu không được hỗ trợ xử lý: {ext or filename}")
