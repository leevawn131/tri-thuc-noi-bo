import asyncio
from datetime import date
from app.services.rag_service import (
    RagOrchestrator,
    build_rag_prompts,
    build_technical_error_payload,
    check_model_license_allowed,
    detect_ambiguous_academic_question,
    filter_relevant_chunks,
    is_exact_model_available,
    parse_as_of_date,
    parse_llm_answer,
    strip_thinking_tags,
)


def _primary_chunk(doc_id="d1", content="Đổi trả trong 7 ngày làm việc.", **kw):
    return {
        "document_id": doc_id,
        "doc_title": kw.pop("doc_title", "ChinhSach.pdf"),
        "document_version": kw.pop("document_version", 1),
        "source_kind": kw.pop("source_kind", "EXTRACTED_TEXT"),
        "section_id": kw.pop("section_id", f"sec-{doc_id}"),
        "chunk_id": kw.pop("chunk_id", f"chk-{doc_id}"),
        "location": kw.pop("location", "Trang 1 · Mục 1"),
        "heading": kw.pop("heading", "Đổi trả"),
        "content": content,
        **kw,
    }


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


def test_format_parsing_separate_from_grounding():
    # Format test: valid TOM_TAT with accurate facts matching its own cited source [S1]
    chunks = [
        _primary_chunk("d1", "Đổi trả miễn phí trong 7 ngày làm việc đối với sản phẩm nguyên tem.")
    ]
    res = parse_llm_answer(
        "TOM_TAT: Được đổi trả trong 7 ngày làm việc [S1].\n"
        "- Điều kiện: sản phẩm nguyên tem [S1].",
        chunks,
        always_show_citations=True,
        strictness="strict",
        as_of_date="2026-12-21",
    )
    assert res["grounded"] is True
    assert res["answerStatus"] == "VERIFIED"
    assert res["lead"] == "Được đổi trả trong 7 ngày làm việc [S1]."
    assert len(res["bullets"]) == 1
    assert len(res["citations"]) == 1
    assert "Đã xác minh" in res["badgeLabel"]


def test_hallucinated_number_is_rejected_never_verified():
    # Source says 7 ngày làm việc; model hallucinates 30 ngày!
    chunks = [_primary_chunk("d1", "Khách hàng được đổi trả trong 7 ngày làm việc.")]
    hallucinated = (
        "TOM_TAT: Khách hàng được đổi trả trong 30 ngày [S1].\n"
        "- Áp dụng đổi trả trong 30 ngày [S1]."
    )
    res = parse_llm_answer(hallucinated, chunks, always_show_citations=True, strictness="strict")
    assert res["grounded"] is False
    assert res["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    assert "Khớp trực tiếp" not in res["badgeLabel"]
    assert res["citations"]  # returns safe verbatim excerpt for user inspection


def test_parse_refusal_variants():
    chunks = [_primary_chunk("d1", "Đổi trả trong 7 ngày.")]
    for tok in ("KHONG_DU_THONG_TIN", "KHÔNG ĐỦ THÔNG TIN.", "KHONG_TIM_THAY", "KHONG_DU_THONG_IN"):
        res = parse_llm_answer(tok, chunks, always_show_citations=True, strictness="strict")
        assert res["grounded"] is False
        assert res["answerStatus"] == "INSUFFICIENT_EVIDENCE"
        assert res["citations"] == []


def test_ai_summary_excluded_from_primary_proof_even_if_summary_only():
    summary_only = [
        _primary_chunk("d1", "Tóm tắt AI sai: 30 ngày.", source_kind="AI_SUMMARY"),
    ]
    res = parse_llm_answer(
        "TOM_TAT: Thời hạn là 30 ngày [S1].",
        summary_only,
        always_show_citations=True,
        strictness="strict",
    )
    assert res["grounded"] is False
    assert res["answerStatus"] == "INSUFFICIENT_EVIDENCE"
    assert res["verificationMeta"]["reason"] == "NO_PRIMARY_EVIDENCE"

    # When both AI_SUMMARY (30 ngày) and primary (7 ngày) are passed, AI_SUMMARY is stripped BEFORE indexing [S1]!
    mixed = [
        _primary_chunk("d1", "Tóm tắt AI sai: 30 ngày.", source_kind="AI_SUMMARY"),
        _primary_chunk("d1", "Thời hạn giải quyết là 7 ngày làm việc.", source_kind="EXTRACTED_TEXT"),
    ]
    res_bad = parse_llm_answer(
        "TOM_TAT: Thời hạn là 30 ngày [S1].", mixed, always_show_citations=True, strictness="strict"
    )
    assert res_bad["grounded"] is False
    res_good = parse_llm_answer(
        "TOM_TAT: Thời hạn giải quyết là 7 ngày làm việc [S1].",
        mixed,
        always_show_citations=True,
        strictness="strict",
    )
    assert res_good["grounded"] is True
    assert res_good["citations"][0]["sourceKind"] == "EXTRACTED_TEXT"


def test_always_show_citations_false_still_keeps_internal_citations():
    chunks = [_primary_chunk("d1", "Bảo hành động cơ 24 tháng.")]
    res = parse_llm_answer(
        "TOM_TAT: Động cơ được bảo hành 24 tháng [S1].",
        chunks,
        always_show_citations=False,
        strictness="strict",
    )
    assert res["grounded"] is True
    assert res["hideCitationsUi"] is True
    assert len(res["citations"]) == 1  # Internal provenance ALWAYS retained!


def test_xlsx_row_refinement_and_dedup():
    xlsx_chunk = _primary_chunk(
        "d-xlsx",
        "Cột dữ liệu: Mã | Tên | Phí\n[Dòng 35] BH-0034 | SP34 | 34.000đ\n[Dòng 36] BH-0035 | SP35 | 35.000đ",
        source_kind="TABLE_ROW",
        sheet_name="BangGia",
        row_start=30,
        row_end=45,
        location="Trang tính BangGia · Dòng 30–45",
    )
    res = parse_llm_answer(
        "TOM_TAT: Mã BH-0035 có phí 35 [S1].",
        [xlsx_chunk],
        always_show_citations=True,
        strictness="strict",
        question="Cho tôi xem thông tin mã BH-0035",
    )
    assert res["citations"][0]["location"] == "Trang tính BangGia · Dòng 36"
    assert res["citations"][0]["rowStart"] == 36
    assert res["citations"][0]["rowEnd"] == 36

    # Dedup uses (docId, docVersion, chunkId/sectionId, location)
    dup_a = _primary_chunk("d1", "Động cơ bảo hành 24 tháng.", chunk_id="chk-1", location="Trang 2 · Mục 1.2")
    dup_b = _primary_chunk("d1", "Linh kiện bảo hành 12 tháng.", chunk_id="chk-2", location="Trang 2 · Mục 1.2")
    res_d = parse_llm_answer(
        "TOM_TAT: Động cơ bảo hành 24 tháng [S1].\n- Linh kiện bảo hành 12 tháng [S2].",
        [dup_a, dup_b],
        always_show_citations=True,
        strictness="strict",
    )
    assert res_d["grounded"] is True
    assert len(res_d["citations"]) == 2


def test_build_rag_prompts_uses_xml_delimiters_and_branding():
    sys_p, user_p = build_rag_prompts(
        "Bảo hành bao lâu?",
        [_primary_chunk("d1", "24 tháng", doc_title="A.pdf", location="Trang 1", heading="H")],
        {"strictness": "strict", "tone": "friendly"},
        as_of_date="2026-12-21",
        org_name="Công ty Mẫu ABC",
        assistant_name="Trợ lý ABC",
    )
    assert "KHONG_TIM_THAY" in sys_p
    assert "Công ty Mẫu ABC" in sys_p
    assert "Trợ lý ABC" in sys_p
    assert "<tai_lieu>" in user_p and "</tai_lieu>" in user_p
    assert "[S1]" in user_p
    assert "2026-12-21" in sys_p


def test_parse_as_of_date_and_ambiguity_and_technical_error():
    d_exp, hist = parse_as_of_date("2026-12-31", "Quy định xử lý đơn?")
    assert d_exp == date(2026, 12, 31)
    assert isinstance(hist, bool)

    d_q, hist_q = parse_as_of_date(None, "Quy định áp dụng vào ngày 15/11/2026 là gì?")
    assert d_q == date(2026, 11, 15)
    assert hist_q is True

    amb = detect_ambiguous_academic_question(
        "Lịch đăng ký học là khi nào?",
        [
            _primary_chunk("d1", "A", doc_title="Kế hoạch HK1 2025-2026"),
            _primary_chunk("d2", "B", doc_title="Kế hoạch HK1 2026-2027"),
        ],
    )
    assert amb is not None

    err_p = build_technical_error_payload(as_of_date="2026-12-21", error_detail="Ollama timeout")
    assert err_p["answerStatus"] == "TECHNICAL_ERROR"
    assert err_p["grounded"] is False


def test_exact_model_tag_and_license_guard():
    # qwen2.5:7b MUST NOT match qwen2.5:3b!
    assert is_exact_model_available("qwen2.5:7b", ["qwen2.5:3b", "nomic-embed-text:latest"]) is False
    assert is_exact_model_available("qwen2.5:7b", ["qwen2.5:7b", "qwen2.5:3b"]) is True
    assert is_exact_model_available("qwen2.5:3b", ["qwen2.5:3b"]) is True

    ok_comm, msg_comm = check_model_license_allowed("qwen2.5:3b", "commercial", False)
    assert ok_comm is False
    assert "Qwen Research License" in msg_comm

    ok_override, _ = check_model_license_allowed("qwen2.5:3b", "commercial", True)
    assert ok_override is True

    ok_7b, _ = check_model_license_allowed("qwen2.5:7b", "commercial", False)
    assert ok_7b is True


def test_rag_config_custom_limits():
    chunks = [
        _primary_chunk(f"doc-{i}", f"Nội dung {i}.", doc_title=f"Doc{i}.pdf", location=f"Trang {i} · Mục 1", score=round(0.90 - i * 0.05, 2))
        for i in range(6)
    ]
    kept = filter_relevant_chunks(chunks, min_threshold=0.20, relative_ratio=0.50, max_chunks=4)
    assert [c["document_id"] for c in kept] == ["doc-0", "doc-1", "doc-2", "doc-3"]

    raw = "TOM_TAT: Tóm tắt [S1].\n" + "\n".join(f"- Ý {i} [S{(i % 4) + 1}]" for i in range(1, 10))
    res = parse_llm_answer(
        raw, kept, always_show_citations=True, strictness="strict", max_citations=4, max_bullets=8
    )
    assert len(res["citations"]) == 4
    assert len(res["bullets"]) == 8


def test_rag_orchestrator_conflict_and_ollama_error_paths(monkeypatch):
    class FakeUser:
        id = "u1"
        role = "EMPLOYEE"
        department = "Phòng Đào tạo"
        department_code = "PHONG_DAO_TAO"

    def make_client(verify_body, ollama_fail=False):
        class FakeResp:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body

            def json(self):
                return self._body

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")

        class FakeAsyncClient:
            def __init__(self, **_kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

            async def get(self, url, **_kw):
                if "/internal/settings" in url:
                    return FakeResp(200, {"aiBehavior": {"strictness": "strict", "alwaysShowCitations": True}, "ragConfig": {"topK": 5, "scoreThreshold": 0.0}})
                return FakeResp(404, {})

            async def post(self, url, **_kw):
                if "/internal/embed" in url:
                    return FakeResp(200, {"embeddings": [[0.1, 0.2]]})
                if "/internal/search" in url:
                    return FakeResp(200, {"results": []})
                if "/verify-evidence" in url:
                    return FakeResp(200, verify_body)
                if "/api/chat" in url or "/api/generate" in url:
                    if ollama_fail:
                        raise RuntimeError("Connection refused")
                    return FakeResp(200, {"message": {"content": "TOM_TAT: Thời hạn là 7 ngày làm việc [S1]."}})
                if "/internal/conversations/turn" in url:
                    return FakeResp(200, {"conversationId": "c1", "userMessage": {"id": "um"}, "assistantMessage": _kw["json"]["assistant"]})
                return FakeResp(200, {})

        return FakeAsyncClient

    orch = RagOrchestrator()

    # Conflict group returns CONFLICT (never auto-picks newest upload)
    monkeypatch.setattr(
        "app.services.rag_service.httpx.AsyncClient",
        make_client(
            {
                "verified_chunks": [_primary_chunk("d1", "5 ngày", score=0.9), _primary_chunk("d2", "7 ngày", score=0.88)],
                "conflict_groups": [{"key": "code:01/qđ", "titles": ["VB A", "VB B"]}],
            }
        ),
    )
    res_conf = asyncio.run(orch.ask(question="Thời hạn?", conversation_id=None, user=FakeUser()))
    assert res_conf["assistantMessage"]["answerStatus"] == "CONFLICT"

    # Ollama unreachable returns TECHNICAL_ERROR (NOT INSUFFICIENT_EVIDENCE!)
    monkeypatch.setattr(
        "app.services.rag_service.httpx.AsyncClient",
        make_client(
            {
                "verified_chunks": [_primary_chunk("d1", "7 ngày làm việc", score=0.9)],
                "conflict_groups": [],
            },
            ollama_fail=True,
        ),
    )
    res_err = asyncio.run(orch.ask(question="Thời hạn?", conversation_id=None, user=FakeUser()))
    assert res_err["assistantMessage"]["answerStatus"] == "TECHNICAL_ERROR"


def test_status_claim_requires_the_correct_cited_document_and_role():
    chunks = [
        _primary_chunk(document_code="1/QĐ-AA", effective_from="2025-01-01", validity_status="ACTIVE",
                       evidence_role="ACTIVE_PRIMARY"),
        _primary_chunk("d2", document_code="2/QĐ-AA", effective_from="2026-01-01", validity_status="UPCOMING",
                       evidence_role="FUTURE_PENDING"),
    ]

    def verified(text):
        return parse_llm_answer("TOM_TAT: " + text, chunks, True, "strict", as_of_date="2025-12-31")["grounded"]

    assert verified("1/QĐ-AA đã áp dụng [S1], 2/QĐ-AA chưa áp dụng [S2].")
    assert not verified("1/QĐ-AA chưa áp dụng [S1], 2/QĐ-AA đã áp dụng [S2].")
    assert not verified("2/QĐ-AA đã có hiệu lực [S1] [S2].")
    assert not verified("1/QĐ-AA không có hiệu lực [S1].")
    assert not verified("2/QĐ-AA đã được áp dụng [S2].")
    assert not verified("Số tiền là 123.456 [S1].")
    chunks[0]["evidence_role"] = "HISTORICAL_SUPERSEDED"
    assert not verified("1/QĐ-AA đang áp dụng [S1].")
