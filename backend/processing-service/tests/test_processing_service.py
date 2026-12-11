import asyncio
from io import BytesIO
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.services.chunker import build_chunks_from_sections, clean_text, split_text_semantic
from app.services.extractor import (
    _extract_docx,
    _extract_txt,
    _extract_xlsx,
    _looks_garbled_text,
    _page_needs_ocr,
    extract_document_sections,
)


def test_clean_text_preserves_vietnamese_diacritics():
    raw = "  Chính sách   đổi trả  \r\n\r\n\r\n  7 ngày miễn phí.  "
    assert clean_text(raw) == "Chính sách đổi trả\n\n7 ngày miễn phí."


def test_split_text_semantic_handles_long_text():
    long_text = " ".join(["Quy định bảo hành 24 tháng đối với động cơ máy lọc không khí."] * 25)
    chunks = split_text_semantic(long_text, max_chars=250, overlap_chars=50)
    assert len(chunks) > 1
    assert all(len(c) <= 260 for c in chunks)


def test_build_chunks_attaches_heading():
    sections = [
        {
            "location": "Trang 1 · Mục 1.1",
            "heading": "Thời hạn đổi trả",
            "content": "Khách hàng được đổi trả trong 7 ngày.",
        }
    ]
    chunks = build_chunks_from_sections(sections, max_chars=500, overlap_chars=50)
    assert len(chunks) == 1
    assert "Thời hạn đổi trả" in chunks[0]["content"]
    assert chunks[0]["location"] == "Trang 1 · Mục 1.1"


def test_extract_txt_docx_xlsx():
    txt_sections = _extract_txt("1. Thời gian bảo hành\nMáy lọc được bảo hành 24 tháng.".encode("utf-8"))
    assert len(txt_sections) == 1
    assert "24 tháng" in txt_sections[0]["content"]

    doc = DocxDocument()
    doc.add_heading("Quy trình đổi size", level=1)
    doc.add_paragraph("Hỗ trợ đổi size miễn phí tại cửa hàng trong 7 ngày.")
    docx_buf = BytesIO()
    doc.save(docx_buf)
    docx_sections = _extract_docx(docx_buf.getvalue())
    assert docx_sections[0]["heading"] == "Quy trình đổi size"

    wb = Workbook()
    ws = wb.active
    ws.title = "CuocPhi"
    ws.append(["Khu vực", "Phí giao"])
    ws.append(["Nội thành", "25.000đ"])
    xlsx_buf = BytesIO()
    wb.save(xlsx_buf)
    xlsx_sections = _extract_xlsx(xlsx_buf.getvalue())
    assert len(xlsx_sections) == 1
    assert "25.000đ" in xlsx_sections[0]["content"]


def test_garbled_and_page_ocr_detection():
    normal_vn = (
        "Mục 1: Chính sách đổi trả và bảo hành thiết bị gia dụng chính hãng trong 24 tháng.\n"
        "| Khu vực | Phí giao hàng |\n| Nội thành Hà Nội | 25.000đ |"
    )
    assert _looks_garbled_text(normal_vn) is False
    assert _page_needs_ocr(normal_vn, has_images=False) is False

    assert _looks_garbled_text("Quy định (cid:12)(cid:45) nội bộ") is True
    assert _looks_garbled_text("Lỗi \ufffd font \ufffd nặng") is True
    assert _page_needs_ocr("Trang 1 / 2", has_images=False) is True
    assert _page_needs_ocr("Tiêu đề ngắn kèm ảnh scan bên dưới trong văn bản.", has_images=True) is True


def test_extract_mixed_pdf_runs_ocr_only_on_needed_pages(monkeypatch):
    long_text = (
        "Mục 1: Quy định chung\n"
        "Nhân viên chăm sóc khách hàng phải phản hồi khiếu nại trong vòng 2 giờ làm việc."
    )
    fake_inspected = [
        (1, long_text, False),
        (2, "", True),
    ]
    ocr_calls: list[list[int] | None] = []

    async def fake_ocr(_file_bytes, _filename, _mime, page_numbers=None):
        ocr_calls.append(page_numbers)
        return [
            {
                "page_number": 2,
                "text": "Mục 2: Phụ lục scan\nHạn mức hỗ trợ tối đa 500.000 VNĐ cho đơn chậm.",
            }
        ]

    monkeypatch.setattr("app.services.extractor._inspect_pdf_pages", lambda _b: fake_inspected)
    monkeypatch.setattr("app.services.extractor._call_ocr_service", fake_ocr)

    result = asyncio.run(
        extract_document_sections(b"%PDF-fake", "mixed.pdf", "application/pdf", needs_ocr=False)
    )
    assert ocr_calls == [[2]]
    assert result.ocr_used is True
    assert result.ocr_pages == [2]
    assert result.total_pages == 2
    assert "1/2 trang PDF cần OCR (trang 2)" in result.summary
    assert any("2 giờ làm việc" in sec["content"] for sec in result.sections)
    assert any("500.000 VNĐ" in sec["content"] for sec in result.sections)
