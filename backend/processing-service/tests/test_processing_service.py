import asyncio
from io import BytesIO
from types import SimpleNamespace
from docx import Document as DocxDocument
from openpyxl import Workbook
import pytest

from app.services.chunker import build_chunks_from_sections, clean_text, split_text_semantic
from app.services.extractor import (
    _extract_docx,
    _extract_txt,
    _extract_xlsx,
    _looks_garbled_text,
    _page_needs_ocr,
    extract_document_sections,
)
from app.services.metadata_extractor import (
    _extract_validity_dates,
    extract_metadata_by_rules,
    merge_metadata,
)
from app.services.pipeline import _build_auxiliary_summary_section, process_document_event


def test_clean_text_preserves_vietnamese_diacritics():
    raw = "  Chính sách   đổi trả  \r\n\r\n\r\n  7 ngày miễn phí.  "
    assert clean_text(raw) == "Chính sách đổi trả\n\n7 ngày miễn phí."


def test_split_text_semantic_handles_long_text():
    long_text = " ".join(["Quy định bảo hành 24 tháng đối với động cơ máy lọc không khí."] * 25)
    chunks = split_text_semantic(long_text, max_chars=250, overlap_chars=50)
    assert len(chunks) > 1
    assert all(len(c) <= 260 for c in chunks)


def test_build_chunks_attaches_heading_and_provenance():
    sections = [
        {
            "stable_section_id": "sec-1",
            "source_kind": "EXTRACTED_TEXT",
            "location": "Trang 1 · Mục 1.1",
            "heading": "Thời hạn đổi trả",
            "content": "Khách hàng được đổi trả trong 7 ngày.",
            "page_number": 1,
        }
    ]
    chunks = build_chunks_from_sections(
        sections, max_chars=500, overlap_chars=50, document_version=2
    )
    assert len(chunks) == 1
    assert "Thời hạn đổi trả" in chunks[0]["content"]
    assert chunks[0]["location"] == "Trang 1 · Mục 1.1"
    assert chunks[0]["stable_section_id"] == "sec-1"
    assert chunks[0]["source_kind"] == "EXTRACTED_TEXT"
    assert chunks[0]["document_version"] == 2
    assert chunks[0]["page_number"] == 1
    assert chunks[0]["chunk_id"]
    assert chunks[0]["chunk_hash"]


def test_extract_txt_docx_xlsx_and_row_numbers():
    txt_sections = _extract_txt("1. Thời gian bảo hành\nMáy lọc được bảo hành 24 tháng.".encode("utf-8"))
    assert len(txt_sections) == 1
    assert txt_sections[0]["source_kind"] == "EXTRACTED_TEXT"
    assert "24 tháng" in txt_sections[0]["content"]

    doc = DocxDocument()
    doc.add_heading("Quy trình đổi size", level=1)
    doc.add_paragraph("Hỗ trợ đổi size miễn phí tại cửa hàng trong 7 ngày.")
    docx_buf = BytesIO()
    doc.save(docx_buf)
    docx_sections = _extract_docx(docx_buf.getvalue())
    assert docx_sections[0]["heading"] == "Quy trình đổi size"
    assert docx_sections[0]["source_kind"] == "EXTRACTED_TEXT"

    # XLSX with 35 data rows: BH-0035 is on Excel row 36 (row 1 is header)
    wb = Workbook()
    ws = wb.active
    ws.title = "BangGia"
    ws.append(["Mã", "Tên", "Ghi chú"])
    for i in range(1, 36):
        ws.append([f"BH-{i:04d}", f"Sản phẩm {i}", f"Phí {i * 1000}đ"])
    xlsx_buf = BytesIO()
    wb.save(xlsx_buf)
    xlsx_sections = _extract_xlsx(xlsx_buf.getvalue())
    assert len(xlsx_sections) >= 3
    bh35_sec = next(s for s in xlsx_sections if "BH-0035" in s["content"])
    assert bh35_sec["source_kind"] == "TABLE_ROW"
    assert bh35_sec["sheet_name"] == "BangGia"
    assert "[Dòng 36]" in bh35_sec["content"]
    assert bh35_sec["row_start"] <= 36 <= bh35_sec["row_end"]

    # Chunk splitting preserves table row boundaries & exact row_start/row_end
    table_chunks = build_chunks_from_sections(
        [bh35_sec], max_chars=260, overlap_chars=50, document_version=1
    )
    bh35_chunk = next(c for c in table_chunks if "BH-0035" in c["content"])
    assert bh35_chunk["source_kind"] == "TABLE_ROW"
    assert bh35_chunk["row_start"] <= 36 <= bh35_chunk["row_end"]
    assert "[Dòng 36]" in bh35_chunk["content"]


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
    sec_p1 = next(s for s in result.sections if "2 giờ làm việc" in s["content"])
    sec_p2 = next(s for s in result.sections if "500.000 VNĐ" in s["content"])
    assert sec_p1["source_kind"] == "EXTRACTED_TEXT"
    assert sec_p2["source_kind"] == "OCR_TEXT"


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


def test_semantic_validity_dates_no_minmax_and_conflict_detection():
    # Case 1: Issued 01/12/2026, effective from 01/01/2027, NO end date, plus cited/deadline dates
    text_open = (
        "Nghệ An, ngày 01 tháng 12 năm 2026\n"
        "Căn cứ Thông tư ngày 15/03/2024.\n"
        "Hạn nộp hồ sơ chậm nhất 20/02/2027.\n"
        "Quy định này có hiệu lực kể từ ngày 01/01/2027.\n"
    )
    eff_from, eff_to, _note, mode, ev = _extract_validity_dates(text_open, issued_date="2026-12-01")
    assert eff_from == "2027-01-01"
    assert eff_to is None
    assert mode == "START_ONLY"
    assert "effective_from" in ev

    # Case 2: Inverted dates -> CONFLICT (never silently erase effective_to!)
    text_inverted = "Quyết định áp dụng từ ngày 20/05/2027 đến hết ngày 10/05/2027."
    i_from, i_to, i_note, i_mode, _ = _extract_validity_dates(text_inverted)
    assert i_from == "2027-05-20"
    assert i_to == "2027-05-10"
    assert i_mode == "CONFLICT"
    assert "Xung đột" in (i_note or "")

    # Case 3: "kể từ ngày ký" resolves ONLY when issued_date is known
    f_sign, t_sign, _, m_sign, _ = _extract_validity_dates("Quyết định có hiệu lực kể từ ngày ký.", issued_date="2026-11-11")
    assert f_sign == "2026-11-11"
    assert t_sign is None
    assert m_sign == "START_ONLY"

    f_sign_u, _, _, m_sign_u, _ = _extract_validity_dates("Quyết định có hiệu lực kể từ ngày ký.", issued_date=None)
    assert f_sign_u is None
    assert m_sign_u == "UNKNOWN"


def test_metadata_extractor_rules_and_manual_lock_protection():
    sample_body = """
BỘ GIÁO DỤC VÀ ĐÀO TẠO
TRƯỜNG ĐẠI HỌC VINH
Số: /KH-ĐHV
Nghệ An, ngày tháng năm 2026

KẾ HOẠCH
Về việc tổ chức đăng ký học, xử lý học vụ, nộp tiền và xuất hóa đơn điện tử học kỳ II năm học 2026 - 2027

Căn cứ Quyết định ngày 15/03/2024.
I. QUY TRÌNH ĐĂNG KÝ HỌC VÀ THANH TOÁN HỌC PHÍ
Sinh viên thực hiện theo đúng thứ tự các bước.
II. KẾ HOẠCH ĐĂNG KÝ HỌC, XỬ LÝ HỌC VỤ
K64 Sư phạm đăng ký 15/11/2026. Hạn nộp hồ sơ chậm nhất 24/01/2027.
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
        }
    ]
    rule_meta = extract_metadata_by_rules(
        sample_body, sections, "134_KH_DHV.pdf", header_ocr_text=header_ocr
    )
    assert rule_meta["document_code"] == "134/KH-ĐHV"
    assert rule_meta["document_type"] == "Kế hoạch"
    assert rule_meta["issued_date"] == "2026-11-11"
    assert rule_meta["issuing_body"] == "Trường Đại học Vinh"
    # Schedule & cited dates MUST NOT be turned into effective_from / effective_to!
    assert rule_meta["effective_from"] is None
    assert rule_meta["effective_to"] is None
    assert rule_meta["validity_mode"] == "UNKNOWN"
    assert any(m["date"] == "2027-01-24" and m["kind"] == "SUBMISSION_DEADLINE" for m in rule_meta["extracted_milestones"])
    assert any(m["date"] == "2024-03-15" and m["kind"] == "REFERENCED_DATE" for m in rule_meta["extracted_milestones"])

    # Conflict between rule and LLM is recorded, rule value preserved
    merged_conflict = merge_metadata(
        rule_meta,
        {
            "document_code": "999/KH-ĐHV",
            "issued_date": "2026-10-01",
            "effective_from": "2026-11-15",
            "effective_to": "2027-01-24",
            "summary": "Tóm tắt AI.",
        },
    )
    assert merged_conflict["document_code"] == "134/KH-ĐHV"
    assert merged_conflict["issued_date"] == "2026-11-11"
    assert merged_conflict["conflicts"]

    # Manual locked field is protected unless override_manual=True
    existing_doc = {"title": "Tiêu đề duyệt tay", "document_code": "134/KH-ĐHV", "manual_locked_fields": ["title"]}
    merged_locked = merge_metadata(
        rule_meta,
        {"title": "Tiêu đề AI đề xuất khác"},
        existing_doc=existing_doc,
        override_manual=False,
    )
    assert merged_locked["title"] == "Tiêu đề duyệt tay"
    assert any("title" in c for c in merged_locked["conflicts"])

    # LLM returns inverted range -> CONFLICT (never silently dropped)
    merged_inv = merge_metadata(
        {**rule_meta, "effective_from": None, "effective_to": None},
        {"effective_from": "2027-05-01", "effective_to": "2027-04-01"},
    )
    assert merged_inv["effective_from"] == "2027-05-01"
    assert merged_inv["effective_to"] == "2027-04-01"
    assert merged_inv["validity_mode"] == "CONFLICT"


def test_auxiliary_summary_section_isolated():
    aux = _build_auxiliary_summary_section(
        "doc-1",
        "Quy định A",
        "Quy định",
        {"summary": "Tóm tắt AI ghi sai 30 ngày", "document_code": "01/QĐ-ĐHV"},
        version_number=2,
    )
    assert aux is not None
    assert aux["source_kind"] == "AI_SUMMARY"
    assert aux["stable_section_id"] == "aux:doc-1:v2:ai_summary"


def test_pipeline_guards_fast_paths_and_vector_reuse(monkeypatch):
    # 1. Invalid mode rejected immediately
    with pytest.raises(ValueError, match="Chế độ xử lý không hợp lệ"):
        asyncio.run(process_document_event("doc-1", mode="invalid_mode"))

    # Helper fake AsyncClient recording calls
    def make_fake_client(doc_payload, existing_points=None, rag_cfg=None, calls_log=None):
        existing_points = existing_points or []
        rag_cfg = rag_cfg or {"chunkMaxChars": 700, "chunkOverlapChars": 0, "ocrPdfDpi": 200}
        calls_log = calls_log if calls_log is not None else []

        class FakeResp:
            def __init__(self, status_code, json_data=None, content=b""):
                self.status_code = status_code
                self._json = json_data or {}
                self.content = content
                self.headers = {"content-type": "application/json"}

            def json(self):
                return self._json

            def raise_for_status(self):
                if self.status_code >= 400:
                    import httpx
                    req = httpx.Request("GET", "http://test")
                    resp = httpx.Response(self.status_code, request=req)
                    raise httpx.HTTPStatusError("err", request=req, response=resp)

        class FakeClient:
            def __init__(self, **_kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

            async def get(self, url, **_kw):
                calls_log.append(("GET", url))
                if "/internal/settings" in url:
                    return FakeResp(200, {"ragConfig": rag_cfg})
                if "/internal/documents/" in url and url.endswith("/download"):
                    return FakeResp(200, content=b"file-bytes")
                if "/points" in url:
                    return FakeResp(200, {"points": existing_points})
                if "/health" in url:
                    return FakeResp(200, {"provider": "fastembed", "model": "minilm"})
                if "/internal/documents/" in url:
                    return FakeResp(200, doc_payload)
                return FakeResp(404)

            async def request(self, method, url, **kw):
                calls_log.append((method, url, kw.get("json")))
                if method == "GET":
                    return await self.get(url, **kw)
                if "/internal/embed" in url:
                    texts = kw["json"]["texts"]
                    return FakeResp(200, {"embeddings": [[0.1, 0.2, 0.3] for _ in texts]})
                if "/payload" in url:
                    return FakeResp(200, {"updated": True})
                if "/index" in url:
                    return FakeResp(200, {"indexed_chunks": len(kw["json"]["chunks"]), "index_version": kw["json"].get("index_version", 2)})
                if "/processing-result" in url:
                    return FakeResp(200, {"status": "INDEXED"})
                return FakeResp(200, {})

        return FakeClient

    base_doc = {
        "id": "doc-1",
        "title": "Quy định đổi trả",
        "original_filename": "doi_tra.txt",
        "category": "Quy định",
        "document_type": "Quy định",
        "access_scope": "ALL",
        "status": "INDEXED",
        "workflow_status": "PUBLISHED",
        "review_status": "APPROVED",
        "version_number": 2,
        "active_index_version": 1,
        "mime_type": "text/plain",
        "needs_ocr": False,
        "ocr_used": False,
        "sections": [
            {
                "id": "sec-1",
                "stable_section_id": "sec-1",
                "source_kind": "EXTRACTED_TEXT",
                "location": "Mục 1",
                "heading": "Đổi trả",
                "content": "Đổi trả trong 7 ngày làm việc.",
            }
        ],
    }

    # 2. Stale expected_version skipped cleanly
    stale_calls = []
    monkeypatch.setattr("app.services.pipeline.httpx.AsyncClient", make_fake_client(base_doc, calls_log=stale_calls))
    asyncio.run(process_document_event("doc-1", mode="update_payload", expected_version=1))
    assert not any("/payload" in c[1] for c in stale_calls)

    # 3. REVOKED doc skips full/reindex
    revoked_calls = []
    monkeypatch.setattr(
        "app.services.pipeline.httpx.AsyncClient",
        make_fake_client({**base_doc, "workflow_status": "REVOKED"}, calls_log=revoked_calls),
    )
    asyncio.run(process_document_event("doc-1", mode="reindex_sections", expected_version=2))
    assert not any("/index" in c[1] for c in revoked_calls)

    # 4. update_payload fast path calls 0 download, 0 OCR, 0 embedding
    payload_calls = []
    monkeypatch.setattr("app.services.pipeline.httpx.AsyncClient", make_fake_client(base_doc, calls_log=payload_calls))
    asyncio.run(process_document_event("doc-1", mode="update_payload", expected_version=2))
    assert any("/payload" in c[1] for c in payload_calls)
    assert not any("/download" in c[1] for c in payload_calls)
    assert not any("/internal/embed" in c[1] for c in payload_calls)

    # 5. reindex_sections reuses existing matching chunk vectors (0 /internal/embed calls!) & preserves overlap=0
    from app.services.chunker import build_chunks_from_sections
    pre_chunks = build_chunks_from_sections(
        base_doc["sections"], max_chars=700, overlap_chars=0, document_version=2
    )
    reusable_pts = [
        {
            "id": "pt-old",
            "vector": [0.9, 0.8, 0.7],
            "payload": {
                "chunk_hash": pre_chunks[0]["chunk_hash"],
                "embedding_provider": "fastembed",
                "embedding_model": "minilm",
            },
        }
    ]
    reuse_calls = []
    monkeypatch.setattr(
        "app.services.pipeline.httpx.AsyncClient",
        make_fake_client(base_doc, existing_points=reusable_pts, rag_cfg={"chunkMaxChars": 700, "chunkOverlapChars": 0}, calls_log=reuse_calls),
    )
    asyncio.run(process_document_event("doc-1", mode="reindex_sections", expected_version=2))
    assert not any("/internal/embed" in c[1] for c in reuse_calls)
    index_call = next(c for c in reuse_calls if "/index" in c[1])
    assert index_call[2]["index_version"] == 2
    assert index_call[2]["chunks"][0]["vector"] == [0.9, 0.8, 0.7]


def test_stamped_header_annotation_and_ocr_edge_cases(monkeypatch):
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

    from app.services.extractor import _extract_pdf_header_annotations, _extract_stamped_header_text
    from app.services.metadata_extractor import (
        _extract_doc_code_from_text,
        _extract_issued_date_from_text,
        _infer_doc_type,
        _reconcile_code_suffix_with_body,
    )

    assert _extract_doc_code_from_text("Số: 134. /KH-ĐHV") == "134/KH-ĐHV"
    assert _extract_doc_code_from_text("S6: 134   /KH-ĐHV") == "134/KH-ĐHV"
    assert _extract_doc_code_from_text("Mã tài liệu: QT-ADMIN-009") == "QT-ADMIN-009"
    assert _extract_doc_code_from_text("Góc trái\n134/KH-ĐHV\nNghệ An") == "134/KH-ĐHV"
    assert _extract_doc_code_from_text("Thời gian 11/11/2026") is None
    assert _reconcile_code_suffix_with_body("134/KH-DHV", "Số:   /KH-ĐHV") == "134/KH-ĐHV"
    assert _extract_issued_date_from_text("Nghệ An, ngày 11 thắng 11năm 2026") == "2026-11-11"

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

    ocr_called = {"count": 0}

    async def fail_if_called(*_args, **_kwargs):
        ocr_called["count"] += 1
        return []

    monkeypatch.setattr("app.services.extractor._call_ocr_service", fail_if_called)
    resolved = asyncio.run(_extract_stamped_header_text(pdf_bytes, "signed.pdf", page1_raw, {}))
    assert ocr_called["count"] == 0
    assert "Số: 134/KH-ĐHV" in resolved

    seen_regions: list[str | None] = []

    async def fake_header_ocr(_file_bytes, _filename, _mime, page_numbers=None, pdf_dpi=None, region=None):
        seen_regions.append(region)
        return [{"page_number": 1, "text": "Số: 134 /KH-ĐHV\nngày 11 tháng 11 năm 2026"}]

    monkeypatch.setattr("app.services.extractor._call_ocr_service", fake_header_ocr)
    fallback_text = asyncio.run(_extract_stamped_header_text(b"%PDF-fake", "raster.pdf", page1_raw, {}))
    assert seen_regions == ["header"]
    assert "Số: 134 /KH-ĐHV" in fallback_text


def test_pipeline_batches_large_embeddings_and_formats_http_error(monkeypatch):
    import httpx
    from app.services.pipeline import _format_pipeline_error

    # Verify HTTPStatusError formatting extracts detail without MDN boilerplate
    req = httpx.Request("POST", "http://embedding-service:8005/internal/embed")
    resp = httpx.Response(422, json={"detail": "List should have at most 256 items"}, request=req)
    formatted = _format_pipeline_error(httpx.HTTPStatusError("422 err", request=req, response=resp))
    assert "HTTP 422" in formatted
    assert "/internal/embed" in formatted
    assert "at most 256 items" in formatted
    assert "developer.mozilla.org" not in formatted

    # Verify 300 chunks (>256 limit) are split into [64, 64, 64, 64, 44] batches!
    embed_batch_sizes: list[int] = []
    indexed_count_seen = {"n": 0}
    sections_300 = [
        {
            "id": f"sec-{i}",
            "stable_section_id": f"sec-{i}",
            "source_kind": "EXTRACTED_TEXT",
            "location": f"Trang {i // 3 + 1} · Mục {i + 1}",
            "heading": f"Mục {i + 1}",
            "content": f"Nội dung chi tiết của mục số {i + 1} phục vụ kiểm thử chia lô vector.",
        }
        for i in range(300)
    ]
    big_doc = {
        "id": "doc-big",
        "title": "Tài liệu lớn 300 mục",
        "original_filename": "big.pdf",
        "category": "Quy định",
        "document_type": "Quy định",
        "access_scope": "ALL",
        "status": "PENDING",
        "workflow_status": "PUBLISHED",
        "review_status": "NEEDS_REVIEW",
        "version_number": 1,
        "active_index_version": 1,
        "mime_type": "application/pdf",
        "needs_ocr": False,
        "ocr_used": False,
        "sections": sections_300,
    }

    class FakeResp:
        def __init__(self, status_code, json_data=None):
            self.status_code = status_code
            self._json = json_data or {}

        def json(self):
            return self._json

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    class FakeClient:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def get(self, url, **_kw):
            if "/internal/settings" in url:
                return FakeResp(200, {"ragConfig": {"chunkMaxChars": 700, "chunkOverlapChars": 0}})
            if "/points" in url:
                return FakeResp(200, {"points": []})
            if "/health" in url:
                return FakeResp(200, {"provider": "ollama", "model": "bge-m3"})
            return FakeResp(200, big_doc)

        async def request(self, method, url, **kw):
            if method == "GET":
                return await self.get(url, **kw)
            if "/internal/embed" in url:
                texts = kw["json"]["texts"]
                embed_batch_sizes.append(len(texts))
                return FakeResp(200, {"embeddings": [[0.1, 0.2] for _ in texts], "provider": "ollama", "model": "bge-m3", "dimension": 2})
            if "/index" in url:
                indexed_count_seen["n"] = len(kw["json"]["chunks"])
                return FakeResp(200, {"indexed_chunks": len(kw["json"]["chunks"]), "index_version": 2})
            return FakeResp(200, {"status": "INDEXED"})

    monkeypatch.setattr("app.services.pipeline.httpx.AsyncClient", FakeClient)
    asyncio.run(process_document_event("doc-big", mode="reindex_sections", expected_version=1))
    assert embed_batch_sizes == [64, 64, 64, 64, 44]
    assert indexed_count_seen["n"] == 300

