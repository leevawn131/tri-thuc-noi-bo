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


def test_extract_pdf_forwards_custom_pdf_dpi(monkeypatch):
    received_dpis: list[int | None] = []

    async def fake_ocr(_file_bytes, _filename, _mime, page_numbers=None, pdf_dpi=None):
        received_dpis.append(pdf_dpi)
        return [{"page_number": 1, "text": "Mục 1: Quét DPI cao\nNội dung kiểm thử DPI 300."}]

    monkeypatch.setattr("app.services.extractor._inspect_pdf_pages", lambda _b: [(1, "", True)])
    monkeypatch.setattr("app.services.extractor._call_ocr_service", fake_ocr)

    result = asyncio.run(
        extract_document_sections(
            b"%PDF-fake",
            "scan.pdf",
            "application/pdf",
            needs_ocr=True,
            pdf_dpi=300,
        )
    )
    assert received_dpis == [300]
    assert result.ocr_used is True


def test_metadata_extractor_rules_and_header_ocr_merge():
    from app.services.metadata_extractor import extract_metadata_by_rules, merge_metadata

    sample_body = """
BỘ GIÁO DỤC VÀ ĐÀO TẠO
TRƯỜNG ĐẠI HỌC VINH
Số: /KH-ĐHV
Nghệ An, ngày tháng năm 2026

KẾ HOẠCH
Về việc tổ chức đăng ký học, xử lý học vụ, nộp tiền và xuất hóa đơn điện tử học kỳ II năm học 2026 - 2027

I. QUY TRÌNH ĐĂNG KÝ HỌC VÀ THANH TOÁN HỌC PHÍ
Sinh viên thực hiện theo đúng thứ tự các bước.
II. KẾ HOẠCH ĐĂNG KÝ HỌC, XỬ LÝ HỌC VỤ
K64 Sư phạm đăng ký 15 /11/2026. Xử lý đơn 11 - 24/1/2027.
Nơi nhận:
- Các đơn vị đào tạo;
- Các đơn vị liên quan;
- Lưu: HCTH, ĐT.
KT. HIỆU TRƯỞNG
PHÓ HIỆU TRƯỞNG
PGS. TS. Trần Bá Tiến
"""
    header_ocr = """
BỘ GIÁO DỤC VÀ ĐÀO TẠO
TRƯỜNG ĐẠI HỌC VINH
Số: 134 /KH-ĐHV
Nghệ An, ngày 11 tháng 11 năm 2026
"""
    sections = [
        {
            "location": "Trang 1 · Mục 1",
            "heading": "I. QUY TRÌNH ĐĂNG KÝ HỌC VÀ THANH TOÁN HỌC PHÍ",
            "content": "Sinh viên chuẩn bị tiền trong tài khoản ngân hàng và thanh toán bằng mã QR.",
        },
        {
            "location": "Trang 2 · Mục 1",
            "heading": "II. KẾ HOẠCH ĐĂNG KÝ HỌC, XỬ LÝ HỌC VỤ",
            "content": "Từ 15/11/2026 đến 24/01/2027.",
        },
    ]

    rule_meta = extract_metadata_by_rules(
        sample_body,
        sections,
        "134_KH_DHV.pdf",
        header_ocr_text=header_ocr,
    )
    assert rule_meta["document_code"] == "134/KH-ĐHV"
    assert rule_meta["document_type"] == "Kế hoạch"
    assert rule_meta["issued_date"] == "2026-11-11"
    assert rule_meta["issuing_body"] == "Trường Đại học Vinh"
    assert rule_meta["effective_from"] == "2026-11-15"
    assert rule_meta["effective_to"] == "2027-01-24"
    assert "Trần Bá Tiến" in (rule_meta["signer"] or "")
    assert "Các đơn vị đào tạo" in (rule_meta["recipients"] or "")
    assert rule_meta["summary"]

    merged = merge_metadata(
        rule_meta,
        {
            "document_code": None,
            "document_type": "Kế hoạch",
            "title": "Kế hoạch tổ chức đăng ký học, xử lý học vụ, nộp tiền và xuất hóa đơn điện tử HK II 2026-2027",
            "summary": "Nhà trường ban hành quy trình 6 bước đăng ký học và thanh toán học phí trực tuyến cho sinh viên học kỳ II năm học 2026-2027.",
            "issuing_body": "Trường Đại học Vinh",
            "issued_date": None,
            "effective_from": "2026-11-15",
            "effective_to": "2027-01-24",
            "validity_note": "15/11/2026 – 24/01/2027",
            "signer": "PGS. TS. Trần Bá Tiến",
            "recipients": "Các đơn vị đào tạo; Các đơn vị liên quan",
        },
    )
    assert merged["document_code"] == "134/KH-ĐHV"
    assert merged["issued_date"] == "2026-11-11"
    assert merged["document_type"] == "Kế hoạch"
    assert "quy trình 6 bước" in merged["summary"]


def test_stamped_header_annotation_and_ocr_edge_cases(monkeypatch):
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

    from app.services.extractor import _extract_pdf_header_annotations, _extract_stamped_header_text
    from app.services.metadata_extractor import (
        _extract_doc_code_from_text,
        _extract_issued_date_from_text,
        _infer_doc_type,
        _reconcile_code_suffix_with_body,
        merge_metadata,
    )

    # 1. Regex mã văn bản & ngày ban hành với nhiễu OCR
    assert _extract_doc_code_from_text("Số: 134. /KH-ĐHV") == "134/KH-ĐHV"
    assert _extract_doc_code_from_text("S6: 134   /KH-ĐHV") == "134/KH-ĐHV"
    assert _extract_doc_code_from_text("Mã tài liệu: QT-ADMIN-009") == "QT-ADMIN-009"
    assert _extract_doc_code_from_text("Góc trái\n134/KH-ĐHV\nNghệ An") == "134/KH-ĐHV"
    assert _extract_doc_code_from_text("Thời gian 11/11/2026") is None
    assert _reconcile_code_suffix_with_body("134/KH-DHV", "Số:   /KH-ĐHV") == "134/KH-ĐHV"
    assert _extract_issued_date_from_text("Nghệ An, ngày 11 thắng 11năm 2026") == "2026-11-11"

    # 2. Phân loại không bị dòng thân bài "Quy trình..." lấn át tiêu đề "KẾ HOẠCH" / "KE HOẠCH"
    body_text = (
        "TRƯỜNG ĐẠI HỌC VINH\nSố:   /KH-ĐHV\nKẾ HOẠCH\n"
        "I. QUY TRÌNH ĐĂNG KÝ HỌC\nQuy trình thanh toán học phí. Sinh viên thực hiện..."
    )
    ocr_header = "TRUONG DAI HOC VINH\nS6: 134 /KH-DHV\nKE HOẠCH\nQuy trình thanh toán học phí."
    assert (
        _infer_doc_type(
            body_text,
            "134/KH-ĐHV",
            "Tổ chức đăng ký học",
            "plan.pdf",
            secondary_head_text=ocr_header,
        )
        == "Kế hoạch"
    )

    # 3. merge_metadata giữ nguyên mã chuẩn từ rules & chuẩn hóa issuing_body / recipients
    merged = merge_metadata(
        {
            "document_code": "134/KH-ĐHV",
            "document_type": "Kế hoạch",
            "title": "Kế hoạch đăng ký học",
            "summary": "Tóm tắt cũ",
        },
        {
            "document_code": "1344 /KH-DHV",
            "document_type": "Kế hoạch",
            "issuing_body": "TRƯỜNG ĐẠI HỌC VINH",
            "recipients": "Các đơn vị đào tạo; Các đơn vị liên quan;",
        },
    )
    assert merged["document_code"] == "134/KH-ĐHV"
    assert merged["issuing_body"] == "Trường Đại học Vinh"
    assert merged["recipients"] == "Các đơn vị đào tạo; Các đơn vị liên quan"

    # 4. Đọc số hiệu và ngày đóng dấu từ PDF Widget Annotations (/Annots -> /AP /N)
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )

    def make_widget(text_val: str, rect: list[int]):
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 1 0 0 1 1 3 Tm ({text_val}) Tj ET".encode("latin1"))
        stream[NameObject("/Type")] = NameObject("/XObject")
        stream[NameObject("/Subtype")] = NameObject("/Form")
        stream[NameObject("/BBox")] = ArrayObject([NumberObject(0), NumberObject(0), NumberObject(40), NumberObject(20)])
        stream[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_dict})}
        )
        stream_ref = writer._add_object(stream)
        annot = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/Rect"): ArrayObject([NumberObject(v) for v in rect]),
                NameObject("/AP"): DictionaryObject({NameObject("/N"): stream_ref}),
            }
        )
        return writer._add_object(annot)

    page[NameObject("/Annots")] = ArrayObject(
        [
            make_widget("134", [140, 727, 171, 747]),
            make_widget("11", [395, 725, 419, 745]),
            make_widget("11", [444, 725, 468, 745]),
        ]
    )
    pdf_buf = BytesIO()
    writer.write(pdf_buf)
    pdf_bytes = pdf_buf.getvalue()

    page1_raw = "TRƯỜNG ĐẠI HỌC VINH\nSố:           /KH-ĐHV\nNghệ An, ngày      tháng     năm 2026\nKẾ HOẠCH"
    annot_header = _extract_pdf_header_annotations(pdf_bytes, page1_raw)
    assert "Số: 134/KH-ĐHV" in annot_header
    assert "ngày 11 tháng 11 năm 2026" in annot_header

    # Không gọi OCR service khi annotations đã giải mã đủ cả số văn bản lẫn ngày ban hành
    ocr_called = {"count": 0}

    async def fail_if_called(*_args, **_kwargs):
        ocr_called["count"] += 1
        return []

    monkeypatch.setattr("app.services.extractor._call_ocr_service", fail_if_called)
    resolved = asyncio.run(_extract_stamped_header_text(pdf_bytes, "signed.pdf", page1_raw, {}))
    assert ocr_called["count"] == 0
    assert "Số: 134/KH-ĐHV" in resolved

    # Khi PDF không có annotations (dấu ảnh bitmap), fallback sang OCR với region="header"
    seen_regions: list[str | None] = []

    async def fake_header_ocr(_file_bytes, _filename, _mime, page_numbers=None, pdf_dpi=None, region=None):
        seen_regions.append(region)
        return [{"page_number": 1, "text": "Số: 134 /KH-ĐHV\nngày 11 tháng 11 năm 2026"}]

    monkeypatch.setattr("app.services.extractor._call_ocr_service", fake_header_ocr)
    fallback_text = asyncio.run(_extract_stamped_header_text(b"%PDF-fake", "raster.pdf", page1_raw, {}))
    assert seen_regions == ["header"]
    assert "Số: 134 /KH-ĐHV" in fallback_text
