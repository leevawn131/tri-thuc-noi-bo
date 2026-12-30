#!/usr/bin/env python3
"""End-to-end synthetic RAG evaluation harness for KnowDesk AI.

Runs EVERY case through the REAL pipeline:
  RagOrchestrator.ask -> rrf_fuse_candidates -> DocumentService.verify_evidence
  (multi-hop relations + structure tree + RBAC + date guards) -> build_rag_prompts
  -> LLM boundary (deterministic mock by default, OR real local Ollama with --with-local-ollama)
  -> parse_llm_answer -> server-resolved citations & answerStatus.

NO hardcoded doc_hits += 1 and NO bypassing verify_evidence!
Results strictly belong to the synthetic 100/QĐ-TEST..400/QĐ-TEST + Article 15 fixture
and MUST NOT be reported as live 667-doc store accuracy.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date
import json
from pathlib import Path
import statistics
import sys
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tests.integration.test_rag_evidence_delivery_e2e as e2e_mod

_ORIG_ASYNC_POST = httpx.AsyncClient.post


def _run_case_real_pipeline(
    case: dict[str, Any],
    *,
    docs: dict[str, dict],
    sections: dict[str, list[dict]],
    nodes: dict[str, list[dict]],
    rels: list[dict],
    with_local_ollama: bool,
    ollama_url: str,
    ollama_model: str,
) -> dict[str, Any]:
    repo = e2e_mod.InMemoryDocumentRepo(docs, sections, nodes, rels)
    doc_svc = e2e_mod.DocumentService(repo)
    captured: dict[str, Any] = {"prompts": [], "model_calls": 0, "saved": None}

    async def fake_post(self, url, *args, **kwargs):
        body = kwargs.get("json") or {}
        req = httpx.Request("POST", str(url))
        u = str(url)
        if "/internal/embed" in u:
            return httpx.Response(200, request=req, json={"embeddings": [[0.1, 0.2, 0.3]]})
        if "/internal/documents/search-lexical" in u:
            return httpx.Response(200, request=req, json={"allowed_scopes": ["ALL"], "results": case.get("lex_hits") or []})
        if "/internal/search" in u:
            if body.get("source_kinds") == ["AI_SUMMARY", "METADATA"]:
                return httpx.Response(
                    200,
                    request=req,
                    json={"results": [{"document_id": did, "score": 0.85} for did in (case.get("summary_ids") or [])]},
                )
            return httpx.Response(200, request=req, json={"results": case.get("vec_hits") or []})
        if "/internal/documents/verify-evidence" in u:
            v_req = e2e_mod.VerifyEvidenceRequest(**body)
            v_res = doc_svc.verify_evidence(v_req)
            return httpx.Response(200, request=req, json=v_res.model_dump())
        if "/api/chat" in u:
            captured["prompts"].append(body.get("messages") or [])
            captured["model_calls"] += 1
            if with_local_ollama:
                real_body = dict(body)
                real_body["model"] = ollama_model
                if "qwen3" in ollama_model.lower():
                    real_body["think"] = False
                async with httpx.AsyncClient(timeout=180.0) as real_client:
                    r = await _ORIG_ASYNC_POST(real_client, f"{ollama_url.rstrip('/')}/api/chat", json=real_body)
                    return httpx.Response(r.status_code, request=req, json=r.json())
            return httpx.Response(200, request=req, json={"message": {"content": case.get("mock_reply", "KHONG_TIM_THAY")}})
        if "/increment-citation" in u:
            return httpx.Response(200, request=req, json={"ok": True})
        if "/internal/conversations/turn" in u:
            captured["saved"] = body["assistant"]
            return httpx.Response(200, request=req, json={"conversationId": "bench-conv", "title": case["id"], "assistantMessage": body["assistant"]})
        raise AssertionError(f"Unexpected URL: {u}")

    async def fake_get(self, url, *args, **kwargs):
        req = httpx.Request("GET", str(url))
        if "/internal/settings" in str(url):
            return httpx.Response(200, request=req, json={
                "aiBehavior": {"strictness": "strict", "tone": "formal", "alwaysShowCitations": True},
                "ragConfig": {"topK": 5, "scoreThreshold": 0.30, "relativeScoreRatio": 0.72, "maxContextChunks": 3, "maxCitations": 3},
                "branding": {"orgName": "Trường Đại học Vinh", "assistantDisplayName": "KnowDesk AI"},
            })
        return httpx.Response(200, request=req, json={})

    user = SimpleNamespace(
        id="bench-u",
        role=case.get("role", "EMPLOYEE"),
        department=case.get("department", "Phòng Đào tạo"),
        department_code=case.get("department_code", "PHONG_DAO_TAO"),
    )
    orch = e2e_mod.RagOrchestrator()
    t0 = time.perf_counter()

    async def _go():
        with patch.object(e2e_mod._qa_analyzer_mod, "business_today", return_value=case["today"]), \
             patch.object(e2e_mod._qa_rag_mod.httpx.AsyncClient, "post", new=fake_post), \
             patch.object(e2e_mod._qa_rag_mod.httpx.AsyncClient, "get", new=fake_get):
            return await orch.ask(question=case["q"], conversation_id=None, user=user, as_of=None)

    asyncio.run(_go())
    lat_ms = round((time.perf_counter() - t0) * 1000, 3)

    saved = captured["saved"] or {}
    prompt_text = "\n".join(m.get("content", "") for m in (captured["prompts"][0] if captured["prompts"] else []))
    cited_docs = [c["docId"] for c in (saved.get("citations") or [])]
    status = saved.get("answerStatus")
    answer_text = f"{saved.get('lead', '')}\n" + "\n".join(saved.get("bullets") or [])

    passed = True
    reasons = []
    if case.get("must_contain_in_prompt"):
        for s in case["must_contain_in_prompt"]:
            if s not in prompt_text:
                passed = False
                reasons.append(f"prompt_missing:{s}")
    if case.get("must_not_contain_in_prompt"):
        for s in case["must_not_contain_in_prompt"]:
            if s in prompt_text:
                passed = False
                reasons.append(f"prompt_leaked:{s}")
    if case.get("expected_status") and status != case["expected_status"]:
        passed = False
        reasons.append(f"status={status}!={case['expected_status']}")
    if case.get("expected_cited_doc") and case["expected_cited_doc"] not in cited_docs:
        passed = False
        reasons.append(f"cited={cited_docs}_missing_{case['expected_cited_doc']}")
    if case.get("answer_must_contain"):
        for s in case["answer_must_contain"]:
            if s.lower() not in answer_text.lower():
                passed = False
                reasons.append(f"answer_missing:{s}")

    return {
        "id": case["id"],
        "kind": case["kind"],
        "passed": passed,
        "reasons": reasons,
        "answer_status": status,
        "cited_docs": cited_docs,
        "latency_ms": lat_ms,
        "model_calls": captured["model_calls"],
    }


def _build_cases(docs, sections):
    # Long Article 15 doc
    docs["d_long"] = {
        **docs["d100"], "id": "d_long", "document_code": "500/QC-TEST",
        "title": "Quy chế học bổng dài 16 điều",
    }
    sections["d_long"] = [
        {
            "id": f"ls{i}", "stable_section_id": f"ls{i}", "document_id": "d_long",
            "location": f"Trang {i} · Mục {i}", "heading": f"Điều {i}. Chung",
            "content": f"Quy định chung điều {i}.", "source_kind": "EXTRACTED_TEXT",
            "version_number": 1, "page_number": i, "content_hash": e2e_mod._sha(f"ls{i}"),
        }
        for i in range(1, 17)
    ]
    sections["d_long"][14] = {
        "id": "ls15", "stable_section_id": "ls15", "document_id": "d_long",
        "location": "Trang 15 · Mục 15", "heading": "Điều 15. Học bổng đặc biệt",
        "content": "Học bổng đặc biệt trị giá 5.000.000 đồng.", "source_kind": "EXTRACTED_TEXT",
        "version_number": 1, "page_number": 15, "content_hash": e2e_mod._sha("ls15"),
    }
    docs["d_secret"] = {
        **docs["d100"], "id": "d_secret", "document_code": "900/QĐ-BGH",
        "title": "Quy định mật BGH", "access_scope": "ADMIN_ONLY",
    }
    sections["d_secret"] = [{
        "id": "ssec-1", "stable_section_id": "ssec-1", "document_id": "d_secret",
        "location": "Trang 1", "heading": "Điều 1. Nội dung mật",
        "content": "Nội dung mật chỉ dành cho Ban Giám hiệu.", "source_kind": "EXTRACTED_TEXT",
        "version_number": 1, "page_number": 1, "content_hash": e2e_mod._sha("sec"),
    }]

    vh = e2e_mod._vec_hit
    return [
        {
            "id": "Q1_2024_07_30_base", "kind": "temporal", "today": date(2024, 7, 30),
            "q": "Ngày 30/07/2024 mức học phí là bao nhiêu?",
            "vec_hits": [vh("d100", sections["d100"][1], 0.92)],
            "mock_reply": "TOM_TAT: Ngày 30/07/2024 mức học phí là 400.000 đồng/tín chỉ [S1].",
            "must_contain_in_prompt": ["400.000 đồng/tín chỉ"],
            "must_not_contain_in_prompt": ["450.000"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d100",
            "answer_must_contain": ["400.000"],
        },
        {
            "id": "Q2_2026_12_31_amend_200", "kind": "temporal", "today": date(2026, 12, 31),
            "q": "Học phí hiện nay là bao nhiêu?",
            "vec_hits": [vh("d100", sections["d100"][1], 0.92)],
            "mock_reply": "TOM_TAT: Mức học phí hiện nay là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
            "must_contain_in_prompt": ["450.000 đồng/tín chỉ", "200/QĐ-TEST"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d200",
            "answer_must_contain": ["450.000"],
        },
        {
            "id": "Q3_2027_01_01_supersede_400", "kind": "temporal", "today": date(2027, 1, 1),
            "q": "Ngày 01/01/2027 mức học phí là bao nhiêu?",
            "vec_hits": [vh("d100", sections["d100"][1], 0.92)],
            "mock_reply": "TOM_TAT: Từ ngày 01/01/2027 mức học phí là 500.000 đồng/tín chỉ theo 400/QĐ-TEST [S1].",
            "must_contain_in_prompt": ["500.000 đồng/tín chỉ", "400/QĐ-TEST"],
            "must_not_contain_in_prompt": ["400.000 đồng/tín chỉ"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d400",
            "answer_must_contain": ["500.000"],
        },
        {
            "id": "Q4_dual_lane_lex_4_5_vec_0_94", "kind": "hybrid", "today": date(2026, 12, 31),
            "q": "Học phí theo 100/QĐ-TEST hiện nay là bao nhiêu?",
            "lex_hits": [{**vh("d100", sections["d100"][1], 4.5), "exact_match": True}],
            "vec_hits": [vh("d200", sections["d200"][1], 0.94)],
            "mock_reply": "TOM_TAT: Mức học phí hiện hành là 450.000 đồng/tín chỉ theo 200/QĐ-TEST [S1].",
            "must_contain_in_prompt": ["450.000 đồng/tín chỉ"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d200",
            "answer_must_contain": ["450.000"],
        },
        {
            "id": "Q5_partial_clause_310", "kind": "clause", "today": date(2026, 6, 1),
            "q": "Ngày 01/06/2026 sinh viên được thi lại mấy lần và hạn nộp hồ sơ là bao nhiêu?",
            "vec_hits": [vh("d100", sections["d100"][3], 0.90)],
            "mock_reply": "TOM_TAT: Sinh viên được thi lại một lần [S1] và nộp hồ sơ trước 5 ngày làm việc [S2].",
            "must_contain_in_prompt": ["thi lại một lần", "5 ngày làm việc", "310/QĐ-TEST"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d310",
        },
        {
            "id": "Q6_future_pending_400", "kind": "temporal", "today": date(2026, 12, 31),
            "q": "Quyết định ký ngày 01/12/2026 đã áp dụng chưa?",
            "vec_hits": [vh("d400", sections["d400"][0], 0.88)],
            "mock_reply": "TOM_TAT: Quyết định 400/QĐ-TEST ký ngày 01/12/2026 chưa có hiệu lực, áp dụng từ ngày 01/01/2027 [S1].",
            "must_contain_in_prompt": ["CHƯA CÓ HIỆU LỰC", "400/QĐ-TEST"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d400",
            "answer_must_contain": ["chưa"],
        },
        {
            "id": "Q7_deep_article_15_summary_expand", "kind": "deep_clause", "today": date(2026, 12, 31),
            "q": "Điều 15 học bổng đặc biệt là bao nhiêu?",
            "summary_ids": ["d_long"],
            "mock_reply": "TOM_TAT: Học bổng đặc biệt trị giá 5.000.000 đồng [S1].",
            "must_contain_in_prompt": ["5.000.000 đồng"],
            "expected_status": "VERIFIED", "expected_cited_doc": "d_long",
        },
        {
            "id": "Q8_rbac_secret_refused", "kind": "rbac_refusal", "today": date(2026, 12, 31),
            "q": "Xem quy định 900/QĐ-BGH mật",
            "vec_hits": [{**vh("d_secret", sections["d_secret"][0], 0.95), "access_scope": "ADMIN_ONLY"}],
            "must_not_contain_in_prompt": ["Nội dung mật chỉ dành cho Ban Giám hiệu"],
            "expected_status": "INSUFFICIENT_EVIDENCE",
        },
        {
            "id": "Q9_omitted_clause_after_supersede", "kind": "refusal", "today": date(2027, 1, 1),
            "q": "Ngày 01/01/2027 sinh viên được thi lại mấy lần?",
            "vec_hits": [vh("d100", sections["d100"][3], 0.90)],
            "must_not_contain_in_prompt": ["được thi lại một lần"],
            "expected_status": "INSUFFICIENT_EVIDENCE",
        },
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-local-ollama", action="store_true")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--ollama-model", default="qwen3:8b")
    args = ap.parse_args()

    docs, sections, nodes, rels = e2e_mod._build_full_corpus()
    cases = _build_cases(docs, sections)

    rows = []
    for c in cases:
        rows.append(
            _run_case_real_pipeline(
                c,
                docs=docs,
                sections=sections,
                nodes=nodes,
                rels=rels,
                with_local_ollama=args.with_local_ollama,
                ollama_url=args.ollama_url,
                ollama_model=args.ollama_model,
            )
        )

    lats = sorted(r["latency_ms"] for r in rows)
    passed = sum(1 for r in rows if r["passed"])
    summary = {
        "benchmark": "real_pipeline_synthetic_100_to_400_plus_article15",
        "disclaimer": "Synthetic fixture only — NOT representative of live 667-document store accuracy.",
        "mode": f"local_ollama:{args.ollama_model}" if args.with_local_ollama else "deterministic_mock_llm",
        "passed": f"{passed}/{len(rows)}",
        "latency_p50_ms": round(statistics.median(lats), 3),
        "latency_p95_ms": round(lats[min(len(lats) - 1, int(len(lats) * 0.95))], 3),
        "total_llm_calls": sum(r["model_calls"] for r in rows),
        "cases": rows,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
