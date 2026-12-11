from io import BytesIO
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.services.chunker import build_chunks_from_sections, clean_text, split_text_semantic
from app.services.extractor import _extract_docx, _extract_txt, _extract_xlsx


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
