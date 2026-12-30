import asyncio
import io
from unittest.mock import AsyncMock, patch
import httpx
import pytest
from docx import Document as DocxDocument

from app.services.extractor import extract_document_sections
from app.services.metadata_extractor import (
    _is_plausible_issuing_body,
    extract_metadata_by_rules,
    merge_metadata,
)
from app.services.pipeline import _fetch_existing_points, _merge_selective_ocr_sections
from app.services.relation_extractor import extract_relations_from_sections
from app.services.structure_analyzer import (
    build_logical_structure_nodes,
    derive_safe_display_heading,
    detect_repeated_margin_lines,
    is_valid_section_heading,
    split_page_into_structured_sections,
)


def test_heading_guard_rejects_page_nums_sport_rows_and_inline_refs():
    repeated = detect_repeated_margin_lines(
        [
            (1, "CÔNG ĐOÀN TRƯỜNG ĐẠI HỌC VINH\nNội dung 1\nTrang 1", False),
            (2, "CÔNG ĐOÀN TRƯỜNG ĐẠI HỌC VINH\nNội dung 2\nTrang 2", False),
        ]
    )
    assert not is_valid_section_heading("2", repeated)
    assert not is_valid_section_heading("3", repeated)
    assert not is_valid_section_heading("CÔNG ĐOÀN TRƯỜNG ĐẠI HỌC VINH", repeated)
    assert not is_valid_section_heading("2 Cầu lông Đơn nam Ba Đội số 4", repeated)
    assert not is_valid_section_heading("STT | Họ và tên | Đơn vị | Giải", repeated)
    assert not is_valid_section_heading("Sửa đổi Điều 5 của Quyết định số 100/QĐ-TEST ngày 01/01/2024.", repeated)
    assert is_valid_section_heading("Điều 2. Mức học phí", repeated)

    disp_pg, needs_rev_pg = derive_safe_display_heading("2", "Nội dung tiếp theo của điều khoản.", page_number=2)
    assert disp_pg == "Nội dung tiếp theo · Trang 2"
    assert needs_rev_pg is False

    disp_tbl, needs_rev_tbl = derive_safe_display_heading(
        "2 Cầu lông Đơn nam Ba Đội số 4",
        "2 Cầu lông Đơn nam Ba Đội số 4\n3 Bóng bàn Đơn nữ Nhất Đội số 1",
        page_number=2,
        source_kind="TABLE_ROW",
    )
    assert "Bảng kết quả" in disp_tbl and "Trang 2" in disp_tbl
    assert needs_rev_tbl is True

    disp_sport, _ = derive_safe_display_heading(
        None,
        "Môn thi: Cầu lông\nSTT | Đơn vị | Giải\n1 | Khoa CNTT | Nhất",
        page_number=3,
        source_kind="TABLE_ROW",
    )
    assert "Cầu lông" in disp_sport and "Trang 3" in disp_sport


def test_multipage_article_continuity_and_structure_tree():
    p1_secs, active = split_page_into_structured_sections(
        "Điều 4. Thi lại và nộp hồ sơ\n1. Sinh viên được thi lại một lần.\na) Áp dụng cho hệ chính quy.",
        page_num=1,
    )
    assert active == "Điều 4. Thi lại và nộp hồ sơ"
    p2_secs, active2 = split_page_into_structured_sections(
        "2\n2. Nộp hồ sơ trước 7 ngày làm việc.\nb) Không tính ngày lễ.",
        page_num=2,
        active_article_heading=active,
        starting_section_idx=len(p1_secs) + 1,
    )
    assert active2 == "Điều 4. Thi lại và nộp hồ sơ"
    assert "Điều 4" in p2_secs[0]["heading"]
    assert "tiếp theo" in p2_secs[0]["heading"].lower()
    assert p2_secs[0]["parent_context"] == "Điều 4. Thi lại và nộp hồ sơ"

    all_secs = [*p1_secs, *p2_secs]
    for i, s in enumerate(all_secs, start=1):
        s["stable_section_id"] = f"sec-{i}"
    nodes = build_logical_structure_nodes("doc-1", 1, all_secs)
    art_nodes = [n for n in nodes if n["node_type"] == "ARTICLE"]
    assert len(art_nodes) == 1  # Continuation merged page_end rather than duplicate node!
    assert art_nodes[0]["page_start"] == 1
    assert art_nodes[0]["page_end"] == 2
    assert any(n["norm_clause_key"] == "dieu_4.khoan_1" for n in nodes)
    assert any(n["norm_clause_key"] == "dieu_4.khoan_1.diem_a" for n in nodes)
    assert any(n["norm_clause_key"] == "dieu_4.khoan_2" for n in nodes)
    assert any(n["norm_clause_key"] == "dieu_4.khoan_2.diem_b" for n in nodes)


def test_metadata_isolates_basis_code_date_and_rejects_sport_row_agency():
    # Case 1: Only basis citation, NO header code/date -> own document_code & issued_date MUST stay None!
    basis_only = (
        "CÔNG ĐOÀN CƠ SỞ\n"
        "2 Cầu lông Đơn nam Ba Đội số 4\n"
        "Căn cứ Quyết định số 12/QĐ-TEST ngày 01/03/2025 của Hiệu trưởng.\n"
        "Điều 1. Nội dung thi hành.\n"
    )
    meta1 = extract_metadata_by_rules(basis_only, [{"heading": "Điều 1", "content": "Nội dung"}], "vb.pdf")
    assert meta1["document_code"] is None
    assert meta1["issued_date"] is None
    assert not _is_plausible_issuing_body("2 Cầu lông Đơn nam Ba Đội số 4")
    assert meta1["issuing_body"] is None or "Cầu lông" not in meta1["issuing_body"]
    refs1 = meta1["referenced_documents"]
    assert any(r["norm_code"] == "12/QD-TEST" and r["issued_date"] == "2025-03-01" for r in refs1)

    # Case 2: Both header (34/QĐ-TEST, 02/12/2026) and basis (12/QĐ-TEST, 01/03/2025) -> keep SEPARATE!
    both_text = (
        "TRƯỜNG ĐẠI HỌC VINH\n"
        "Số: 34/QĐ-TEST\n"
        "Nghệ An, ngày 02 tháng 12 năm 2026\n"
        "QUYẾT ĐỊNH\n"
        "Về việc quy định mức hỗ trợ\n"
        "Căn cứ Quyết định số 12/QĐ-TEST ngày 01/03/2025.\n"
        "Điều 1. Áp dụng kể từ ngày ký.\n"
    )
    meta2 = extract_metadata_by_rules(both_text, [], "qd34.pdf")
    assert meta2["document_code"] == "34/QĐ-TEST"
    assert meta2["issued_date"] == "2026-12-02"
    assert meta2["effective_from"] == "2026-12-02"
    assert any(r["norm_code"] == "12/QD-TEST" and r["issued_date"] == "2025-03-01" for r in meta2["referenced_documents"])

    # Case 3: Rule vs LLM conflict MUST preserve both candidates in field_provenance!
    merged = merge_metadata(
        meta2,
        {"document_code": "99/QĐ-KHAC", "issued_date": "2026-11-11", "issuing_body": "2 Cầu lông Đơn nam Ba Đội số 4"},
    )
    assert merged["document_code"] == "34/QĐ-TEST"
    assert merged["field_provenance"]["document_code"]["status"] == "CONFLICT"
    assert len(merged["field_provenance"]["document_code"]["candidates"]) == 2
    assert merged["field_provenance"]["issued_date"]["status"] == "CONFLICT"
    assert merged["issuing_body"] is None or "Cầu lông" not in merged["issuing_body"]


def test_relation_extractor_clause_targets_phrase_replace_and_proposed_status():
    sections = [
        {
            "stable_section_id": "s1",
            "page_number": 1,
            "heading": "Căn cứ",
            "content": "Căn cứ Quyết định số 100/QĐ-TEST ngày 01/01/2024.",
        },
        {
            "stable_section_id": "s2",
            "page_number": 1,
            "heading": "Điều 1. Nội dung sửa đổi",
            "content": (
                "Điều 1. Sửa đổi khoản 2 Điều 4 của Quyết định số 100/QĐ-TEST thành 5 ngày làm việc.\n"
                "Bãi bỏ điểm a khoản 2 Điều 4 của Quyết định số 100/QĐ-TEST.\n"
                'Thay thế cụm từ "7 ngày làm việc" bằng "5 ngày làm việc" tại Quyết định số 100/QĐ-TEST.'
            ),
        },
    ]
    rels = extract_relations_from_sections(sections, own_doc_code="310/QĐ-TEST", own_effective_from="2026-06-01")
    types = {r["relation_type"] for r in rels}
    assert {"BASIS", "AMENDS", "REPEALS", "REPLACES_PHRASE"}.issubset(types)

    amend = next(r for r in rels if r["relation_type"] == "AMENDS")
    assert amend["target_norm_code"] == "100/QD-TEST"
    assert amend["target_norm_clause_key"] == "dieu_4.khoan_2"
    assert "5 ngày làm việc" in (amend["replacement_text"] or "")

    repeal = next(r for r in rels if r["relation_type"] == "REPEALS")
    assert repeal["target_norm_clause_key"] == "dieu_4.khoan_2.diem_a"
    assert repeal["target_scope"] == "CLAUSE"

    phrase = next(r for r in rels if r["relation_type"] == "REPLACES_PHRASE")
    assert phrase["replaced_phrase"] == "7 ngày làm việc"
    assert phrase["replacement_text"] == "5 ngày làm việc"


def test_docx_tables_and_selective_ocr_rejects_non_pdf():
    async def _run():
        doc = DocxDocument()
        doc.add_heading("Quy định chung", level=1)
        doc.add_paragraph("Nội dung chính của quy định.")
        tbl = doc.add_table(rows=2, cols=2)
        tbl.rows[0].cells[0].text = "Mã mục"
        tbl.rows[0].cells[1].text = "Giá trị"
        tbl.rows[1].cells[0].text = "HP-01"
        tbl.rows[1].cells[1].text = "400.000"
        buf = io.BytesIO()
        doc.save(buf)

        res = await extract_document_sections(
            buf.getvalue(),
            "test.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            needs_ocr=False,
        )
        assert any(s["source_kind"] == "TABLE_ROW" for s in res.sections)
        assert any(s["source_kind"] == "EXTRACTED_TEXT" for s in res.sections)

        with pytest.raises(ValueError, match="không hỗ trợ OCR chọn lọc"):
            await extract_document_sections(
                buf.getvalue(),
                "test.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                needs_ocr=False,
                target_ocr_pages=[2],
            )

    asyncio.run(_run())


def test_merge_selective_ocr_preserves_untouched_and_manual_pages():
    existing = [
        {"page_number": 1, "heading": "Trang 1 tốt", "content": "Nội dung trang 1", "manually_edited": False},
        {"page_number": 2, "heading": "Trang 2 lỗi", "content": "(cid:1)(cid:2)", "manually_edited": False},
        {"page_number": 3, "heading": "Trang 3 đã sửa tay", "content": "Đã duyệt tay", "manually_edited": True},
    ]
    ocr_new = [
        {"page_number": 2, "heading": "Trang 2 OCR mới", "content": "Văn bản sạch trang 2"},
        {"page_number": 3, "heading": "Trang 3 OCR ghi đè", "content": "Không được ghi đè sửa tay"},
    ]
    merged = _merge_selective_ocr_sections(existing, ocr_new, [2, 3], override_manual=False)
    by_pg = {s["page_number"]: s for s in merged}
    assert by_pg[1]["content"] == "Nội dung trang 1"
    assert by_pg[2]["content"] == "Văn bản sạch trang 2"
    assert by_pg[3]["content"] == "Đã duyệt tay"


def test_fetch_existing_points_raises_instead_of_returning_empty():
    async def _run():
        class FakeSettings:
            retrieval_service_url = "http://retrieval-service:8006"

        req = httpx.Request("GET", "http://retrieval-service:8006/internal/documents/d1/points")
        resp = httpx.Response(503, request=req)
        with patch("app.services.pipeline._request_with_retry", new=AsyncMock(side_effect=httpx.HTTPStatusError("err", request=req, response=resp))):
            with pytest.raises(httpx.HTTPStatusError):
                await _fetch_existing_points(AsyncMock(), FakeSettings(), {}, "d1")

    asyncio.run(_run())
