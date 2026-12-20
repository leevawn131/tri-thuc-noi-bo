from dataclasses import dataclass
import re
from typing import Any
import unicodedata
from fastapi import HTTPException, status
import httpx

from app.core.config import get_settings


@dataclass
class AuthUser:
    id: str
    email: str
    full_name: str
    role: str
    department: str


def build_refusal_payload(strictness: str = "strict") -> dict[str, Any]:
    return {
        "grounded": False,
        "badgeLabel": "Chưa có thông tin trong tài liệu",
        "lead": "Tôi chưa tìm thấy quy định phù hợp trong các tài liệu bạn được phép tra cứu.",
        "summary": (
            "Để đảm bảo độ chính xác, trợ lý không tự suy đoán ngoài kho tài liệu đã duyệt. Bạn có thể thử:"
            if strictness == "strict"
            else "Hiện chưa có tài liệu liên quan trực tiếp đến câu hỏi này. Bạn có thể thử:"
        ),
        "bullets": [
            "Diễn đạt câu hỏi bằng từ khóa cụ thể hơn hoặc nêu rõ quy định, kế hoạch, thủ tục đào tạo cần tra cứu.",
            "Kiểm tra xem văn bản nội bộ liên quan đã được tải lên và ở trạng thái “AI đã học xong” hay chưa.",
            "Liên hệ Quản lý tri thức hoặc Quản trị viên nếu bạn cần quyền xem văn bản thuộc phạm vi đơn vị hạn chế.",
        ],
        "citations": [],
    }


def strip_thinking_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def _normalize_ascii_upper(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text or "")
    no_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return no_marks.replace("đ", "d").replace("Đ", "D").upper()


REFUSAL_TOKENS = (
    "KHONG_TIM_THAY",
    "NO_RELEVANT_INFO",
    "KHONG_DU_THONG_TIN",
    "KHONG_DU_THONG_IN",
)


def is_refusal_response(text: str) -> bool:
    cleaned = strip_thinking_tags(text)
    if not cleaned:
        return True
    norm = _normalize_ascii_upper(cleaned)

    # Check non-empty lines excluding trailing/standalone refusal tokens
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    substantive_lines = [
        ln for ln in lines if _normalize_ascii_upper(ln).strip(".!?: ") not in REFUSAL_TOKENS
    ]
    if not substantive_lines:
        return True

    # If model wrote a short refusal sentence without factual details
    substantive_norm = _normalize_ascii_upper("\n".join(substantive_lines))
    refusal_phrases = (
        "KHONG CO THONG TIN",
        "KHONG DU THONG TIN",
        "KHONG TIM THAY THONG TIN",
        "KHONG DE CAP",
        "KHONG CHUA THONG TIN",
        "CHUA CO THONG TIN",
    )
    if any(phrase in substantive_norm for phrase in refusal_phrases):
        # Allow a valid grounded answer that merely notes one missing sub-detail alongside TOM_TAT + bullets
        has_tom_tat = "TOM_TAT:" in substantive_norm or "TOM TAT:" in substantive_norm
        if not has_tom_tat or len(substantive_lines) <= 2:
            return True

    return False


def filter_relevant_chunks(
    chunks: list[dict],
    min_threshold: float = 0.30,
    relative_ratio: float = 0.72,
    max_chunks: int = 3,
) -> list[dict]:
    if not chunks:
        return []
    top_score = float(chunks[0].get("score", 0.0))
    cutoff = max(min_threshold, top_score * relative_ratio)
    filtered = [ch for ch in chunks if float(ch.get("score", 0.0)) >= cutoff]
    return filtered[: max(1, max_chunks)]


def build_rag_prompts(question: str, chunks: list[dict], ai_behavior: dict) -> tuple[str, str]:
    strictness = ai_behavior.get("strictness", "strict")
    tone = ai_behavior.get("tone", "friendly")

    tone_instruction = {
        "friendly": "Giọng điệu thân thiện, lịch sự, hỗ trợ đồng nghiệp.",
        "concise": "Giọng điệu ngắn gọn, đi thẳng vào ý chính.",
        "formal": "Giọng điệu trang trọng, chuẩn mực văn bản quy định nội bộ.",
    }.get(tone, "Giọng điệu thân thiện, lịch sự.")

    flex_rule = (
        "Không tự suy diễn thêm ngoài dữ liệu gốc."
        if strictness == "strict"
        else "Dựa trên dữ liệu gốc, có thể bổ sung 1 gạch đầu dòng cuối gợi ý hướng dẫn hoặc cách giải đáp rõ ràng cho sinh viên/người học."
    )

    system_prompt = (
        "Bạn là Trợ lý tri thức nội bộ Trường Đại học Vinh (KnowDesk AI). "
        "Nhiệm vụ: trả lời câu hỏi của cán bộ, giảng viên và sinh viên bằng tiếng Việt.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. CHỈ sử dụng sự thật có trong phần NGỮ CẢNH TÀI LIỆU. Tuyệt đối không bịa đặt số liệu hoặc quy định.\n"
        f"2. {tone_instruction} {flex_rule}\n"
        "3. Nếu NGỮ CẢNH TÀI LIỆU có thông tin trả lời được câu hỏi, hãy viết theo mẫu:\n"
        "TOM_TAT: <1-2 câu kết luận ngắn gọn bằng tiếng Việt>\n"
        "- <ý chi tiết 1 theo tài liệu>\n"
        "- <ý chi tiết 2 theo tài liệu>\n"
        "4. Nếu NGỮ CẢNH TÀI LIỆU hoàn toàn không chứa thông tin trả lời câu hỏi, hãy trả lời đúng một từ: KHONG_TIM_THAY"
    )

    context_blocks = []
    for idx, ch in enumerate(chunks, start=1):
        context_blocks.append(
            f"[Nguồn {idx}] Tài liệu: {ch['doc_title']} | Vị trí: {ch['location']}\n"
            f"Tiêu đề mục: {ch['heading']}\n"
            f"Nội dung: {ch['content']}"
        )
    context_text = "\n\n---\n\n".join(context_blocks)

    user_prompt = (
        f"NGỮ CẢNH TÀI LIỆU:\n{context_text}\n\n"
        f"CÂU HỎI TRA CỨU:\n{question}\n\n"
        "Hãy trả lời theo đúng quy tắc trên."
    )
    return system_prompt, user_prompt


def parse_llm_answer(
    raw_text: str,
    chunks: list[dict],
    always_show_citations: bool,
    strictness: str,
    *,
    max_citations: int = 3,
    max_bullets: int = 6,
) -> dict[str, Any]:
    cleaned = strip_thinking_tags(raw_text)
    if not cleaned or is_refusal_response(cleaned):
        return build_refusal_payload(strictness)

    lines = [
        ln.strip()
        for ln in cleaned.split("\n")
        if ln.strip() and _normalize_ascii_upper(ln).strip(".!?: ") not in REFUSAL_TOKENS
    ]
    lead = ""
    bullets: list[str] = []
    other_lines: list[str] = []

    for ln in lines:
        upper = ln.upper()
        if upper.startswith("TOM_TAT:") or upper.startswith("TÓM_TẮT:") or upper.startswith("TÓM TẮT:"):
            lead = ln.split(":", 1)[1].strip()
        elif ln.startswith(("- ", "• ", "* ")) or re.match(r"^\d+\.\s+", ln):
            bullet_text = re.sub(r"^(?:[-•*]|\d+\.)\s+", "", ln).strip()
            if bullet_text:
                bullets.append(bullet_text)
        else:
            other_lines.append(ln)

    if not lead:
        lead = other_lines[0] if other_lines else (bullets[0] if bullets else cleaned)
        if other_lines:
            other_lines = other_lines[1:]

    if not bullets and other_lines:
        bullets = other_lines

    citations = []
    if always_show_citations:
        seen = set()
        for ch in chunks:
            key = (ch["document_id"], ch["location"])
            if key in seen:
                continue
            seen.add(key)
            excerpt = (ch.get("content") or "").strip()
            preview_slice = excerpt[:110].strip()
            citations.append(
                {
                    "docId": ch["document_id"],
                    "docTitle": ch["doc_title"],
                    "location": ch["location"],
                    "preview": f"“{preview_slice}{'...' if len(excerpt) > 110 else ''}”",
                    "excerpt": excerpt,
                }
            )
            if len(citations) >= max(1, max_citations):
                break

    primary_doc = chunks[0]["doc_title"]
    return {
        "grounded": True,
        "badgeLabel": "Khớp trực tiếp văn bản Trường ĐH Vinh",
        "lead": lead,
        "summary": (
            f"Thông tin được đối chiếu từ {len(citations)} nguồn tài liệu nội bộ:"
            if citations
            else f"Thông tin được đối chiếu từ tài liệu “{primary_doc}”:"
        ),
        "bullets": bullets[: max(1, max_bullets)],
        "citations": citations,
    }


async def check_ollama_status() -> dict[str, Any]:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            resp.raise_for_status()
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            return {
                "reachable": True,
                "configured_model": settings.ollama_llm_model,
                "model_available": settings.ollama_llm_model in models
                or any(m.startswith(settings.ollama_llm_model.split(":")[0]) for m in models),
                "available_models": models,
            }
    except Exception as exc:
        return {
            "reachable": False,
            "configured_model": settings.ollama_llm_model,
            "model_available": False,
            "error": str(exc),
        }


def _clamp_int(val: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(val)))
    except (TypeError, ValueError):
        return default


def _clamp_float(val: Any, default: float, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(val)))
    except (TypeError, ValueError):
        return default


def _resolve_rag_runtime_config(raw_cfg: dict[str, Any], settings: Any, strictness: str) -> dict[str, Any]:
    default_temp = 0.1 if strictness == "strict" else 0.3
    return {
        "top_k": _clamp_int(raw_cfg.get("topK"), settings.retrieval_top_k, 1, 20),
        "score_threshold": _clamp_float(raw_cfg.get("scoreThreshold"), settings.retrieval_score_threshold, 0.0, 0.95),
        "relative_ratio": _clamp_float(raw_cfg.get("relativeScoreRatio"), 0.72, 0.0, 1.0),
        "max_context_chunks": _clamp_int(raw_cfg.get("maxContextChunks"), 3, 1, 10),
        "max_citations": _clamp_int(raw_cfg.get("maxCitations"), 3, 1, 10),
        "temperature": _clamp_float(raw_cfg.get("temperature"), default_temp, 0.0, 1.0),
        "top_p": _clamp_float(raw_cfg.get("topP"), 0.90, 0.1, 1.0),
        "num_ctx": _clamp_int(raw_cfg.get("numCtx"), 4096, 1024, 32768),
        "max_bullets": _clamp_int(raw_cfg.get("maxBullets"), 6, 1, 12),
    }


class RagOrchestrator:
    async def ask(self, *, question: str, conversation_id: str | None, user: AuthUser) -> dict[str, Any]:
        settings = get_settings()
        headers = {"X-Internal-Token": settings.internal_service_token}

        # 1. Fetch AI behavior & RAG settings from identity-service
        ai_behavior = {"strictness": "strict", "tone": "friendly", "alwaysShowCitations": True}
        raw_rag_config: dict[str, Any] = {}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                s_resp = await client.get(
                    f"{settings.identity_service_url.rstrip('/')}/internal/settings",
                    headers=headers,
                )
                if s_resp.status_code == 200:
                    payload_json = s_resp.json()
                    ai_behavior = payload_json.get("aiBehavior", ai_behavior)
                    raw_rag_config = payload_json.get("ragConfig") or {}
        except Exception:
            pass

        strictness = ai_behavior.get("strictness", "strict")
        always_show_citations = bool(ai_behavior.get("alwaysShowCitations", True))
        rag_cfg = _resolve_rag_runtime_config(raw_rag_config, settings, strictness)

        # 2. Embed user question via embedding-service
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                emb_resp = await client.post(
                    f"{settings.embedding_service_url.rstrip('/')}/internal/embed",
                    headers=headers,
                    json={"texts": [question], "input_type": "query"},
                )
                emb_resp.raise_for_status()
                query_vector = emb_resp.json()["embeddings"][0]
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Không thể vector hóa câu hỏi (Embedding Service): {exc}",
                )

            # 3. Retrieve RBAC-filtered chunks via retrieval-service
            try:
                ret_resp = await client.post(
                    f"{settings.retrieval_service_url.rstrip('/')}/internal/search",
                    headers=headers,
                    json={
                        "query_vector": query_vector,
                        "user_role": user.role,
                        "user_department": user.department,
                        "top_k": rag_cfg["top_k"],
                        "score_threshold": rag_cfg["score_threshold"],
                    },
                )
                ret_resp.raise_for_status()
                chunks = filter_relevant_chunks(
                    ret_resp.json().get("results") or [],
                    min_threshold=rag_cfg["score_threshold"],
                    relative_ratio=rag_cfg["relative_ratio"],
                    max_chunks=rag_cfg["max_context_chunks"],
                )
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Không thể truy vấn kho tri thức (Retrieval Service): {exc}",
                )

        # 4. If no relevant accessible chunks exist -> immediate strict refusal
        if not chunks:
            assistant_payload = build_refusal_payload(strictness)
        else:
            system_prompt, user_prompt = build_rag_prompts(question, chunks, ai_behavior)
            ollama_body: dict[str, Any] = {
                "model": settings.ollama_llm_model,
                "stream": False,
                "options": {
                    "temperature": rag_cfg["temperature"],
                    "top_p": rag_cfg["top_p"],
                    "num_ctx": rag_cfg["num_ctx"],
                },
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if "qwen3" in settings.ollama_llm_model.lower():
                ollama_body["think"] = False

            async with httpx.AsyncClient(timeout=settings.ollama_timeout_seconds) as ollama_client:
                try:
                    llm_resp = await ollama_client.post(
                        f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                        json=ollama_body,
                    )
                    if llm_resp.status_code == 404:
                        raise HTTPException(
                            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=(
                                f"Mô hình '{settings.ollama_llm_model}' chưa có trong Ollama. "
                                f"Vui lòng chạy: ollama pull {settings.ollama_llm_model}"
                            ),
                        )
                    llm_resp.raise_for_status()
                    raw_answer = llm_resp.json().get("message", {}).get("content", "")
                except HTTPException:
                    raise
                except Exception as exc:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=f"Không thể kết nối Ollama ({settings.ollama_base_url}): {exc}",
                    )

            assistant_payload = parse_llm_answer(
                raw_answer,
                chunks,
                always_show_citations=always_show_citations,
                strictness=strictness,
                max_citations=rag_cfg["max_citations"],
                max_bullets=rag_cfg["max_bullets"],
            )

        # 5. Best-effort increment citation_count on document-service
        if assistant_payload["grounded"] and assistant_payload["citations"]:
            cited_doc_ids = {c["docId"] for c in assistant_payload["citations"]}
            async with httpx.AsyncClient(timeout=5.0) as doc_client:
                for doc_id in cited_doc_ids:
                    try:
                        await doc_client.post(
                            f"{settings.document_service_url.rstrip('/')}/internal/documents/{doc_id}/increment-citation",
                            headers=headers,
                        )
                    except Exception:
                        pass

        # 6. Persist turn in conversation-service
        async with httpx.AsyncClient(timeout=10.0) as conv_client:
            try:
                conv_resp = await conv_client.post(
                    f"{settings.conversation_service_url.rstrip('/')}/internal/conversations/turn",
                    headers=headers,
                    json={
                        "user_id": user.id,
                        "conversation_id": conversation_id,
                        "question": question,
                        "assistant": assistant_payload,
                    },
                )
                conv_resp.raise_for_status()
                return conv_resp.json()
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Không thể lưu hội thoại (Conversation Service): {exc}",
                )
