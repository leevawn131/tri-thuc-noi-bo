import asyncio
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
import re
from docx import Document as DocxDocument
import httpx
from openpyxl import load_workbook
from pypdf import PageObject, PdfReader
from pypdf.generic import NameObject

from app.core.config import get_settings
from app.services.chunker import clean_text, compute_content_hash
from app.services.structure_analyzer import (
    detect_repeated_margin_lines,
    split_page_into_structured_sections,
)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_CID_PATTERN = re.compile(r"\(cid:\d+\)")


@dataclass
class ExtractionResult:
    sections: list[dict]
    ocr_used: bool
    ocr_pages: list[int] = field(default_factory=list)
    total_pages: int = 1
    summary: str = ""
    header_ocr_text: str = ""


def _header_has_missing_code(page1_text: str) -> bool:
    head = (page1_text or "")[:900]
    return bool(head and re.search(r"S[ốôo]\s*:\s*/", head, flags=re.IGNORECASE))


def _header_has_blank_date(page1_text: str) -> bool:
    head = (page1_text or "")[:900]
    return bool(head and re.search(r"ng[àa]y\s+th[áa]ng\s+n[ăa]m", head, flags=re.IGNORECASE))


def _header_has_missing_stamped_fields(page1_text: str) -> bool:
    return _header_has_missing_code(page1_text) or _header_has_blank_date(page1_text)


def _extract_form_xobject_text(form_xobj, page_w: float, page_h: float) -> str:
    try:
        stream = form_xobj
        if not hasattr(stream, "get_data") and hasattr(stream, "values"):
            for candidate in stream.values():
                cand_obj = candidate.get_object() if hasattr(candidate, "get_object") else candidate
                if hasattr(cand_obj, "get_data"):
                    stream = cand_obj
                    break
        if not hasattr(stream, "get_data"):
            return ""
        temp = PageObject.create_blank_page(width=page_w, height=page_h)
        temp[NameObject("/Contents")] = stream
        if "/Resources" in stream:
            temp[NameObject("/Resources")] = stream["/Resources"]
        return clean_text(temp.extract_text() or "")
    except Exception:
        return ""


def _extract_pdf_header_annotations(file_bytes: bytes, page1_text: str) -> str:
    try:
        reader = PdfReader(BytesIO(file_bytes))
        if not reader.pages:
            return ""
        page = reader.pages[0]
        annots = page.get("/Annots") or []
        if not annots:
            return ""

        mediabox = page.mediabox
        x_min = float(mediabox.left)
        y_min = float(mediabox.bottom)
        page_w = max(1.0, float(mediabox.right) - x_min)
        page_h = max(1.0, float(mediabox.top) - y_min)

        left_items: list[tuple[float, float, str]] = []
        right_items: list[tuple[float, float, str]] = []
        for raw_annot in annots:
            obj = raw_annot.get_object() if hasattr(raw_annot, "get_object") else raw_annot
            if not hasattr(obj, "get"):
                continue
            rect = obj.get("/Rect")
            if not rect or len(rect) < 4:
                continue
            rx0, ry0, rx1, ry1 = float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])
            y_top_rel = (max(ry0, ry1) - y_min) / page_h
            if y_top_rel < 0.65:
                continue

            text = ""
            ap = obj.get("/AP")
            if ap is not None:
                ap_obj = ap.get_object() if hasattr(ap, "get_object") else ap
                if hasattr(ap_obj, "get") and "/N" in ap_obj:
                    n_ref = ap_obj["/N"]
                    n_obj = n_ref.get_object() if hasattr(n_ref, "get_object") else n_ref
                    text = _extract_form_xobject_text(n_obj, page_w, page_h)
            if not text:
                for key in ("/Contents", "/V"):
                    val = obj.get(key)
                    val_obj = val.get_object() if hasattr(val, "get_object") else val
                    if isinstance(val_obj, str):
                        candidate = clean_text(val_obj)
                        if candidate:
                            text = candidate
                            break
            if not text or len(text) > 120:
                continue

            x_center = (rx0 + rx1) / 2.0
            y_center = (ry0 + ry1) / 2.0
            x_center_rel = (x_center - x_min) / page_w
            sort_key = (-round(y_center / 15.0), x_center, text)
            if x_center_rel < 0.50:
                left_items.append(sort_key)
            else:
                right_items.append(sort_key)

        if not left_items and not right_items:
            return ""

        left_items.sort()
        right_items.sort()
        left_tokens = [t for _, _, t in left_items]
        right_tokens = [t for _, _, t in right_items]

        head = (page1_text or "")[:1000]
        lines_out: list[str] = []

        left_joined = " ".join(left_tokens).strip()
        m_full_code = re.search(
            r"([0-9]{1,5}(?:[A-Za-z0-9._-]*)?\s*/\s*[A-ZĐÂĂÊÔƠƯ][A-ZĐÂĂÊÔƠƯ0-9._-]*(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9._-]+)*)",
            left_joined,
        )
        if m_full_code:
            lines_out.append(f"Số: {re.sub(r'\s+', '', m_full_code.group(1))}")
        else:
            m_suffix = re.search(
                r"S[ốôo]\s*:\s*/([A-ZĐÂĂÊÔƠƯ0-9._-]+(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9._-]+)*)",
                head,
                flags=re.IGNORECASE,
            )
            if m_suffix and left_tokens:
                suffix_clean = re.sub(r"\s+", "", m_suffix.group(1))
                for tok in left_tokens:
                    m_num = re.fullmatch(r"(?:S[ốôo]\s*[:.]?\s*)?([0-9]{1,5}(?:[A-Za-z0-9._-]*)?)", tok.strip())
                    if m_num:
                        lines_out.append(f"Số: {m_num.group(1)}/{suffix_clean}")
                        break

        right_joined = " ".join(right_tokens).strip()
        if right_joined and (
            re.search(r"ng[àa]y\s+\d{1,2}\s+th[áa]ng\s+\d{1,2}\s+n[ăa]m\s+\d{4}", right_joined, flags=re.IGNORECASE)
            or re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{4}", right_joined)
        ):
            lines_out.append(right_joined)
        elif right_tokens:
            right_nums = [int(t) for t in right_tokens if t.strip().isdigit()]
            m_year = re.search(r"ng[àa]y\s+th[áa]ng\s+n[ăa]m\s*(\d{4})", head, flags=re.IGNORECASE)
            m_dm = re.search(r"ng[àa]y\s+th[áa]ng\s+(\d{1,2})\s*n[ăa]m\s*(\d{4})", head, flags=re.IGNORECASE)
            if m_year and len(right_nums) >= 2 and 1 <= right_nums[0] <= 31 and 1 <= right_nums[1] <= 12:
                lines_out.append(f"ngày {right_nums[0]:02d} tháng {right_nums[1]:02d} năm {int(m_year.group(1))}")
            elif m_dm and len(right_nums) >= 1 and 1 <= right_nums[0] <= 31:
                lines_out.append(
                    f"ngày {right_nums[0]:02d} tháng {int(m_dm.group(1)):02d} năm {int(m_dm.group(2))}"
                )
            elif (
                re.search(r"ng[àa]y\s+th[áa]ng\s+n[ăa]m(?!\s*\d{4})", head, flags=re.IGNORECASE)
                and len(right_nums) >= 3
                and 1 <= right_nums[0] <= 31
                and 1 <= right_nums[1] <= 12
                and 1900 <= right_nums[2] <= 2100
            ):
                lines_out.append(f"ngày {right_nums[0]:02d} tháng {right_nums[1]:02d} năm {right_nums[2]}")

        return "\n".join(lines_out)
    except Exception:
        return ""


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
    pdf_dpi: int | None = None,
    region: str | None = None,
) -> list[dict]:
    settings = get_settings()
    form_data: dict[str, str] = {}
    if page_numbers:
        form_data["pages"] = ",".join(str(p) for p in page_numbers)
    if pdf_dpi is not None:
        form_data["dpi"] = str(int(pdf_dpi))
    if region is not None:
        form_data["region"] = region
    async with httpx.AsyncClient(timeout=360.0) as client:
        resp = await client.post(
            f"{settings.ocr_service_url.rstrip('/')}/internal/ocr/extract",
            headers={"X-Internal-Token": settings.internal_service_token},
            files={"file": (filename, file_bytes, mime_type or "application/octet-stream")},
            data=form_data or None,
        )
        resp.raise_for_status()
        payload = resp.json()
        return payload.get("pages") or []


async def _extract_stamped_header_text(
    file_bytes: bytes,
    filename: str,
    page1_text: str,
    ocr_extra: dict,
) -> str:
    annot_text = await asyncio.to_thread(_extract_pdf_header_annotations, file_bytes, page1_text)
    missing_code = _header_has_missing_code(page1_text)
    missing_date = _header_has_blank_date(page1_text)

    code_resolved = (not missing_code) or bool(
        re.search(r"S[ốôo]\s*:\s*[0-9]{1,5}[A-Za-z0-9._-]*/[A-ZĐÂĂÊÔƠƯ0-9._-]+", annot_text, flags=re.IGNORECASE)
    )
    date_resolved = (not missing_date) or bool(
        re.search(
            r"(?:ng[àa]y\s+\d{1,2}\s+th[áa]ng\s+\d{1,2}\s+n[ăa]m\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{4})",
            annot_text,
            flags=re.IGNORECASE,
        )
    )
    if code_resolved and date_resolved:
        return annot_text.strip()

    ocr_hdr_text = ""
    try:
        hdr_pages = await _call_ocr_service(
            file_bytes,
            filename,
            "application/pdf",
            page_numbers=[1],
            region="header",
            **ocr_extra,
        )
        ocr_hdr_text = ((hdr_pages[0].get("text", "") if hdr_pages else "") or "").strip()
    except Exception:
        ocr_hdr_text = ""

    parts = [part for part in (annot_text.strip(), ocr_hdr_text) if part]
    return "\n".join(parts)


def _split_heading_and_body(
    page_text: str,
    page_num: int,
    *,
    source_kind: str = "EXTRACTED_TEXT",
    repeated_margins: set[str] | None = None,
    active_article_heading: str | None = None,
    starting_section_idx: int = 1,
) -> list[dict]:
    sections, _ = split_page_into_structured_sections(
        page_text,
        page_num,
        source_kind=source_kind,
        repeated_margins=repeated_margins,
        active_article_heading=active_article_heading,
        starting_section_idx=starting_section_idx,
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
                    "source_kind": "EXTRACTED_TEXT",
                    "page_number": 1,
                    "content_hash": compute_content_hash(f"{heading}\n{body}"),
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
                    "source_kind": "EXTRACTED_TEXT",
                    "content_hash": compute_content_hash(f"{current_heading}\n{body}"),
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

    for t_idx, table in enumerate(doc.tables, start=1):
        table_lines = []
        headers: list[str] = []
        for r_idx, row in enumerate(table.rows, start=1):
            cells = [clean_text(cell.text) for cell in row.cells]
            if not any(cells):
                continue
            if not headers and len([c for c in cells if c]) >= 2:
                headers = cells
                table_lines.append("Cột dữ liệu: " + " | ".join(cells))
            else:
                table_lines.append(f"[Dòng {r_idx}] " + " | ".join(cells))
        if table_lines:
            flush()
            table_body = "\n".join(table_lines)
            t_heading = f"Bảng dữ liệu {t_idx}"
            sections.append(
                {
                    "location": f"Bảng {t_idx} · Dòng 1–{len(table.rows)}",
                    "heading": t_heading,
                    "display_heading": t_heading,
                    "content": table_body,
                    "source_kind": "TABLE_ROW",
                    "page_number": 1,
                    "row_start": 1,
                    "row_end": len(table.rows),
                    "content_hash": compute_content_hash(f"{t_heading}\n{table_body}"),
                }
            )
            sec_idx += 1

    flush()
    return sections


def _extract_xlsx(file_bytes: bytes, *, rows_per_section: int = 15) -> list[dict]:
    wb = load_workbook(BytesIO(file_bytes), data_only=True, read_only=True)
    sections: list[dict] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            headers: list[str] = []
            header_line = ""
            data_rows: list[tuple[int, str]] = []
            for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                values = [clean_text(str(cell)) if cell is not None else "" for cell in row]
                if not any(values):
                    continue
                if row_idx == 1 or (not headers and len([v for v in values if v]) >= 2):
                    if not headers:
                        headers = values
                        header_line = "Cột dữ liệu: " + " | ".join(v for v in values if v)
                        continue
                if headers:
                    max_cols = max(len(headers), len(values))
                    pairs = []
                    for i in range(max_cols):
                        val = values[i] if i < len(values) else ""
                        if not val:
                            continue
                        col_name = headers[i] if i < len(headers) and headers[i] else f"Cột {i + 1}"
                        pairs.append(f"{col_name}: {val}")
                    row_text = f"[Dòng {row_idx}] " + " ; ".join(pairs)
                else:
                    row_text = f"[Dòng {row_idx}] " + " | ".join(v for v in values if v)
                data_rows.append((row_idx, row_text))

            if not data_rows:
                if header_line:
                    sections.append(
                        {
                            "location": f"Trang tính {sheet_name} · Dòng 1",
                            "heading": f"Bảng dữ liệu — {sheet_name}",
                            "content": header_line,
                            "source_kind": "TABLE_ROW",
                            "sheet_name": sheet_name,
                            "row_start": 1,
                            "row_end": 1,
                            "content_hash": compute_content_hash(header_line),
                        }
                    )
                continue

            for start in range(0, len(data_rows), max(1, rows_per_section)):
                batch = data_rows[start : start + max(1, rows_per_section)]
                r_start = batch[0][0]
                r_end = batch[-1][0]
                lines = [header_line, *(txt for _, txt in batch)] if header_line else [txt for _, txt in batch]
                body = "\n".join(lines)
                loc = (
                    f"Trang tính {sheet_name} · Dòng {r_start}–{r_end}"
                    if r_start != r_end
                    else f"Trang tính {sheet_name} · Dòng {r_start}"
                )
                heading = f"Bảng dữ liệu — {sheet_name} (Dòng {r_start}–{r_end})" if r_start != r_end else f"Bảng dữ liệu — {sheet_name} (Dòng {r_start})"
                sections.append(
                    {
                        "location": loc,
                        "heading": heading,
                        "content": body,
                        "source_kind": "TABLE_ROW",
                        "sheet_name": sheet_name,
                        "row_start": r_start,
                        "row_end": r_end,
                        "content_hash": compute_content_hash(f"{heading}\n{body}"),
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
    pdf_dpi: int | None = None,
    target_ocr_pages: list[int] | None = None,
) -> ExtractionResult:
    ext = Path(filename or "").suffix.lower()
    ocr_extra = {"pdf_dpi": pdf_dpi} if pdf_dpi is not None else {}

    if target_ocr_pages is not None and len(target_ocr_pages) > 0 and ext != ".pdf":
        raise ValueError(
            f"Định dạng tệp '{ext or filename}' không hỗ trợ OCR chọn lọc theo trang; cần người quản lý duyệt phương án khác."
        )

    if ext in IMAGE_EXTENSIONS:
        ocr_pages = await _call_ocr_service(file_bytes, filename, mime_type, **ocr_extra)
        sections: list[dict] = []
        page_nums: list[int] = []
        header_ocr_chunks: list[str] = []
        for p in ocr_pages:
            page_num = int(p.get("page_number", 1))
            page_nums.append(page_num)
            if page_num == 1:
                header_ocr_chunks.append(p.get("text", ""))
            sections.extend(_split_heading_and_body(p.get("text", ""), page_num, source_kind="OCR_TEXT"))
        return ExtractionResult(
            sections=sections,
            ocr_used=True,
            ocr_pages=page_nums or [1],
            total_pages=len(ocr_pages) or 1,
            summary=f"Tệp hình ảnh: tự động nhận dạng OCR và trích xuất {len(sections)} mục nội dung.",
            header_ocr_text="\n".join(header_ocr_chunks).strip(),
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

        if target_ocr_pages:
            valid_targets = sorted({int(p) for p in target_ocr_pages if 1 <= int(p) <= total_pages})
            invalid_targets = sorted({int(p) for p in target_ocr_pages if not (1 <= int(p) <= total_pages)})
            if invalid_targets or not valid_targets:
                raise ValueError(
                    f"Danh sách trang OCR không hợp lệ ({target_ocr_pages}); PDF chỉ có {total_pages} trang."
                )
            ocr_pages_data = await _call_ocr_service(
                file_bytes,
                filename,
                "application/pdf",
                page_numbers=valid_targets,
                **ocr_extra,
            )
            ocr_text_by_page = {
                int(p.get("page_number", 0)): p.get("text", "") for p in ocr_pages_data
            }
            repeated_margins = detect_repeated_margin_lines(inspected)
            sections = []
            header_ocr_text = ocr_text_by_page.get(1, "")
            active_art: str | None = None
            for p_num in valid_targets:
                p_secs, active_art = split_page_into_structured_sections(
                    ocr_text_by_page.get(p_num, ""),
                    p_num,
                    source_kind="OCR_TEXT",
                    repeated_margins=repeated_margins,
                    active_article_heading=active_art,
                )
                sections.extend(p_secs)
            pages_label = ", ".join(str(p) for p in valid_targets)
            return ExtractionResult(
                sections=sections,
                ocr_used=True,
                ocr_pages=valid_targets,
                total_pages=total_pages,
                summary=f"Đã chạy OCR chọn lọc đúng {len(valid_targets)}/{total_pages} trang PDF (trang {pages_label}).",
                header_ocr_text=header_ocr_text.strip(),
            )

        repeated_margins = detect_repeated_margin_lines(inspected)

        if needs_ocr:
            all_pages = [p for p, _, _ in inspected]
            ocr_pages_data = await _call_ocr_service(
                file_bytes,
                filename,
                "application/pdf",
                page_numbers=all_pages,
                **ocr_extra,
            )
            sections = []
            header_ocr_text = ""
            active_art = None
            for p in ocr_pages_data:
                p_num = int(p.get("page_number", 1))
                if p_num == 1 and not header_ocr_text:
                    header_ocr_text = p.get("text", "") or ""
                p_secs, active_art = split_page_into_structured_sections(
                    p.get("text", ""),
                    p_num,
                    source_kind="OCR_TEXT",
                    repeated_margins=repeated_margins,
                    active_article_heading=active_art,
                )
                sections.extend(p_secs)
            return ExtractionResult(
                sections=sections,
                ocr_used=True,
                ocr_pages=all_pages,
                total_pages=total_pages,
                summary=f"Đã ép chạy OCR toàn bộ {total_pages}/{total_pages} trang PDF ({len(sections)} mục nội dung).",
                header_ocr_text=header_ocr_text.strip(),
            )

        pages_to_ocr = [idx for idx, text, has_img in inspected if _page_needs_ocr(text, has_img)]
        if pages_to_ocr:
            ocr_pages_data = await _call_ocr_service(
                file_bytes,
                filename,
                "application/pdf",
                page_numbers=pages_to_ocr,
                **ocr_extra,
            )
            ocr_text_by_page = {
                int(p.get("page_number", 0)): p.get("text", "") for p in ocr_pages_data
            }
            ocr_set = set(pages_to_ocr)
            sections = []
            active_art = None
            for idx, pypdf_text, _ in inspected:
                page_text = ocr_text_by_page.get(idx, "") if idx in ocr_set else pypdf_text
                page_kind = "OCR_TEXT" if idx in ocr_set else "EXTRACTED_TEXT"
                p_secs, active_art = split_page_into_structured_sections(
                    page_text,
                    idx,
                    source_kind=page_kind,
                    repeated_margins=repeated_margins,
                    active_article_heading=active_art,
                )
                sections.extend(p_secs)

            header_ocr_text = ocr_text_by_page.get(1, "")
            if 1 not in ocr_set and _header_has_missing_stamped_fields(inspected[0][1]):
                header_ocr_text = await _extract_stamped_header_text(
                    file_bytes, filename, inspected[0][1], ocr_extra
                )
            elif 1 in ocr_set and _header_has_missing_stamped_fields(inspected[0][1]):
                annot_text = await asyncio.to_thread(
                    _extract_pdf_header_annotations, file_bytes, inspected[0][1]
                )
                if annot_text:
                    header_ocr_text = "\n".join(
                        part for part in (annot_text.strip(), header_ocr_text.strip()) if part
                    )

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
                header_ocr_text=header_ocr_text.strip(),
            )

        header_ocr_text = ""
        if _header_has_missing_stamped_fields(inspected[0][1]):
            header_ocr_text = await _extract_stamped_header_text(
                file_bytes, filename, inspected[0][1], ocr_extra
            )

        sections = []
        active_art = None
        for idx, page_text, _ in inspected:
            p_secs, active_art = split_page_into_structured_sections(
                page_text,
                idx,
                source_kind="EXTRACTED_TEXT",
                repeated_margins=repeated_margins,
                active_article_heading=active_art,
            )
            sections.extend(p_secs)
        return ExtractionResult(
            sections=sections,
            ocr_used=False,
            ocr_pages=[],
            total_pages=total_pages,
            summary=f"Tự động kiểm tra {total_pages}/{total_pages} trang PDF có lớp văn bản chuẩn (không cần OCR).",
            header_ocr_text=header_ocr_text.strip(),
        )

    raise ValueError(f"Định dạng tài liệu không được hỗ trợ xử lý: {ext or filename}")
