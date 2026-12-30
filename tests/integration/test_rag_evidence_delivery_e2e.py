"""End-to-end in-process RAG evidence delivery tests (Section 1 & Section 2.3).

Wires the REAL production code paths together without external network/DB:
  RagOrchestrator.ask
    -> DocumentService.search_lexical (lexical SQL scoring wrapper)
    -> fake vector search (Retrieval payload shape)
    -> rrf_fuse_candidates
    -> DocumentService.verify_evidence (real effective_resolver + relation loading)
    -> build_rag_prompts (intercepted at Ollama HTTP boundary!)
    -> parse_llm_answer
    -> ConversationService.save_turn / get_conversation_live
    -> DocumentService.get_document_excerpt

Uses the standard synthetic fixture (100/QĐ-TEST .. 400/QĐ-TEST) plus multi-hop
A <- B <- C, partial clause amendments, restricted supersede, missing amendment
sections, unapproved proposals, duplicate-code ambiguity, and structure-tree lookup.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import importlib
import re
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def _isolated_service_app(service_name: str):
    """Temporarily mount a microservice's `app` package cleanly so multiple services coexist."""
    svc_path = str(ROOT / "backend" / service_name)
    saved_modules = {k: v for k, v in list(sys.modules.items()) if k == "app" or k.startswith("app.")}
    for k in list(saved_modules.keys()):
        sys.modules.pop(k, None)
    sys.path.insert(0, svc_path)
    try:
        yield
    finally:
        for k in list(sys.modules.keys()):
            if k == "app" or k.startswith("app."):
                sys.modules.pop(k, None)
        sys.modules.update(saved_modules)
        if svc_path in sys.path:
            sys.path.remove(svc_path)


with _isolated_service_app("document-service"):
    _doc_schemas = importlib.import_module("app.schemas.document")
    _doc_svc_mod = importlib.import_module("app.services.document_service")
    _doc_eff_mod = importlib.import_module("app.services.effective_resolver")
    DocumentService = _doc_svc_mod.DocumentService
    VerifyEvidenceRequest = _doc_schemas.VerifyEvidenceRequest
    LexicalSearchRequest = _doc_schemas.LexicalSearchRequest

with _isolated_service_app("ai-qa-service"):
    _qa_analyzer_mod = importlib.import_module("app.services.query_analyzer")
    _qa_rag_mod = importlib.import_module("app.services.rag_service")
    RagOrchestrator = _qa_rag_mod.RagOrchestrator
    analyze_query = _qa_analyzer_mod.analyze_query
    rrf_fuse_candidates = _qa_analyzer_mod.rrf_fuse_candidates
    parse_llm_answer = _qa_rag_mod.parse_llm_answer


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _build_full_corpus():
    """Standard 100/QĐ-TEST .. 400/QĐ-TEST fixture WITH real primary sections & structure nodes."""
    now = datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc)
    docs = {
        "d100": {
            "id": "d100", "document_code": "100/QĐ-TEST", "title": "Quy định gốc 100",
            "original_filename": "100_qd_test.pdf", "category": "Quy định", "document_type": "Quy định",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2024-01-01",
            "effective_from": "2024-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
            "source": "Tải lên trực tiếp", "file_size_bytes": 1000, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "created_at": now, "updated_at": now,
        },
        "d200": {
            "id": "d200", "document_code": "200/QĐ-TEST", "title": "Quyết định sửa đổi Điều 2 về học phí",
            "original_filename": "200_qd_test.pdf", "category": "Quyết định", "document_type": "Quyết định",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2025-01-01",
            "effective_from": "2025-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
            "source": "Tải lên trực tiếp", "file_size_bytes": 1000, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "created_at": now, "updated_at": now,
        },
        "d300": {
            "id": "d300", "document_code": "300/QĐ-TEST", "title": "Quyết định sửa đổi Điều 3 tỷ lệ nghỉ",
            "original_filename": "300_qd_test.pdf", "category": "Quyết định", "document_type": "Quyết định",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-01-01",
            "effective_from": "2026-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
            "source": "Tải lên trực tiếp", "file_size_bytes": 1000, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "created_at": now, "updated_at": now,
        },
        "d310": {
            "id": "d310", "document_code": "310/QĐ-TEST", "title": "Quyết định sửa đổi khoản 2 Điều 4",
            "original_filename": "310_qd_test.pdf", "category": "Quyết định", "document_type": "Quyết định",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-06-01",
            "effective_from": "2026-06-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
            "source": "Tải lên trực tiếp", "file_size_bytes": 1000, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "created_at": now, "updated_at": now,
        },
        "d320": {
            "id": "d320", "document_code": "320/TB-TEST", "title": "Thông báo viện dẫn 100 và 200",
            "original_filename": "320_tb_test.pdf", "category": "Thông báo", "document_type": "Thông báo",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-09-01",
            "effective_from": "2026-09-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
            "source": "Tải lên trực tiếp", "file_size_bytes": 1000, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "created_at": now, "updated_at": now,
        },
        "d400": {
            "id": "d400", "document_code": "400/QĐ-TEST", "title": "Quyết định thay thế toàn bộ 100",
            "original_filename": "400_qd_test.pdf", "category": "Quyết định", "document_type": "Quyết định",
            "issuing_body": "Trường Đại học Vinh", "issued_date": "2026-12-01",
            "effective_from": "2027-01-01", "effective_to": None, "validity_mode": "START_ONLY",
            "access_scope": "ALL", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
            "version_number": 1, "active_index_version": 1, "status": "INDEXED",
            "source": "Tải lên trực tiếp", "file_size_bytes": 1000, "needs_ocr": False, "ocr_used": False,
            "citation_count": 0, "created_at": now, "updated_at": now,
        },
    }

    def _sec(did, sid, loc, heading, content, page=1):
        return {
            "id": sid, "stable_section_id": sid, "document_id": did,
            "location": loc, "heading": heading, "display_heading": heading,
            "content": content, "source_kind": "EXTRACTED_TEXT", "version_number": 1,
            "page_number": page, "content_hash": _sha(f"{heading}\n{content}"),
        }

    sections = {
        "d100": [
            _sec("d100", "s100-d1", "Trang 1 · Mục 1", "Điều 1. Đối tượng áp dụng", "Áp dụng cho sinh viên chính quy."),
            _sec("d100", "s100-d2", "Trang 1 · Mục 2", "Điều 2. Mức học phí", "Học phí là 400.000 đồng/tín chỉ."),
            _sec("d100", "s100-d3", "Trang 1 · Mục 3", "Điều 3. Giới hạn nghỉ học", "Sinh viên được nghỉ tối đa 20% số tiết."),
            _sec("d100", "s100-d4", "Trang 2 · Mục 4", "Điều 4. Thi lại và nộp hồ sơ", "1. Sinh viên được thi lại một lần.\n2. Nộp hồ sơ trước 7 ngày làm việc.", page=2),
        ],
        "d200": [
            _sec("d200", "s200-basis", "Trang 1 · Mục 1", "Căn cứ", "Căn cứ Quyết định số 100/QĐ-TEST ngày 01/01/2024."),
            _sec("d200", "s200-d1", "Trang 1 · Mục 2", "Điều 1. Sửa đổi Điều 2", "Sửa đổi Điều 2 của Quyết định số 100/QĐ-TEST: mức học phí mới là 450.000 đồng/tín chỉ từ ngày 01/01/2025."),
        ],
        "d300": [
            _sec("d300", "s300-d1", "Trang 1 · Mục 1", "Điều 1. Sửa đổi Điều 3", "Sửa đổi Điều 3 của Quyết định số 100/QĐ-TEST: sinh viên được nghỉ tối đa 15% số tiết từ ngày 01/01/2026."),
        ],
        "d310": [
            _sec("d310", "s310-d1", "Trang 1 · Mục 1", "Điều 1. Sửa đổi khoản 2 Điều 4", "Sửa đổi khoản 2 Điều 4 của Quyết định số 100/QĐ-TEST: nộp hồ sơ trước 5 ngày làm việc kể từ ngày 01/06/2026."),
        ],
        "d320": [
            _sec("d320", "s320-tb", "Trang 1 · Mục 1", "Thông báo triển khai", "Căn cứ Quyết định số 100/QĐ-TEST và Quyết định số 200/QĐ-TEST, các khoa nhắc sinh viên thực hiện đúng lịch."),
        ],
        "d400": [
            _sec("d400", "s400-d1", "Trang 1 · Mục 1", "Điều 1. Quy định thay thế toàn bộ", "Thay thế toàn bộ Quyết định số 100/QĐ-TEST từ ngày 01/01/2027. Học phí là 500.000 đồng/tín chỉ, nghỉ tối đa 10% số tiết."),
        ],
    }

    structure_nodes = {
        "d100": [
            {"stable_node_id": "n100-d2", "node_type": "ARTICLE", "clause_path": "Điều 2. Mức học phí", "norm_clause_key": "dieu_2", "stable_section_id": "s100-d2", "page_start": 1, "page_end": 1, "node_order": 1},
            {"stable_node_id": "n100-d3", "node_type": "ARTICLE", "clause_path": "Điều 3. Giới hạn nghỉ học", "norm_clause_key": "dieu_3", "stable_section_id": "s100-d3", "page_start": 1, "page_end": 1, "node_order": 2},
            {"stable_node_id": "n100-d4", "node_type": "ARTICLE", "clause_path": "Điều 4. Thi lại và nộp hồ sơ", "norm_clause_key": "dieu_4", "stable_section_id": "s100-d4", "page_start": 2, "page_end": 2, "node_order": 3},
            {"stable_node_id": "n100-d4k1", "parent_stable_node_id": "n100-d4", "node_type": "CLAUSE", "clause_path": "Điều 4 · Khoản 1", "norm_clause_key": "dieu_4.khoan_1", "stable_section_id": "s100-d4", "page_start": 2, "page_end": 2, "node_order": 4},
            {"stable_node_id": "n100-d4k2", "parent_stable_node_id": "n100-d4", "node_type": "CLAUSE", "clause_path": "Điều 4 · Khoản 2", "norm_clause_key": "dieu_4.khoan_2", "stable_section_id": "s100-d4", "page_start": 2, "page_end": 2, "node_order": 5},
        ]
    }

    rels = [
        {"id": "r200-basis", "source_document_id": "d200", "source_stable_section_id": "s200-basis", "target_document_id": "d100", "relation_type": "BASIS", "target_scope": "DOCUMENT", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "effective_from": "2025-01-01", "evidence_excerpt": "Căn cứ Quyết định số 100/QĐ-TEST."},
        {"id": "r200-d2", "source_document_id": "d200", "source_stable_section_id": "s200-d1", "target_document_id": "d100", "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_2", "target_clause_path": "Điều 2", "replacement_text": "450.000 đồng/tín chỉ", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "effective_from": "2025-01-01", "evidence_excerpt": "Sửa đổi Điều 2 của Quyết định số 100/QĐ-TEST."},
        {"id": "r300-d3", "source_document_id": "d300", "source_stable_section_id": "s300-d1", "target_document_id": "d100", "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_3", "target_clause_path": "Điều 3", "replacement_text": "15%", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "effective_from": "2026-01-01", "evidence_excerpt": "Sửa đổi Điều 3 của Quyết định số 100/QĐ-TEST."},
        {"id": "r310-d4k2", "source_document_id": "d310", "source_stable_section_id": "s310-d1", "target_document_id": "d100", "relation_type": "AMENDS", "target_scope": "CLAUSE", "target_norm_clause_key": "dieu_4.khoan_2", "target_clause_path": "Điều 4 · Khoản 2", "replacement_text": "5 ngày làm việc", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "effective_from": "2026-06-01", "evidence_excerpt": "Sửa đổi khoản 2 Điều 4 của Quyết định số 100/QĐ-TEST."},
        {"id": "r320-b1", "source_document_id": "d320", "source_stable_section_id": "s320-tb", "target_document_id": "d100", "relation_type": "BASIS", "target_scope": "DOCUMENT", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "evidence_excerpt": "Căn cứ Quyết định số 100/QĐ-TEST."},
        {"id": "r320-b2", "source_document_id": "d320", "source_stable_section_id": "s320-tb", "target_document_id": "d200", "relation_type": "CITES", "target_scope": "DOCUMENT", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "evidence_excerpt": "và Quyết định số 200/QĐ-TEST."},
        {"id": "r400-sup", "source_document_id": "d400", "source_stable_section_id": "s400-d1", "target_document_id": "d100", "relation_type": "SUPERSEDES", "target_scope": "DOCUMENT", "approval_status": "APPROVED", "resolution_status": "RESOLVED", "effective_from": "2027-01-01", "evidence_excerpt": "Thay thế toàn bộ Quyết định số 100/QĐ-TEST từ ngày 01/01/2027."},
    ]
    return docs, sections, structure_nodes, rels


class InMemoryDocumentRepo:
    def __init__(self, docs, sections, structure_nodes, rels):
        self.docs = docs
        self.sections = sections
        self.structure_nodes = structure_nodes
        self.rels = rels
        self.citations_incremented = []

    def get_document(self, doc_id):
        d = self.docs.get(doc_id)
        return dict(d) if d else None

    def get_documents_by_ids(self, doc_ids):
        return [dict(self.docs[i]) for i in doc_ids if i in self.docs]

    def get_sections(self, doc_id):
        return [dict(s) for s in self.sections.get(doc_id, [])]

    def get_structure_nodes(self, doc_id):
        return [dict(n) for n in self.structure_nodes.get(doc_id, [])]

    def get_relations_for_documents(self, doc_ids):
        wanted = set(doc_ids)
        return [
            dict(r) for r in self.rels
            if r.get("source_document_id") in wanted or r.get("target_document_id") in wanted
        ]

    def get_relations_for_document(self, doc_id):
        return self.get_relations_for_documents([doc_id])

    def increment_citation(self, doc_id):
        self.citations_incremented.append(doc_id)


def _run_rag_with_captured_prompt(
    *,
    repo: InMemoryDocumentRepo,
    question: str,
    today: date,
    explicit_as_of: str | None = None,
    lexical_hits: list[dict] | None = None,
    vector_hits: list[dict] | None = None,
    summary_doc_ids: list[str] | None = None,
    mock_llm_reply: str | Callable[[str], str] = "KHONG_TIM_THAY",
    user_role: str = "EMPLOYEE",
):
    """Execute real RagOrchestrator.ask -> DocumentService.verify_evidence -> build_rag_prompts."""
    doc_svc = DocumentService(repo)
    captured = {"ollama_prompts": [], "verify_payload": None, "saved_turn": None, "verify_response": None}

    async def fake_post(self, url, *args, **kwargs):
        body = kwargs.get("json") or {}
        req = httpx.Request("POST", str(url))
        if "/internal/embed" in str(url):
            return httpx.Response(200, request=req, json={"embeddings": [[0.1, 0.2, 0.3]]})
        if "/internal/documents/search-lexical" in str(url):
            return httpx.Response(200, request=req, json={"allowed_scopes": ["ALL"], "results": lexical_hits or []})
        if "/internal/search" in str(url):
            if body.get("source_kinds") == ["AI_SUMMARY", "METADATA"]:
                hits = [{"document_id": did, "score": 0.85} for did in (summary_doc_ids or [])]
                return httpx.Response(200, request=req, json={"results": hits})
            return httpx.Response(200, request=req, json={"results": vector_hits or []})
        if "/internal/documents/verify-evidence" in str(url):
            captured["verify_payload"] = body
            v_req = VerifyEvidenceRequest(**body)
            v_res = doc_svc.verify_evidence(v_req)
            dumped = v_res.model_dump()
            captured["verify_response"] = dumped
            return httpx.Response(200, request=req, json=dumped)
        if "/api/chat" in str(url):
            captured["ollama_prompts"].append(body.get("messages") or [])
            context = body["messages"][-1]["content"].split("<tai_lieu>")[1].split("</tai_lieu>")[0]
            captured["context"] = context
            reply = mock_llm_reply(context) if callable(mock_llm_reply) else mock_llm_reply
            return httpx.Response(200, request=req, json={"message": {"content": reply}})
        if "/increment-citation" in str(url):
            return httpx.Response(200, request=req, json={"ok": True})
        if "/internal/conversations/turn" in str(url):
            captured["saved_turn"] = body
            return httpx.Response(
                200, request=req,
                json={"conversationId": "conv-1", "title": question[:40], "assistantMessage": body["assistant"]},
            )
        raise AssertionError(f"Unexpected POST url: {url}")

    async def fake_get(self, url, *args, **kwargs):
        req = httpx.Request("GET", str(url))
        if "/internal/settings" in str(url):
            return httpx.Response(200, request=req, json={
                "aiBehavior": {"strictness": "strict", "tone": "formal", "alwaysShowCitations": True},
                "ragConfig": {"topK": 5, "scoreThreshold": 0.30, "relativeScoreRatio": 0.72, "maxContextChunks": 3, "maxCitations": 3},
                "branding": {"orgName": "Trường Đại học Vinh", "assistantDisplayName": "KnowDesk AI"},
            })
        return httpx.Response(200, request=req, json={})

    user = SimpleNamespace(id="u-emp", role=user_role, department="Phòng Đào tạo", department_code="PHONG_DAO_TAO")
    orch = RagOrchestrator()

    async def _go():
        with patch.object(_qa_analyzer_mod, "business_today", return_value=today), \
             patch.object(_qa_rag_mod.httpx.AsyncClient, "post", new=fake_post), \
             patch.object(_qa_rag_mod.httpx.AsyncClient, "get", new=fake_get):
            return await orch.ask(question=question, conversation_id=None, user=user, as_of=explicit_as_of)

    result = asyncio.run(_go())
    prompt_text = ""
    if captured["ollama_prompts"]:
        prompt_text = "\n".join(m.get("content", "") for m in captured["ollama_prompts"][0])
    captured["prompt_text"] = prompt_text
    captured["result"] = result
    return captured


def _vec_hit(doc_id: str, sec: dict, score: float = 0.90) -> dict:
    return {
        "document_id": doc_id,
        "doc_title": doc_id,
        "category": "Quy định",
        "access_scope": "ALL",
        "chunk_id": f"{doc_id}:c:{sec['id']}",
        "section_id": sec["id"],
        "stable_section_id": sec["stable_section_id"],
        "document_version": 1,
        "index_version": 1,
        "source_kind": sec["source_kind"],
        "workflow_status": "PUBLISHED",
        "review_status": "APPROVED",
        "location": sec["location"],
        "heading": sec["heading"],
        "content": sec["content"],
        "page_number": sec.get("page_number", 1),
        "score": score,
    }


def test_case1_2024_07_30_returns_original_100_400k():
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Ngày 30/07/2024 mức học phí là bao nhiêu?",
        today=date(2024, 7, 30),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Mức học phí là 400.000 đồng/tín chỉ [S1].",
    )
    assert "400.000 đồng/tín chỉ" in cap["prompt_text"]
    assert "450.000" not in cap["prompt_text"]
    assert cap["saved_turn"]["assistant"]["answerStatus"] == "VERIFIED"
    assert cap["saved_turn"]["assistant"]["citations"][0]["docId"] == "d100"


def test_case2_2026_12_31_loads_amendment_200_primary_section():
    """CRITICAL REPRODUCTION: initial hit ONLY has d100 Điều 2 (400.000)."""
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Mức học phí hiện nay là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
    )
    assert "450.000 đồng/tín chỉ" in cap["prompt_text"], f"Missing 450.000 from d200! Prompt:\n{cap['prompt_text']}"
    assert "200/QĐ-TEST" in cap["prompt_text"]
    assert cap["saved_turn"]["assistant"]["answerStatus"] == "VERIFIED"
    assert any(c["docId"] == "d200" for c in cap["saved_turn"]["assistant"]["citations"])


def test_case3_2027_01_01_uses_400_500k_and_never_inherits_removed_clause():
    """CRITICAL REPRODUCTION: initial hit ONLY has d100 Điều 2 on 01/01/2027."""
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Ngày 01/01/2027 mức học phí là bao nhiêu?",
        today=date(2027, 1, 1),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Từ ngày 01/01/2027 mức học phí là 500.000 đồng/tín chỉ theo 400/QĐ-TEST [S1].",
    )
    assert "500.000 đồng/tín chỉ" in cap["prompt_text"], f"Missing 500.000 from d400! Prompt:\n{cap['prompt_text']}"
    assert "400.000 đồng/tín chỉ" not in cap["prompt_text"]
    assert any(c["docId"] == "d400" for c in cap["saved_turn"]["assistant"]["citations"])

    # Uninherited clause check: 'thi lại' is omitted in d400 -> MUST refuse / insufficient evidence!
    cap_retake = _run_rag_with_captured_prompt(
        repo=repo,
        question="Ngày 01/01/2027 sinh viên được thi lại mấy lần?",
        today=date(2027, 1, 1),
        vector_hits=[_vec_hit("d100", sections["d100"][3], score=0.90)],
        mock_llm_reply="KHONG_TIM_THAY",
    )
    assert "được thi lại một lần" not in cap_retake["prompt_text"]
    assert cap_retake["saved_turn"]["assistant"]["answerStatus"] == "INSUFFICIENT_EVIDENCE"


def test_case4_dual_lane_lexical_4_5_vs_vector_0_94_preserves_amendment_200():
    """CRITICAL REPRODUCTION: lexical score 4.5 MUST NOT drop vector hit 0.94."""
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    lex_d100 = {**_vec_hit("d100", sections["d100"][1], score=4.5), "exact_match": True}
    vec_d200 = _vec_hit("d200", sections["d200"][1], score=0.94)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí theo 100/QĐ-TEST hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        lexical_hits=[lex_d100],
        vector_hits=[vec_d200],
        mock_llm_reply="TOM_TAT: Mức học phí hiện hành là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
    )
    assert "450.000 đồng/tín chỉ" in cap["prompt_text"], f"Vector hit d200 was dropped! Prompt:\n{cap['prompt_text']}"
    assert any(c["docId"] == "d200" for c in cap["saved_turn"]["assistant"]["citations"])


def test_case5_multihop_chain_A_amended_by_B_amended_by_C_and_restricted_C():
    """CRITICAL REPRODUCTION: initial hit only finds A; C amends B which amends A."""
    docs, sections, nodes, rels = _build_full_corpus()
    docs["dC"] = {
        **docs["d200"], "id": "dC", "document_code": "250/QĐ-TEST",
        "title": "Sửa đổi 200/QĐ-TEST tăng học phí lên 480.000",
        "issued_date": "2026-03-01", "effective_from": "2026-03-01",
    }
    sections["dC"] = [
        {
            "id": "sC-d1", "stable_section_id": "sC-d1", "document_id": "dC",
            "location": "Trang 1 · Mục 1", "heading": "Điều 1. Sửa đổi Điều 1 của 200/QĐ-TEST",
            "display_heading": "Điều 1. Sửa đổi Điều 1 của 200/QĐ-TEST",
            "content": "Sửa đổi Điều 1 của Quyết định số 200/QĐ-TEST: mức học phí mới là 480.000 đồng/tín chỉ từ ngày 01/03/2026.",
            "source_kind": "EXTRACTED_TEXT", "version_number": 1, "page_number": 1,
            "content_hash": _sha("c"),
        }
    ]
    rels.append({
        "id": "rC-B", "source_document_id": "dC", "source_stable_section_id": "sC-d1",
        "target_document_id": "d200", "relation_type": "AMENDS", "target_scope": "CLAUSE",
        "target_norm_clause_key": "dieu_1", "target_clause_path": "Điều 1",
        "replacement_text": "480.000 đồng/tín chỉ", "approval_status": "APPROVED",
        "resolution_status": "RESOLVED", "effective_from": "2026-03-01",
        "evidence_excerpt": "Sửa đổi Điều 1 của Quyết định số 200/QĐ-TEST.",
    })
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện hành là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Học phí là 480.000 đồng/tín chỉ theo 250/QĐ-TEST [S1].",
    )
    assert "480.000 đồng/tín chỉ" in cap["prompt_text"], f"Multi-hop C missing! Prompt:\n{cap['prompt_text']}"
    assert "250/QĐ-TEST" in cap["prompt_text"]

    # If C becomes ADMIN_ONLY, employee MUST NOT get stale 400.000 or 450.000, nor see 250/QĐ-TEST!
    docs["dC"]["access_scope"] = "ADMIN_ONLY"
    cap_res = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện hành là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        user_role="EMPLOYEE",
    )
    assert "250/QĐ-TEST" not in cap_res["prompt_text"]
    assert "480.000" not in cap_res["prompt_text"]
    assert cap_res["saved_turn"]["assistant"]["answerStatus"] == "INSUFFICIENT_EVIDENCE"


def test_case6_partial_clause_amendment_keeps_clause1_and_loads_310_plus_future_check():
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Ngày 01/06/2026 tôi được thi lại mấy lần và hạn nộp hồ sơ là bao nhiêu?",
        today=date(2026, 6, 1),
        vector_hits=[_vec_hit("d100", sections["d100"][3], score=0.90)],
        mock_llm_reply="TOM_TAT: Được thi lại một lần [S1] và nộp hồ sơ trước 5 ngày làm việc [S2].",
    )
    assert "thi lại một lần" in cap["prompt_text"]
    assert "5 ngày làm việc" in cap["prompt_text"]
    assert "310/QĐ-TEST" in cap["prompt_text"]

    # Applicability check for future-effective signed document 400 on 31/12/2026
    cap_fut = _run_rag_with_captured_prompt(
        repo=repo,
        question="Quyết định ký ngày 01/12/2026 đã áp dụng chưa?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d400", sections["d400"][0], score=0.88)],
        mock_llm_reply="TOM_TAT: Quyết định 400/QĐ-TEST ký ngày 01/12/2026 chưa áp dụng, hiệu lực từ ngày 01/01/2027 [S1].",
    )
    assert "400/QĐ-TEST" in cap_fut["prompt_text"]
    assert "CHƯA" in cap_fut["prompt_text"].upper()


def test_case7_missing_amendment_section_unapproved_and_historical_comparison():
    docs, sections, nodes, rels = _build_full_corpus()
    # Remove d200's primary sections to simulate missing amending evidence in DB
    sections["d200"] = []
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap_miss = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
    )
    assert "400.000 đồng/tín chỉ" not in cap_miss["prompt_text"]
    assert cap_miss["saved_turn"]["assistant"]["answerStatus"] == "INSUFFICIENT_EVIDENCE"

    # Restore d200 & test historical comparison keeps BOTH d100 (historical) and d200 (amendment)
    docs, sections, nodes, rels = _build_full_corpus()
    repo2 = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap_hist = _run_rag_with_captured_prompt(
        repo=repo2,
        question="Điều 2 bản gốc nói gì, sau đó đổi ra sao?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Bản gốc 100/QĐ-TEST quy định 400.000 đồng/tín chỉ [S1], sau đó 200/QĐ-TEST sửa thành 450.000 đồng/tín chỉ [S2].",
    )
    assert "400.000 đồng/tín chỉ" in cap_hist["prompt_text"]
    assert "450.000 đồng/tín chỉ" in cap_hist["prompt_text"]
    assert cap_hist["saved_turn"]["assistant"]["answerStatus"] == "VERIFIED"

    # Test unapproved PROPOSED relation does NOT displace active d100 text
    docs3, sections3, nodes3, rels3 = _build_full_corpus()
    for r in rels3:
        if r["id"] == "r200-d2":
            r["approval_status"] = "PROPOSED"
    repo3 = InMemoryDocumentRepo(docs3, sections3, nodes3, rels3)
    cap_prop = _run_rag_with_captured_prompt(
        repo=repo3,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections3["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Theo quy định đã duyệt 100/QĐ-TEST, học phí là 400.000 đồng/tín chỉ [S1].",
    )
    assert "400.000 đồng/tín chỉ" in cap_prop["prompt_text"]
    assert "450.000" not in cap_prop["prompt_text"]


def test_case8_ambiguous_duplicate_codes_do_not_override_until_resolved_and_approved():
    docs, sections, nodes, rels = _build_full_corpus()
    # Two documents share duplicate code 200/QĐ-TEST; relation stays AMBIGUOUS + PROPOSED
    docs["d200b"] = {
        **docs["d200"],
        "id": "d200b",
        "title": "Quyết định trùng mã 200 bản khác",
        "issued_date": "2025-02-01",
    }
    sections["d200b"] = [
        {
            "id": "s200b-d1", "stable_section_id": "s200b-d1", "document_id": "d200b",
            "location": "Trang 1 · Mục 1", "heading": "Điều 1. Sửa đổi Điều 2",
            "display_heading": "Điều 1. Sửa đổi Điều 2",
            "content": "Sửa đổi Điều 2: mức học phí là 470.000 đồng/tín chỉ từ ngày 01/02/2025.",
            "source_kind": "EXTRACTED_TEXT", "version_number": 1, "page_number": 1,
            "content_hash": _sha("200b"),
        }
    ]
    for r in rels:
        if r["id"] == "r200-d2":
            r["target_document_id"] = None
            r["resolution_status"] = "AMBIGUOUS"
            r["approval_status"] = "PROPOSED"
            r["candidate_target_ids"] = ["d200", "d200b"]
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap_amb = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Theo quy định 100/QĐ-TEST, học phí là 400.000 đồng/tín chỉ [S1].",
    )
    assert "400.000 đồng/tín chỉ" in cap_amb["prompt_text"]
    assert "450.000" not in cap_amb["prompt_text"]
    assert "470.000" not in cap_amb["prompt_text"]

    # After disambiguating & approving the specific target, amendment takes effect
    for r in rels:
        if r["id"] == "r200-d2":
            r["target_document_id"] = "d100"
            r["resolution_status"] = "RESOLVED"
            r["approval_status"] = "APPROVED"
            r["candidate_target_ids"] = []
    cap_res = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Học phí hiện nay là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
    )
    assert "450.000 đồng/tín chỉ" in cap_res["prompt_text"]
    assert cap_res["saved_turn"]["assistant"]["answerStatus"] == "VERIFIED"


def test_case9_multiclause_compound_query_delivers_both_200_and_300_amendments():
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí ở Điều 2 và tỷ lệ nghỉ tối đa ở Điều 3 hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[
            _vec_hit("d100", sections["d100"][1], score=0.92),
            _vec_hit("d100", sections["d100"][2], score=0.90),
        ],
        mock_llm_reply=(
            "TOM_TAT: Học phí hiện nay là 450.000 đồng/tín chỉ [S1] và được nghỉ tối đa 15% số tiết [S2].\n"
            "- Điều 2 theo 200/QĐ-TEST: 450.000 đồng/tín chỉ [S1].\n"
            "- Điều 3 theo 300/QĐ-TEST: tối đa 15% số tiết [S2]."
        ),
    )
    assert "450.000 đồng/tín chỉ" in cap["prompt_text"]
    assert "200/QĐ-TEST" in cap["prompt_text"]
    assert "15% số tiết" in cap["prompt_text"]
    assert "300/QĐ-TEST" in cap["prompt_text"]
    assert cap["saved_turn"]["assistant"]["answerStatus"] == "VERIFIED"
    cited_docs = {c["docId"] for c in cap["saved_turn"]["assistant"]["citations"]}
    assert {"d200", "d300"}.issubset(cited_docs)


def test_case10_non_impact_basis_cites_never_invalidate_base_document():
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Ngày 30/07/2024 học phí và đối tượng áp dụng theo 100/QĐ-TEST là gì?",
        today=date(2024, 7, 30),
        vector_hits=[
            _vec_hit("d100", sections["d100"][0], score=0.90),
            _vec_hit("d100", sections["d100"][1], score=0.92),
        ],
        mock_llm_reply="TOM_TAT: Áp dụng cho sinh viên chính quy [S2], học phí 400.000 đồng/tín chỉ [S1].",
    )
    assert "400.000 đồng/tín chỉ" in cap["prompt_text"]
    assert "320/TB-TEST" not in cap["prompt_text"]
    assert cap["saved_turn"]["assistant"]["answerStatus"] == "VERIFIED"


def _reload(saved_assistant):
    # Roundtrip through ConversationService.to_message_dto (simulating DB reload)
    with _isolated_service_app("conversation-service"):
        conv_svc_mod = importlib.import_module("app.services.conversation_service")
        return conv_svc_mod.to_message_dto({
            "id": "m-1",
            "role": "assistant",
            "grounded": saved_assistant["grounded"],
            "answer_status": saved_assistant["answerStatus"],
            "as_of_date": saved_assistant["asOfDate"],
            "hide_citations_ui": False,
            "verification_meta": saved_assistant.get("verificationMeta") or {},
            "badge_label": saved_assistant["badgeLabel"],
            "lead": saved_assistant["lead"],
            "summary": saved_assistant["summary"],
            "bullets": saved_assistant["bullets"],
            "citations": saved_assistant["citations"],
        })


def test_case11_reloaded_citation_roundtrip_resolves_exact_excerpt_and_rejects_hallucinated_date():
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    doc_svc = DocumentService(repo)
    cap = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Mức học phí hiện nay là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
    )
    saved_assistant = cap["saved_turn"]["assistant"]
    assert saved_assistant["answerStatus"] == "VERIFIED"
    assert saved_assistant["citations"]

    dto = _reload(saved_assistant)
    cit = dto.citations[0]
    assert cit.docId == "d200"
    assert cit.documentCode == "200/QĐ-TEST"
    assert cit.stableSectionId == "s200-d1"
    assert cit.contentHash == sections["d200"][1]["content_hash"]

    user = SimpleNamespace(id="u-emp", email="e@v.vn", full_name="NV", role="EMPLOYEE", department="Phòng Đào tạo", department_code="PHONG_DAO_TAO")
    exc_resp = doc_svc.get_document_excerpt(
        cit.docId,
        user,
        section_id=cit.stableSectionId,
        content_hash=cit.contentHash,
        expected_version=cit.documentVersion,
    )
    assert "450.000 đồng/tín chỉ" in exc_resp.content
    assert exc_resp.versionMismatch is False

    # Verify hallucinated date NOT in content or metadata is still strictly rejected!
    cap_bad_date = _run_rag_with_captured_prompt(
        repo=repo,
        question="Học phí hiện nay là bao nhiêu?",
        today=date(2026, 12, 31),
        vector_hits=[_vec_hit("d100", sections["d100"][1], score=0.92)],
        mock_llm_reply="TOM_TAT: Từ ngày 09/09/2029 mức học phí là 450.000 đồng/tín chỉ [S1].",
    )
    assert cap_bad_date["saved_turn"]["assistant"]["answerStatus"] == "INSUFFICIENT_EVIDENCE"


def test_current_fee_when_only_amending_section_is_retrieved():
    docs, sections, nodes, rels = _build_full_corpus()
    cap = _run_rag_with_captured_prompt(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels),
        today=date(2027, 1, 1),
        question="Ngày 01/01/2027 mức học phí là bao nhiêu?",
        vector_hits=[_vec_hit("d200", sections["d200"][1], score=0.94)],
        mock_llm_reply="TOM_TAT: Ngày 01/01/2027 mức học phí là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
    )
    msg = cap["saved_turn"]["assistant"]
    assert not (msg["answerStatus"] == "VERIFIED" and "450.000" in msg["lead"])
    assert "500.000 đồng/tín chỉ" in cap["prompt_text"]


def test_future_doc_cannot_be_verified_as_active_today():
    docs, sections, nodes, rels = _build_full_corpus()
    cap = _run_rag_with_captured_prompt(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels),
        today=date(2026, 12, 31),
        question="Quyết định ký ngày 01/12/2026 đã áp dụng chưa?",
        vector_hits=[_vec_hit("d400", sections["d400"][0], score=0.88)],
        mock_llm_reply="TOM_TAT: Quyết định 400/QĐ-TEST đã có hiệu lực [S1].",
    )
    msg = cap["saved_turn"]["assistant"]
    assert not (msg["answerStatus"] == "VERIFIED" and
                "400/QĐ-TEST đã có hiệu lực" in msg["lead"])


def _source(context, did):
    match = re.search(rf"^\[S\d+\] Tài liệu:[^\n]*Mã VB: {did[1:]}/QĐ-TEST", context, re.M)
    return match.group().split()[0] if match else None


def _answer(cap):
    saved = cap["saved_turn"]["assistant"]
    assert cap["result"]["assistantMessage"] == saved
    assert _reload(saved).answerStatus == saved["answerStatus"]
    return saved


@pytest.mark.parametrize(("day", "ids", "expected", "fee"), [
    (date(2024, 7, 30), ("d100",), "d100", "400.000"),
    (date(2026, 12, 31), ("d100",), "d200", "450.000"),
    (date(2026, 12, 31), ("d200",), "d200", "450.000"),
    *((date(2027, 1, 1), ids, "d400", "500.000") for ids in (
        ("d100",), ("d200",), ("d100", "d200"), ("d200", "d400"), ("d400", "d200"),
        ("d400", "d100", "d200"), ("d200", "d100", "d400"),
    )),
])
@pytest.mark.parametrize("lane", ["vector", "lexical", "both"])
def test_fee_as_of_all_paths(day, ids, expected, fee, lane):
    docs, sections, nodes, rels = _build_full_corpus()
    hits = [_vec_hit(did, sections[did][0 if did == "d400" else 1], 0.94) for did in ids]
    args = dict(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2027, 2, 1),
        question=f"Ngày {day:%d/%m/%Y} mức học phí là bao nhiêu?",
        vector_hits=hits if lane != "lexical" else [],
        lexical_hits=[{**h, "score": 4.5, "exact_match": True} for h in reversed(hits)] if lane != "vector" else [],
    )
    def correct(ctx):
        return f"TOM_TAT: Học phí là {fee} đồng/tín chỉ theo {docs[expected]['document_code']} {_source(ctx, expected)}."

    cap = _run_rag_with_captured_prompt(**args, mock_llm_reply=correct)
    msg = _answer(cap)
    assert msg["answerStatus"] == "VERIFIED" and fee in msg["lead"]
    assert msg["asOfDate"] == day.isoformat()
    assert [c["docId"] for c in msg["citations"]] == [expected]
    assert fee in msg["citations"][0]["excerpt"]
    assert f"{fee} đồng/tín chỉ" in cap["context"]
    assert [c["document_id"] for c in cap["verify_response"]["verified_chunks"]] == [expected]
    if expected == "d400":
        def stale(ctx):
            ref = _source(ctx, "d200") or _source(ctx, "d400")
            return f"TOM_TAT: Mức học phí {_source(ctx, 'd400')}.\n- Hiện nay là 450.000 đồng/tín chỉ {ref}."

        wrong = _run_rag_with_captured_prompt(**args, mock_llm_reply=stale)
        rejected = _answer(wrong)
        assert rejected["answerStatus"] != "VERIFIED"
        assert "450.000" not in wrong["context"] and "400.000" not in wrong["context"]
        assert "450.000" not in str([rejected["lead"], rejected["bullets"], rejected["citations"]])


def test_outgoing_resolver_keeps_independent_source_and_follows_only_approved_resolved_edges():
    docs, sections, nodes, rels = _build_full_corpus()
    repo = InMemoryDocumentRepo(docs, sections, nodes, rels)
    req = _doc_schemas.ResolveEffectiveRequest(
        user_role="EMPLOYEE", document_ids=["d200"], as_of_date="2027-01-01", clause_key="dieu_2",
    )
    states = DocumentService(repo).resolve_effective(req)["doc_states"]
    assert states["d100"]["superseded_by"][0]["by_document_id"] == "d400"
    assert states["d100"]["active_clause_changes"] == []
    assert states["d200"]["effective_status"] == "ACTIVE"
    independent = {**sections["d200"][0], "id": "ind", "stable_section_id": "ind",
                   "heading": "Điều 9", "content": "Hồ sơ lưu trong 8 tháng."}
    sections["d200"].append(independent)
    cap = _run_rag_with_captured_prompt(
        repo=repo, today=date(2027, 1, 1), question="Thời hạn lưu hồ sơ?",
        vector_hits=[_vec_hit("d200", independent)],
        mock_llm_reply="TOM_TAT: Hồ sơ lưu 8 tháng [S1].",
    )
    assert _answer(cap)["answerStatus"] == "VERIFIED"
    assert _answer(cap)["citations"][0]["docId"] == "d200"
    assert "500.000" not in cap["context"]
    req.document_ids = ["d320"]
    assert set(DocumentService(repo).resolve_effective(req)["doc_states"]) == {"d320"}
    req.document_ids = ["d200"]
    for field, value in (("approval_status", "PROPOSED"), ("resolution_status", "AMBIGUOUS"),
                         ("resolution_status", "STALE_EVIDENCE"), ("relation_type", "CITES")):
        repo.rels = [{**r, field: value} if r["id"] == "r400-sup" else r for r in rels]
        assert not DocumentService(repo).resolve_effective(req)["doc_states"]["d100"]["superseded_by"]


@pytest.mark.parametrize("fault", ["hidden", "hidden_base", "missing", "no_text", "conflict", "cycle", "depth"])
def test_unsafe_amendment_path_never_verifies_old_price_or_leaks(fault):
    docs, sections, nodes, rels = _build_full_corpus()
    hits = [_vec_hit("d200", sections["d200"][1])]
    if fault == "hidden":
        docs["d400"]["access_scope"] = "ADMIN_ONLY"
        hits.append(_vec_hit("d400", sections["d400"][0]))
    elif fault == "hidden_base":
        docs["d100"]["access_scope"] = "ADMIN_ONLY"
    elif fault == "missing":
        docs.pop("d400")
    elif fault == "no_text":
        sections["d400"] = []
    elif fault == "cycle":
        rels.append({**rels[-1], "id": "cycle", "source_document_id": "d100", "target_document_id": "d400"})
    elif fault == "conflict":
        rels.append({**rels[-1], "id": "other", "source_document_id": "d300"})
    else:
        previous = "d400"
        for i in range(7):
            did = f"successor-{i}"
            docs[did] = {**docs["d400"], "id": did}
            rels.append({**rels[-1], "id": f"edge-{i}", "source_document_id": did, "target_document_id": previous})
            previous = did
    cap = _run_rag_with_captured_prompt(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2027, 1, 1),
        question="Học phí hiện nay là bao nhiêu?", vector_hits=hits,
        mock_llm_reply="TOM_TAT: Mức học phí là 450.000 đồng/tín chỉ [S1].",
    )
    assert _answer(cap)["answerStatus"] != "VERIFIED"
    if fault == "conflict":
        assert cap["verify_response"]["conflict_groups"]
    if fault == "depth":
        assert cap["verify_response"]["chain_truncated"]
    if fault in {"hidden", "hidden_base"}:
        did = "d400" if fault == "hidden" else "d100"
        output = str([cap["verify_response"], cap["prompt_text"], cap["result"], cap["saved_turn"]])
        for marker in (did, docs[did]["document_code"], docs[did]["title"], sections[did][0]["content"]):
            assert marker not in output


def test_historical_fees_keep_dates_sources_and_reject_swapped_citations():
    docs, sections, nodes, rels = _build_full_corpus()
    args = dict(repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2027, 1, 1),
                question="So sánh học phí ngày 31/12/2026 và ngày 01/01/2027",
                vector_hits=[_vec_hit("d200", sections["d200"][1]), _vec_hit("d400", sections["d400"][0])])

    def reply(ctx, swap=False):
        old, new = (_source(ctx, did) for did in ("d200", "d400"))
        assert old and new and old != new
        return (f"TOM_TAT: Ngày 31/12/2026 là 450.000 đồng/tín chỉ {new if swap else old}, "
                f"ngày 01/01/2027 là 500.000 đồng/tín chỉ {old if swap else new}.")

    good = _answer(_run_rag_with_captured_prompt(**args, mock_llm_reply=reply))
    assert good["answerStatus"] == "VERIFIED"
    assert [c["docId"] for c in good["citations"]] == ["d200", "d400"]
    assert "31/12/2026" in good["lead"] and "01/01/2027" in good["lead"]
    bad = _answer(_run_rag_with_captured_prompt(**args, mock_llm_reply=lambda ctx: reply(ctx, True)))
    assert bad["answerStatus"] != "VERIFIED"


@pytest.mark.parametrize(("as_of", "claim", "ok"), [
    ("2026-12-31", "đã có hiệu lực", False), ("2026-12-31", "chưa có hiệu lực", True),
    ("2026-12-31", "đã áp dụng", False), ("2026-12-31", "chưa áp dụng", True),
    ("2027-01-01", "đã áp dụng", True), ("2027-01-01", "chưa áp dụng", False),
    ("2027-01-01", "đã có hiệu lực", True), ("2027-01-01", "chưa có hiệu lực", False),
    ("2027-01-31", "còn hiệu lực", True), ("2027-02-01", "đã hết hạn", True),
    ("2027-02-01", "chưa áp dụng", False), ("2027-02-01", "đã có hiệu lực", False),
    ("2026-12-31", "chưa áp dụng, hiệu lực từ ngày 01/12/2026", False),
    ("2026-12-31", "ký ngày 01/01/2027, chưa áp dụng", False),
    ("2026-12-31", "chưa áp dụng, hiệu lực từ ngày 2029-01-01", False),
    ("2026-12-31", "chưa áp dụng [S1].\n- Đã có hiệu lực", False),
    ("2026-12-31", "chưa áp dụng, mức phí 999.000 đồng", False),
])
def test_applicability_conclusions_are_checked_in_lead_bullets_and_reload(as_of, claim, ok):
    docs, sections, nodes, rels = _build_full_corpus()
    docs["d400"]["effective_to"] = "2027-01-31"
    cap = _run_rag_with_captured_prompt(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2027, 4, 1),
        question=f"Tại ngày {date.fromisoformat(as_of):%d/%m/%Y}, quyết định ký ngày 01/12/2026 đã áp dụng chưa?",
        vector_hits=[_vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=f"TOM_TAT: Quyết định 400/QĐ-TEST {claim} [S1].",
    )
    msg = _answer(cap)
    assert msg["asOfDate"] == as_of
    assert (msg["answerStatus"] == "VERIFIED") is ok, msg
    if ok:
        assert claim in msg["lead"] and _reload(msg).citations[0].docId == "d400"
    else:
        assert not msg["grounded"] and claim not in msg["lead"]


def test_simple_applicability_fallback_is_cited_and_requires_known_dates():
    docs, sections, nodes, rels = _build_full_corpus()
    args = dict(repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2026, 12, 31),
                question="Quyết định ký ngày 01/12/2026 đã áp dụng chưa?",
                vector_hits=[_vec_hit("d400", sections["d400"][0])])
    saved = _answer(_run_rag_with_captured_prompt(**args))
    dto = _reload(saved)
    assert dto.answerStatus == "VERIFIED" and dto.citations[0].docId == "d400"
    assert dto.lead == saved["lead"] and "chưa có hiệu lực" in dto.lead and "2027-01-01" in dto.lead
    docs["d400"].update(effective_from=None, validity_mode="UNKNOWN")
    for reply in ("KHONG_TIM_THAY", "TOM_TAT: Đã có hiệu lực [S1].", "TOM_TAT: Chưa áp dụng [S1]."):
        assert _answer(_run_rag_with_captured_prompt(**args, mock_llm_reply=reply))["answerStatus"] != "VERIFIED"


def test_dated_history_never_uses_old_rate_on_replacement_day():
    docs, sections, nodes, rels = _build_full_corpus()
    cap = _run_rag_with_captured_prompt(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2026, 12, 31),
        question="So sánh học phí ngày 31/12/2026 và ngày 01/01/2027",
        vector_hits=[_vec_hit("d200", sections["d200"][1]), _vec_hit("d400", sections["d400"][0])],
        mock_llm_reply=lambda ctx: f"TOM_TAT: Ngày 01/01/2027 là 450.000 đồng/tín chỉ {_source(ctx, 'd200')}.",
    )
    assert "450.000" in cap["context"] and "500.000" in cap["context"]
    assert _answer(cap)["answerStatus"] == "INSUFFICIENT_EVIDENCE"


def test_partial_amendment_cannot_prove_replaced_deadline():
    docs, sections, nodes, rels = _build_full_corpus()
    args = dict(repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2026, 6, 1),
                question="Thi lại mấy lần và hạn nộp hồ sơ là bao nhiêu?",
                vector_hits=[_vec_hit("d310", sections["d310"][0])])
    wrong = _run_rag_with_captured_prompt(
        **args, mock_llm_reply=lambda ctx: f"TOM_TAT: Hạn nộp trước 7 ngày làm việc {_source(ctx, 'd100')}.",
    )
    assert _answer(wrong)["answerStatus"] != "VERIFIED"
    good = _run_rag_with_captured_prompt(
        **args, mock_llm_reply=lambda ctx: (
            f"TOM_TAT: Thi lại một lần {_source(ctx, 'd100')}, nộp trước 5 ngày làm việc {_source(ctx, 'd310')}."
        ),
    )
    assert _answer(good)["answerStatus"] == "VERIFIED"
    assert {c["docId"] for c in _answer(good)["citations"]} == {"d100", "d310"}


def test_stale_index_hit_without_primary_section_is_not_proof():
    docs, sections, nodes, rels = _build_full_corpus()
    hits = [_vec_hit("d200", sections["d200"][1]), _vec_hit("d400", sections["d400"][0])]
    sections["d400"] = []
    cap = _run_rag_with_captured_prompt(
        repo=InMemoryDocumentRepo(docs, sections, nodes, rels), today=date(2027, 1, 1),
        question="Học phí hiện nay là bao nhiêu?", vector_hits=hits,
        mock_llm_reply="TOM_TAT: Học phí là 500.000 đồng/tín chỉ [S1].",
    )
    assert _answer(cap)["answerStatus"] != "VERIFIED"
    assert not cap["verify_response"]["verified_chunks"]
