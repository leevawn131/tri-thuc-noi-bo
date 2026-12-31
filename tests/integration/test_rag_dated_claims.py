"""Additional date and amendment checks using only the synthetic RAG corpus."""

from datetime import date

import pytest

import test_rag_evidence_delivery_e2e as rag


@pytest.mark.parametrize(("days", "template"), [
    ("31/12/2026 và ngày 01/01/2027", "Ngày 31/12/2026, {} đồng, ngày 2027-01-01, {} đồng"),
    ("2026-12-31 và ngày 01/01/2027", "{} đồng vào 31/12/2026 và {} đồng vào 1/1/2027"),
])
@pytest.mark.parametrize("swapped", [False, True])
def test_shared_trailing_citations_bind_both_figures(days, template, swapped):
    docs, sections, nodes, edges = rag._build_full_corpus()
    amounts = ("500.000", "450.000") if swapped else ("450.000", "500.000")
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question=f"So sánh học phí ngày {days}",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d200", sections["d200"][1]), rag._vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: {template.format(*amounts)} {rag._source(ctx, 'd400')} {rag._source(ctx, 'd200')}."
        ),
    )
    answer = rag._answer(cap)
    assert (answer["answerStatus"] == "VERIFIED") is not swapped
    if not swapped:
        assert {c["docId"] for c in answer["citations"]} == {"d200", "d400"}


@pytest.mark.parametrize("target,expected", [
    ("dieu_4.khoan_2", "PARTIAL"),
    ("dieu_4", "REPLACED"),
    ("dieu_5", "UNAFFECTED"),
])
def test_child_node_first_does_not_change_scope(target, expected):
    _, sections, nodes, _ = rag._build_full_corpus()
    section = sections["d100"][3]
    sid = section["stable_section_id"]
    article_nodes = [n for n in nodes["d100"] if n["stable_section_id"] == sid]
    for order in (article_nodes, article_nodes[::-1]):
        status, _ = rag._doc_eff_mod.classify_section_against_changes(
            section, [{"target_clause_key": target}], structure_nodes_by_section={sid: order},
        )
        assert status == expected


@pytest.mark.parametrize("marker", ["Khoản 2:", "KHOẢN 2.", "(2)", "2)"])
def test_partial_clause_preserves_both_neighbours_and_source_anchor(marker):
    docs, sections, nodes, edges = rag._build_full_corpus()
    sec = sections["d100"][3]
    content = (
        f"1. Thi lại một lần theo khoản 2 Điều 9. {marker} Nộp trước 7 ngày làm việc. "
        "3. Mức phí là 120.000 đồng."
    )
    sec.update(content=content, content_hash=rag._sha(sec["heading"] + "\n" + content))
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="Thi lại mấy lần và hạn nộp hồ sơ là bao nhiêu?",
        today=date(2026, 6, 1),
        vector_hits=[rag._vec_hit("d310", sections["d310"][0])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Thi lại một lần {rag._source(ctx, 'd100')}, nộp trước 5 ngày làm việc {rag._source(ctx, 'd310')}."
        ),
    )
    assert "7 ngày" not in cap["prompt_text"]
    answer = rag._answer(cap)
    assert answer["answerStatus"] == "VERIFIED"
    base = next(c for c in answer["citations"] if c["docId"] == "d100")
    assert base["contentHash"] == sec["content_hash"]
    assert "7 ngày" not in base["excerpt"]
    assert "theo khoản 2 Điều 9" in base["excerpt"] and "120.000 đồng" in base["excerpt"]


@pytest.mark.parametrize(("question", "reply", "ok"), [
    ("ký vào ngày nào?", "Ban hành ngày 01/12/2026", True),
    ("có hiệu lực từ khi nào?", "Ngày có hiệu lực là 01/01/2027", True),
    ("ban hành ngày nào và áp dụng từ khi nào?", "Ban hành ngày 01/12/2026", False),
    ("ban hành ngày nào và áp dụng từ khi nào?", "Ký ngày 01/01/2027, áp dụng từ 01/12/2026", False),
    ("áp dụng từ ngày nào?", "Đã có hiệu lực từ ngày 01/01/2027", False),
    ("đã áp dụng chưa?", "Áp dụng từ ngày 01/01/2027", False),
    ("quy định mức học phí hiện nay là bao nhiêu?", "Học phí là 500.000 đồng", False),
    ("ban hành ngày nào và áp dụng từ khi nào?", None, True),
])
def test_future_metadata_must_match_requested_fields(question, reply, ok):
    docs, sections, _, _ = rag._build_full_corpus()
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo({"d400": docs["d400"]}, {"d400": sections["d400"]}, {}, []),
        question=f"Quyết định 400/QĐ-TEST {question}", today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=f"TOM_TAT: {reply} [S1]." if reply else "KHONG_TIM_THAY",
    )
    answer = rag._answer(cap)
    assert (answer["answerStatus"] == "VERIFIED") is ok
    if not reply:
        assert all(s in answer["lead"] for s in ("2026-12-01", "chưa có hiệu lực", "2027-01-01"))


@pytest.mark.parametrize("question", [
    "Học phí áp dụng từ ngày 01/01/2027 là bao nhiêu?",
    "Theo quyết định ký ngày 01/12/2026, mức học phí hiện hành là bao nhiêu?",
    "Sinh viên đăng ký ngày nào?",
])
def test_ordinary_question_does_not_admit_pending_documents(question):
    assert rag.analyze_query(question)["intent"] != "DOC_APPLICABILITY_CHECK"
