from datetime import date

from app.services.query_analyzer import analyze_query, rrf_fuse_candidates, split_subqueries
from app.services.rag_service import (
    _claim_supported_by_source,
    build_technical_error_payload,
    build_refusal_payload,
    parse_llm_answer,
)


def test_query_analyzer_distinguishes_identifier_date_as_of_date_conflict_and_compare():
    today = date(2026, 12, 31)

    # Doc identifier date MUST NOT override today's as_of date!
    a1 = analyze_query("Quyết định ký ngày 01/12/2026 đã áp dụng chưa?", None, today=today)
    assert a1["doc_identifier_dates"] == ["2026-12-01"]
    assert a1["as_of_iso"] == "2026-12-31"
    assert a1["intent"] == "DOC_APPLICABILITY_CHECK"
    assert a1["date_conflict"] is False

    # Explicit historical as_of date in question
    a2 = analyze_query("Tính đến ngày 15/03/2025 quy định học phí thế nào?", None, today=today)
    assert a2["as_of_iso"] == "2025-03-15"
    assert a2["is_historical"] is True

    # Manual UI date conflicting with explicit question date -> date_conflict=True!
    a3 = analyze_query("Tính đến ngày 15/03/2025 học phí là bao nhiêu?", "2026-12-31", today=today)
    assert a3["date_conflict"] is True

    # Compare two explicit dates
    a4 = analyze_query("So sánh học phí giữa ngày 15/05/2024 và ngày 01/01/2027", None, today=today)
    assert a4["intent"] == "COMPARE_TIMELINE"
    assert a4["compare_dates"] == ["2024-05-15", "2027-01-01"]

    # Subquery decomposition
    subs = split_subqueries("Ngày 15/05/2024 học phí và giới hạn nghỉ là bao nhiêu?")
    assert len(subs) == 2


def test_rrf_fusion_preserves_exact_code_match_even_with_low_vector_score():
    lex = [
        {"document_id": "d-exact", "document_version": 1, "section_id": "s1", "exact_match": True, "score": 0.1},
    ]
    vec = [
        {"document_id": "d-vec-1", "document_version": 1, "section_id": "s2", "score": 0.92},
        {"document_id": "d-exact", "document_version": 1, "section_id": "s1", "score": 0.25},
    ]
    fused = rrf_fuse_candidates(lex, vec)
    assert fused[0]["document_id"] == "d-exact"
    assert fused[0]["exact_match"] is True
    assert set(fused[0]["lanes"]) == {"lexical", "vector"}


def test_strict_unit_and_negation_claim_verification():
    src = "Sinh viên phải nộp hồ sơ trước 5 ngày làm việc. Sinh viên được thi lại một lần."

    ok_exact, _ = _claim_supported_by_source("Thời hạn nộp hồ sơ là 5 ngày làm việc.", src)
    assert ok_exact is True

    # MUST reject changing 'ngày làm việc' -> 'ngày thường' or dropping 'làm việc'!
    ok_wrong_unit, issues_u = _claim_supported_by_source("Thời hạn nộp hồ sơ là 5 ngày thường.", src)
    assert ok_wrong_unit is False
    assert issues_u

    ok_dropped_unit, issues_d = _claim_supported_by_source("Thời hạn nộp hồ sơ là 5 ngày.", src)
    assert ok_dropped_unit is False
    assert issues_d

    # MUST reject flipped negation ('không được thi lại')!
    ok_neg, issues_n = _claim_supported_by_source("Sinh viên không được thi lại.", src)
    assert ok_neg is False
    assert issues_n

    # Distinguish TECHNICAL_ERROR vs INSUFFICIENT_EVIDENCE
    ref_p = build_refusal_payload("strict", as_of_date="2026-12-31")
    err_p = build_technical_error_payload(as_of_date="2026-12-31", error_detail="Qdrant timeout")
    assert ref_p["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    assert err_p["answerStatus"] == "TECHNICAL_ERROR"

    # Full parse_llm_answer rejects hallucinated unit
    chunks = [
        {
            "document_id": "d310", "doc_title": "310/QĐ-TEST", "document_version": 1,
            "source_kind": "EXTRACTED_TEXT", "location": "Trang 1", "heading": "Điều 4",
            "content": src, "section_id": "s1", "access_scope": "ALL",
        }
    ]
    bad = parse_llm_answer("TOM_TAT: Nộp hồ sơ trước 5 ngày thường [S1].", chunks, True, "strict", as_of_date="2026-06-01")
    assert bad["grounded"] is False
    assert bad["answerStatus"] == "INSUFFICIENT_EVIDENCE"
