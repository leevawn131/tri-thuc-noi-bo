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


def test_expired_doc_date_allowed_but_not_current_fee_and_active_fallback_works():
    docs, sections, nodes, edges = rag._build_full_corpus()
    docs["d_exp"] = {
        **docs["d100"], "id": "d_exp", "document_code": "150/QĐ-EXP",
        "title": "Quyết định học phí cũ đã hết hiệu lực",
        "issued_date": "2023-05-10", "effective_from": "2023-06-01",
        "effective_to": "2024-06-30", "validity_mode": "BOUNDED",
    }
    sections["d_exp"] = [{
        **sections["d100"][1], "id": "s_exp_1", "stable_section_id": "s_exp_1",
        "document_id": "d_exp",
        "content": "Ban hành ngày 10/05/2023, hết hiệu lực ngày 30/06/2024. Học phí là 300.000 đồng/tín chỉ.",
        "content_hash": rag._sha("Điều 2\nBan hành ngày 10/05/2023, hết hiệu lực ngày 30/06/2024. Học phí là 300.000 đồng/tín chỉ."),
    }]
    # Expired document can answer its expiry date.
    cap_date = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo({"d_exp": docs["d_exp"]}, {"d_exp": sections["d_exp"]}, {}, []),
        question="Quyết định 150/QĐ-EXP hết hiệu lực ngày nào?",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d_exp", sections["d_exp"][0])],
        mock_llm_reply="TOM_TAT: Quyết định 150/QĐ-EXP hết hiệu lực ngày 30/06/2024 [S1].",
    )
    assert rag._answer(cap_date)["answerStatus"] == "VERIFIED"

    # Expired document must NOT authorize 300.000 as current fee.
    cap_bad = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo({"d_exp": docs["d_exp"]}, {"d_exp": sections["d_exp"]}, {}, []),
        question="Quyết định 150/QĐ-EXP hết hiệu lực ngày nào và học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d_exp", sections["d_exp"][0])],
        mock_llm_reply="TOM_TAT: Quyết định 150/QĐ-EXP hết hiệu lực ngày 30/06/2024, học phí hiện nay là 300.000 đồng/tín chỉ [S1].",
    )
    assert rag._answer(cap_bad)["answerStatus"] == "INSUFFICIENT_EVIDENCE"

    # Compound query with pending d400 + active d200 verifies date from d400 and current rate from d200.
    cap_compound = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="Quyết định 400/QĐ-TEST ban hành ngày nào và học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d400", sections["d400"][0]), rag._vec_hit("d200", sections["d200"][1])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Quyết định 400/QĐ-TEST ban hành ngày 01/12/2026 và chưa có hiệu lực {rag._source(ctx, 'd400')}.\n"
            f"- Mức học phí hiện nay là 450.000 đồng/tín chỉ {rag._source(ctx, 'd200')}."
        ),
    )
    ans_compound = rag._answer(cap_compound)
    assert ans_compound["answerStatus"] == "VERIFIED", ans_compound["lead"]
    assert {c["docId"] for c in ans_compound["citations"]} == {"d400", "d200"}

    # Compound query with only pending d400 may verify only when stating both pending status and missing basis.
    cap_limit = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="Quyết định 400/QĐ-TEST ban hành ngày nào và học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=(
            "TOM_TAT: Quyết định 400/QĐ-TEST ban hành ngày 01/12/2026, chưa có hiệu lực tại 31/12/2026 "
            "nên chưa đủ căn cứ xác định học phí hiện hành [S1]."
        ),
    )
    assert rag._answer(cap_limit)["answerStatus"] == "VERIFIED"


def test_amending_point_keeps_same_label_point_in_other_clause_and_original_excerpt():
    docs, sections, nodes, edges = rag._build_full_corpus()
    sec = sections["d100"][3]
    original_body = (
        "1. Đối tượng áp dụng:\n"
        "a) Chính quy tập trung.\n"
        "b) Liên thông.\n"
        "2. Nộp hồ sơ:\n"
        "a) Hạn nộp trước 7 ngày làm việc.\n"
        "b) Nộp hai bản."
    )
    sec.update(content=original_body, content_hash=rag._sha(sec["heading"] + "\n" + original_body))
    title = "Điều 1. Sửa đổi điểm a khoản 2 Điều 4"
    sections["d310"][0].update(heading=title, display_heading=title)
    body_310 = "Sửa đổi điểm a khoản 2 Điều 4 của Quyết định số 100/QĐ-TEST: hạn nộp trước 5 ngày làm việc từ ngày 01/06/2026."
    sections["d310"][0].update(content=body_310, content_hash=rag._sha(title + "\n" + body_310))
    edge = next(r for r in edges if r["id"] == "r310-d4k2")
    edge.update(
        target_norm_clause_key="dieu_4.khoan_2.diem_a",
        target_clause_path="Điều 4 · Khoản 2 · Điểm a",
        evidence_excerpt=body_310,
    )
    with rag._isolated_service_app("processing-service"):
        from app.services.structure_analyzer import build_logical_structure_nodes
        nodes["d100"] = build_logical_structure_nodes("d100", 1, sections["d100"])

    repo = rag.InMemoryDocumentRepo(docs, sections, nodes, edges)
    cap = rag._run_rag_with_captured_prompt(
        repo=repo,
        question="Theo điểm a khoản 1 và điểm b khoản 2 Điều 4 quy định gì?",
        today=date(2026, 6, 1),
        vector_hits=[rag._vec_hit("d310", sections["d310"][0])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Điểm a khoản 1 là Chính quy tập trung và điểm b khoản 2 là Nộp hai bản {rag._source(ctx, 'd100')}."
        ),
    )
    assert "7 ngày làm việc" not in cap["prompt_text"]
    ans = rag._answer(cap)
    assert ans["answerStatus"] == "VERIFIED", ans["lead"]
    base_cit = next(c for c in ans["citations"] if c["docId"] == "d100")
    assert "Chính quy tập trung" in base_cit["excerpt"]
    assert "Nộp hai bản" in base_cit["excerpt"]
    assert "7 ngày làm việc" not in base_cit["excerpt"]
    assert base_cit["contentHash"] == sec["content_hash"]

    # Original excerpt modal still resolves intact section by content_hash.
    doc_svc = rag.DocumentService(repo)
    from types import SimpleNamespace
    user = SimpleNamespace(
        id="u-emp", email="e@v.vn", full_name="NV",
        role="EMPLOYEE", department="Phòng Đào tạo", department_code="PHONG_DAO_TAO",
    )
    exc = doc_svc.get_document_excerpt(
        "d100", user, section_id=base_cit["stableSectionId"],
        content_hash=base_cit["contentHash"], expected_version=base_cit["documentVersion"],
    )
    assert "7 ngày làm việc" in exc.content and exc.versionMismatch is False


@pytest.mark.parametrize(("reply_pair", "ok"), [
    (("500.000", "450.000"), True),
    (("450.000", "500.000"), False),
])
def test_respectively_reverse_chronological_question_order(reply_pair, ok):
    docs, sections, nodes, edges = rag._build_full_corpus()
    first, second = reply_pair
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="So sánh học phí ngày 01/01/2027 và ngày 31/12/2026",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d200", sections["d200"][1]), rag._vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Mức học phí lần lượt là {first} đồng/tín chỉ và {second} đồng/tín chỉ "
            f"{rag._source(ctx, 'd200')} {rag._source(ctx, 'd400')}."
        ),
    )
    assert (rag._answer(cap)["answerStatus"] == "VERIFIED") is ok


@pytest.mark.parametrize("reply_body", [
    "Mức học phí lần lượt là 450.000 đồng/tín chỉ",
    "Mức học phí lần lượt là 450.000 đồng/tín chỉ, 500.000 đồng/tín chỉ và 400.000 đồng/tín chỉ",
])
def test_respectively_figure_count_mismatch_rejected(reply_body):
    docs, sections, nodes, edges = rag._build_full_corpus()
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="So sánh học phí ngày 31/12/2026 và ngày 01/01/2027",
        today=date(2026, 12, 31),
        vector_hits=[rag._vec_hit("d200", sections["d200"][1]), rag._vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=lambda ctx: f"TOM_TAT: {reply_body} {rag._source(ctx, 'd200')} {rag._source(ctx, 'd400')}.",
    )
    assert rag._answer(cap)["answerStatus"] == "INSUFFICIENT_EVIDENCE"


def _build_d_dd_corpus(
    *,
    amend_label: str = "d",
    legacy_duplicate_keys: bool = False,
    unresolvable_ascii_relation: bool = False,
):
    docs, sections, nodes, edges = rag._build_full_corpus()
    body_100 = (
        "1. Sinh viên được thi lại một lần.\n2. Nộp hồ sơ:\n"
        "a) Nộp trực tiếp.\nb) Nộp hai bản.\nc) Ký tên.\n"
        "d) Nộp trước 9 ngày làm việc.\nđ) Gửi bản sao trước 7 ngày làm việc."
    )
    sections["d100"][3].update(
        content=body_100,
        content_hash=rag._sha(sections["d100"][3]["heading"] + "\n" + body_100),
    )
    if unresolvable_ascii_relation:
        title_310 = "Dieu 1. Sua doi diem d khoan 2 Dieu 4"
        body_310 = "Sua doi diem d khoan 2 Dieu 4 cua Quyet dinh 100/QD-TEST: nop truoc 5 ngay lam viec tu ngay 01/06/2026."
        target_path = "Dieu 4 · Khoan 2 · Diem d"
        target_key = "dieu_4.khoan_2.diem_d"
    else:
        title_310 = f"Điều 1. Sửa đổi điểm {amend_label} khoản 2 Điều 4"
        body_310 = (
            f"Sửa đổi điểm {amend_label} khoản 2 Điều 4 của Quyết định số 100/QĐ-TEST: "
            "nộp trước 5 ngày làm việc từ ngày 01/06/2026."
        )
        target_path = f"Điều 4 · Khoản 2 · Điểm {amend_label}"
        target_key = None

    sections["d310"][0].update(
        heading=title_310,
        display_heading=title_310,
        content=body_310,
        content_hash=rag._sha(title_310 + "\n" + body_310),
    )
    with rag._isolated_service_app("processing-service"):
        from app.services.relation_extractor import extract_relations_from_sections
        from app.services.structure_analyzer import build_logical_structure_nodes

        nodes["d100"] = build_logical_structure_nodes("d100", 1, sections["d100"])
        if target_key is None:
            proposals = extract_relations_from_sections(
                sections["d310"], own_doc_code="310/QĐ-TEST", own_effective_from="2026-06-01"
            )
            prop = next(r for r in proposals if r["relation_type"] == "AMENDS")
            target_key = prop["target_norm_clause_key"]
            target_path = prop["target_clause_path"]

    if legacy_duplicate_keys:
        for n in nodes["d100"]:
            if n.get("norm_clause_key") == "dieu_4.khoan_2.diem_dd":
                n["norm_clause_key"] = "dieu_4.khoan_2.diem_d"
        if not unresolvable_ascii_relation:
            target_key = "dieu_4.khoan_2.diem_d"

    edge = next(r for r in edges if r["id"] == "r310-d4k2")
    edge.update(
        target_norm_clause_key=target_key,
        target_clause_path=target_path,
        evidence_excerpt=body_310,
    )
    return docs, sections, nodes, edges


@pytest.mark.parametrize(("point", "days", "source", "ok"), [
    ("đ", 7, "d100", True),
    ("d", 5, "d310", True),
    ("đ", 5, "d310", False),
    ("d", 9, "d100", False),
])
def test_amend_only_point_d_preserves_point_dd(point, days, source, ok):
    docs, sections, nodes, edges = _build_d_dd_corpus(amend_label="d")
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        today=date(2026, 6, 1),
        question=f"Theo điểm {point} khoản 2 Điều 4, cần nộp trước mấy ngày làm việc?",
        vector_hits=[rag._vec_hit("d310", sections["d310"][0])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Theo điểm {point} khoản 2 Điều 4, cần nộp trước {days} ngày làm việc "
            f"{rag._source(ctx, source) or '[S1]'}."
        ),
    )
    ans = rag._answer(cap)
    assert (ans["answerStatus"] == "VERIFIED") is ok, ans["lead"]
    assert "9 ngày làm việc" not in cap["context"]
    if point == "đ" and ok:
        assert "7 ngày làm việc" in cap["context"]


def test_legacy_duplicate_diem_d_key_resolves_from_original_labels():
    docs, sections, nodes, edges = _build_d_dd_corpus(amend_label="đ", legacy_duplicate_keys=True)
    for point, days, source in (("d", 9, "d100"), ("đ", 5, "d310")):
        cap = rag._run_rag_with_captured_prompt(
            repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
            today=date(2026, 6, 1),
            question=f"Theo điểm {point} khoản 2 Điều 4, cần nộp trước mấy ngày làm việc?",
            vector_hits=[rag._vec_hit("d310", sections["d310"][0])],
            mock_llm_reply=lambda ctx, p=point, d=days, s=source: (
                f"TOM_TAT: Theo điểm {p} khoản 2 Điều 4, cần nộp trước {d} ngày làm việc {rag._source(ctx, s)}."
            ),
        )
        ans = rag._answer(cap)
        assert ans["answerStatus"] == "VERIFIED", ans["lead"]
        assert "7 ngày làm việc" not in cap["context"]
    # Unresolvable ASCII-only legacy relation must fail closed for both d and đ, but preserve b.
    docs_u, secs_u, nodes_u, edges_u = _build_d_dd_corpus(
        legacy_duplicate_keys=True, unresolvable_ascii_relation=True
    )
    for point, days, source in (("d", 9, "d100"), ("d", 5, "d310"), ("đ", 7, "d100"), ("đ", 5, "d310")):
        cap_u = rag._run_rag_with_captured_prompt(
            repo=rag.InMemoryDocumentRepo(docs_u, secs_u, nodes_u, edges_u),
            today=date(2026, 6, 1),
            question=f"Theo điểm {point} khoản 2 Điều 4, cần nộp trước mấy ngày làm việc?",
            vector_hits=[rag._vec_hit("d310", secs_u["d310"][0])],
            mock_llm_reply=lambda ctx, p=point, d=days, s=source: (
                f"TOM_TAT: Theo điểm {p} khoản 2 Điều 4, cần nộp trước {d} ngày làm việc "
                f"{rag._source(ctx, s) or '[S1]'}."
            ),
        )
        assert rag._answer(cap_u)["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    cap_b = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs_u, secs_u, nodes_u, edges_u),
        today=date(2026, 6, 1),
        question="Theo điểm b khoản 2 Điều 4, cần nộp mấy bản?",
        vector_hits=[rag._vec_hit("d310", secs_u["d310"][0])],
        mock_llm_reply=lambda ctx: f"TOM_TAT: Theo điểm b khoản 2 Điều 4, nộp hai bản {rag._source(ctx, 'd100')}.",
    )
    assert rag._answer(cap_b)["answerStatus"] == "VERIFIED"


def test_unaccented_vietnamese_search_preserved():
    docs, sections, nodes, _ = rag._build_full_corpus()
    with rag._isolated_service_app("document-service"):
        from app.services.effective_resolver import select_relevant_primary_sections

        hits = select_relevant_primary_sections(
            "muc hoc phi tin chi",
            sections["d100"],
            structure_nodes=nodes["d100"],
        )
    assert hits and hits[0]["stable_section_id"] == "s100-d2"


@pytest.mark.parametrize("repeat_point", [True, False])
@pytest.mark.parametrize(("point", "wrong_days"), [("d", 7), ("đ", 9)])
def test_wrong_point_values_strictly_rejected_before_amendment(point, wrong_days, repeat_point):
    docs, sections, nodes, edges = _build_d_dd_corpus(amend_label="đ")
    action = {"d": "nộp", "đ": "gửi bản sao"}[point]
    path = f"điểm {point} khoản 2 Điều 4"
    start = f"Theo {path}, cần" if repeat_point else "Cần"
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question=f"Theo {path}, cần {action} trước mấy ngày làm việc?",
        today=date(2026, 5, 31),
        vector_hits=[rag._vec_hit("d100", sections["d100"][3])],
        mock_llm_reply=lambda ctx: f"TOM_TAT: {start} {action} trước {wrong_days} ngày làm việc {rag._source(ctx, 'd100')}.",
    )
    ans = rag._answer(cap)
    assert ans["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    assert ans["grounded"] is False


@pytest.mark.parametrize(("clause", "days", "ok"), [
    (1, 12, True),
    (2, 9, True),
    (1, 9, False),
    (2, 12, False),
])
def test_same_point_label_across_two_clauses_must_not_swap_values(clause, days, ok):
    docs, sections, nodes, edges = rag._build_full_corpus()
    body = (
        "1. Hồ sơ vòng một:\n"
        "d) Nộp trước 12 ngày làm việc.\n"
        "2. Hồ sơ vòng hai:\n"
        "d) Nộp trước 9 ngày làm việc."
    )
    sections["d100"][3].update(content=body, content_hash=rag._sha(sections["d100"][3]["heading"] + "\n" + body))
    with rag._isolated_service_app("processing-service"):
        from app.services.structure_analyzer import build_logical_structure_nodes

        nodes["d100"] = build_logical_structure_nodes("d100", 1, sections["d100"])
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question=f"Theo điểm d khoản {clause} Điều 4, cần nộp trước mấy ngày làm việc?",
        today=date(2026, 5, 31),
        vector_hits=[rag._vec_hit("d100", sections["d100"][3])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Theo điểm d khoản {clause} Điều 4, cần nộp trước {days} ngày làm việc {rag._source(ctx, 'd100')}."
        ),
    )
    ans = rag._answer(cap)
    assert (ans["answerStatus"] == "VERIFIED") is ok, ans["lead"]
    assert ans["grounded"] is ok


@pytest.mark.parametrize(("reply_body", "ok"), [
    ("Theo điểm d khoản 2 Điều 4 nộp trước 9 ngày làm việc và điểm đ khoản 2 Điều 4 gửi bản sao trước 7 ngày làm việc", True),
    ("Theo điểm d khoản 2 Điều 4 nộp trước 7 ngày làm việc và điểm đ khoản 2 Điều 4 gửi bản sao trước 9 ngày làm việc", False),
])
def test_single_sentence_multiple_points_same_source(reply_body, ok):
    docs, sections, nodes, edges = _build_d_dd_corpus(amend_label="đ")
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="Theo điểm d và điểm đ khoản 2 Điều 4, thời hạn là bao nhiêu?",
        today=date(2026, 5, 31),
        vector_hits=[rag._vec_hit("d100", sections["d100"][3])],
        mock_llm_reply=lambda ctx: f"TOM_TAT: {reply_body} {rag._source(ctx, 'd100')}.",
    )
    ans = rag._answer(cap)
    assert (ans["answerStatus"] == "VERIFIED") is ok, ans["lead"]
    assert ans["grounded"] is ok


def test_question_asks_d_but_answer_switches_to_dd_rejected():
    docs, sections, nodes, edges = _build_d_dd_corpus(amend_label="đ")
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question="Theo điểm d khoản 2 Điều 4, cần nộp trước mấy ngày làm việc?",
        today=date(2026, 5, 31),
        vector_hits=[rag._vec_hit("d100", sections["d100"][3])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Theo điểm đ khoản 2 Điều 4, cần gửi bản sao trước 7 ngày làm việc {rag._source(ctx, 'd100')}."
        ),
    )
    ans = rag._answer(cap)
    assert ans["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    assert ans["grounded"] is False


def test_missing_structure_nodes_fallback_and_unparseable_refusal():
    docs, sections, _nodes, edges = _build_d_dd_corpus(amend_label="đ")
    # Clear labels with inline sentence starting with "Điểm b ..." that must NOT cut point d.
    body_clear = (
        "1. Sinh viên được thi lại một lần.\n2. Nộp hồ sơ:\n"
        "d) Điểm b không áp dụng cho trường hợp này. Nộp trước 9 ngày làm việc.\n"
        "đ) Gửi bản sao trước 7 ngày làm việc."
    )
    sections["d100"][3].update(content=body_clear, content_hash=rag._sha(sections["d100"][3]["heading"] + "\n" + body_clear))

    for days, ok in ((9, True), (7, False)):
        cap = rag._run_rag_with_captured_prompt(
            repo=rag.InMemoryDocumentRepo(docs, sections, {}, edges),
            question="Theo điểm d khoản 2 Điều 4, cần nộp trước mấy ngày làm việc?",
            today=date(2026, 5, 31),
            vector_hits=[rag._vec_hit("d100", sections["d100"][3])],
            mock_llm_reply=lambda ctx, d=days: f"TOM_TAT: Cần nộp trước {d} ngày làm việc {rag._source(ctx, 'd100')}.",
        )
        ans = rag._answer(cap)
        assert (ans["answerStatus"] == "VERIFIED") is ok, ans["lead"]
        assert ans["grounded"] is ok

    # Unparseable prose without explicit point markers must NOT verify a number.
    body_flat = "1. Quy định chung.\n2. Nộp hồ sơ trước 9 ngày làm việc hoặc gửi bản sao trước 7 ngày làm việc."
    sections["d100"][3].update(content=body_flat, content_hash=rag._sha(sections["d100"][3]["heading"] + "\n" + body_flat))
    cap_flat = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, {}, edges),
        question="Theo điểm d khoản 2 Điều 4, cần nộp trước mấy ngày làm việc?",
        today=date(2026, 5, 31),
        vector_hits=[rag._vec_hit("d100", sections["d100"][3])],
        mock_llm_reply=lambda ctx: f"TOM_TAT: Cần nộp trước 9 ngày làm việc {rag._source(ctx, 'd100')}.",
    )
    ans_flat = rag._answer(cap_flat)
    assert ans_flat["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    assert ans_flat["grounded"] is False


@pytest.mark.parametrize("repeat_point", [True, False])
@pytest.mark.parametrize(("point", "days", "source", "ok"), [
    ("d", 9, "d100", True),
    ("đ", 5, "d310", True),
    ("đ", 7, "d100", False),
    ("d", 5, "d310", False),
    ("đ", 9, "d100", False),
])
def test_point_dd_amendment_active_2026_06_01_short_and_explicit(point, days, source, ok, repeat_point):
    docs, sections, nodes, edges = _build_d_dd_corpus(amend_label="đ")
    path = f"điểm {point} khoản 2 Điều 4"
    start = f"Theo {path}, cần" if repeat_point else "Cần"
    cap = rag._run_rag_with_captured_prompt(
        repo=rag.InMemoryDocumentRepo(docs, sections, nodes, edges),
        question=f"Theo {path}, cần nộp trước mấy ngày làm việc?",
        today=date(2026, 6, 1),
        vector_hits=[rag._vec_hit("d310", sections["d310"][0])],
        mock_llm_reply=lambda ctx: (
            f"TOM_TAT: {start} nộp trước {days} ngày làm việc {rag._source(ctx, source) or '[S1]'}."
        ),
    )
    ans = rag._answer(cap)
    assert (ans["answerStatus"] == "VERIFIED") is ok, ans["lead"]
    assert ans["grounded"] is ok
    assert "7 ngày làm việc" not in cap["context"]
