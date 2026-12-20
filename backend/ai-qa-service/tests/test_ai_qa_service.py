from app.services.rag_service import (
    build_rag_prompts,
    filter_relevant_chunks,
    parse_llm_answer,
    strip_thinking_tags,
)


def test_strip_thinking_tags():
    raw = "<think>suy nghi noi bo</think>\nTOM_TAT: Bảo hành 24 tháng."
    assert strip_thinking_tags(raw) == "TOM_TAT: Bảo hành 24 tháng."


def test_filter_relevant_chunks_drops_low_score_outliers():
    chunks = [
        {"document_id": "d1", "score": 0.87, "content": "A"},
        {"document_id": "d2", "score": 0.75, "content": "B"},
        {"document_id": "d3", "score": 0.35, "content": "C"},
    ]
    kept = filter_relevant_chunks(chunks, min_threshold=0.30)
    assert [c["document_id"] for c in kept] == ["d1", "d2"]


def test_parse_llm_answer_refusal_and_grounded_mentioning_missing_detail():
    chunks = [
        {
            "document_id": "11111111-1111-1111-1111-111111111111",
            "doc_title": "ChinhSach.pdf",
            "location": "Trang 1 · Mục 1",
            "heading": "Đổi trả",
            "content": "Đổi trả trong 7 ngày.",
        }
    ]
    res = parse_llm_answer("KHONG_DU_THONG_TIN", chunks, always_show_citations=True, strictness="strict")
    assert res["grounded"] is False
    assert res["citations"] == []

    res_vn = parse_llm_answer("KHÔNG ĐỦ THÔNG TIN.", chunks, always_show_citations=True, strictness="strict")
    assert res_vn["grounded"] is False
    assert res_vn["citations"] == []

    res_sentinel = parse_llm_answer("KHONG_TIM_THAY", chunks, always_show_citations=True, strictness="strict")
    assert res_sentinel["grounded"] is False
    assert res_sentinel["citations"] == []

    res_typo = parse_llm_answer("KHONG_DU_THONG_IN", chunks, always_show_citations=True, strictness="strict")
    assert res_typo["grounded"] is False

    # Grounded TOM_TAT reply mentioning missing sub-detail must NOT be rejected
    grounded_reply = (
        "TOM_TAT: Máy lọc không khí AirPure Pro bảo hành động cơ 36 tháng.\n"
        "- Động cơ: 36 tháng.\n"
        "- Tài liệu không có thông tin về phí vận chuyển."
    )
    res_grounded = parse_llm_answer(grounded_reply, chunks, always_show_citations=True, strictness="strict")
    assert res_grounded["grounded"] is True
    assert len(res_grounded["citations"]) == 1


def test_parse_llm_answer_grounded_with_deduped_citations():
    chunks = [
        {
            "document_id": "11111111-1111-1111-1111-111111111111",
            "doc_title": "BaoHanh.docx",
            "location": "Trang 2 · Mục 1.2",
            "heading": "Bảo hành",
            "content": "Động cơ máy lọc không khí bảo hành 24 tháng.",
        },
        {
            "document_id": "11111111-1111-1111-1111-111111111111",
            "doc_title": "BaoHanh.docx",
            "location": "Trang 2 · Mục 1.2",
            "heading": "Bảo hành",
            "content": "Linh kiện điện tử bảo hành 12 tháng.",
        },
    ]
    raw = "TOM_TAT: Bảo hành động cơ 24 tháng.\n- Động cơ 24 tháng.\n- Linh kiện điện tử 12 tháng."
    res = parse_llm_answer(raw, chunks, always_show_citations=True, strictness="strict")
    assert res["grounded"] is True
    assert res["lead"] == "Bảo hành động cơ 24 tháng."
    assert len(res["bullets"]) == 2
    assert len(res["citations"]) == 1


def test_build_rag_prompts_contains_context_and_question():
    sys_p, user_p = build_rag_prompts(
        "Bảo hành bao lâu?",
        [{"doc_title": "A.pdf", "location": "Trang 1", "heading": "H", "content": "24 tháng"}],
        {"strictness": "strict", "tone": "friendly"},
    )
    assert "KHONG_TIM_THAY" in sys_p
    assert "Bảo hành bao lâu?" in user_p
    assert "24 tháng" in user_p


def test_rag_config_custom_limits_for_chunks_citations_and_bullets():
    chunks = [
        {
            "document_id": f"doc-{i}",
            "doc_title": f"Doc{i}.pdf",
            "location": f"Trang {i} · Mục 1",
            "heading": f"Mục {i}",
            "content": f"Nội dung {i}",
            "score": round(0.90 - i * 0.05, 2),
        }
        for i in range(6)
    ]
    kept = filter_relevant_chunks(chunks, min_threshold=0.20, relative_ratio=0.50, max_chunks=4)
    assert [c["document_id"] for c in kept] == ["doc-0", "doc-1", "doc-2", "doc-3"]

    raw = "TOM_TAT: Tóm tắt ngắn.\n" + "\n".join(f"- Ý {i}" for i in range(1, 10))
    res = parse_llm_answer(
        raw,
        kept,
        always_show_citations=True,
        strictness="strict",
        max_citations=4,
        max_bullets=8,
    )
    assert len(res["citations"]) == 4
    assert len(res["bullets"]) == 8
