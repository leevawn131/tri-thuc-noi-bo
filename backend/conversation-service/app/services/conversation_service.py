from typing import Any
from fastapi import HTTPException, status
import httpx

from app.core.config import get_settings
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.conversation import (
    CitationDTO,
    ConversationContextResponse,
    ConversationDTO,
    ConversationStatsResponse,
    FeedbackResponse,
    MessageDTO,
    SaveTurnRequest,
    SaveTurnResponse,
    format_time_hm,
    format_updated_label,
)


def _format_as_of(val: Any) -> str | None:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return str(val.isoformat())[:10]
    return str(val)[:10]


def to_message_dto(row: dict[str, Any], *, redact_info: dict[str, dict[str, Any]] | None = None) -> MessageDTO:
    raw_citations = row.get("citations") or []
    hide_ui = bool(row.get("hide_citations_ui", False))
    any_restricted = False
    citations: list[CitationDTO] = []

    for c in raw_citations:
        doc_id = c.get("doc_id") or c.get("docId")
        access_entry = (redact_info or {}).get(doc_id)
        is_redacted = bool(access_entry is not None and not access_entry.get("allowed", True))
        if is_redacted:
            any_restricted = True
            citations.append(
                CitationDTO(
                    docId=doc_id,
                    documentCode=None,
                    docTitle="[Tài liệu đã bị thu hồi hoặc hạn chế quyền]",
                    clausePath=None,
                    location="[Đã ẩn theo quyền hiện tại]",
                    preview="Nội dung trích dẫn đã được che do quyền truy cập hoặc hiệu lực đã thay đổi.",
                    excerpt="Bạn không còn quyền xem trích đoạn từ tài liệu này.",
                    chunkId=c.get("chunk_id") or c.get("chunkId"),
                    sectionId=c.get("section_id") or c.get("sectionId"),
                    stableSectionId=None,
                    contentHash=None,
                    documentVersion=int(c.get("document_version") or c.get("documentVersion") or 1),
                    sourceKind="LEGACY_UNKNOWN",
                    redacted=True,
                )
            )
        else:
            citations.append(
                CitationDTO(
                    docId=doc_id,
                    documentCode=c.get("document_code") or c.get("documentCode"),
                    docTitle=c.get("doc_title") or c.get("docTitle") or "",
                    clausePath=c.get("clause_path") or c.get("clausePath"),
                    location=c["location"],
                    preview=c["preview"],
                    excerpt=c["excerpt"],
                    chunkId=c.get("chunk_id") or c.get("chunkId"),
                    sectionId=c.get("section_id") or c.get("sectionId"),
                    stableSectionId=c.get("stable_section_id") or c.get("stableSectionId") or c.get("section_id") or c.get("sectionId"),
                    contentHash=c.get("content_hash") or c.get("contentHash"),
                    documentVersion=int(c.get("document_version") or c.get("documentVersion") or 1),
                    sourceKind=c.get("source_kind") or c.get("sourceKind") or "LEGACY_UNKNOWN",
                    sheetName=c.get("sheet_name") or c.get("sheetName"),
                    rowStart=c.get("row_start") if "row_start" in c else c.get("rowStart"),
                    rowEnd=c.get("row_end") if "row_end" in c else c.get("rowEnd"),
                    pageNumber=c.get("page_number") if "page_number" in c else c.get("pageNumber"),
                    accessScope=c.get("access_scope") or c.get("accessScope"),
                    redacted=False,
                )
            )

    # Preserve original DB rows; redact restricted content ONLY in API output!
    raw_status = row.get("answer_status") or "LEGACY_UNVERIFIED"
    if row["role"] == "assistant" and any_restricted:
        return MessageDTO(
            id=row["id"],
            role="assistant",
            text=None,
            grounded=False,
            answerStatus="INSUFFICIENT_EVIDENCE",
            asOfDate=_format_as_of(row.get("as_of_date")),
            hideCitationsUi=hide_ui,
            verificationMeta={"redactedForPermission": True},
            badgeLabel="Đã ẩn do thay đổi quyền truy cập",
            lead="Nội dung câu trả lời này dựa trên tài liệu bạn hiện không còn quyền truy cập hoặc đã bị thu hồi.",
            summary="Lịch sử gốc vẫn được giữ trong hệ thống để kiểm toán, nhưng trích đoạn và chi tiết đã được che.",
            bullets=[],
            citations=[] if hide_ui else citations,
            feedback=row.get("feedback"),
            createdAt=format_time_hm(row.get("created_at")),
        )

    return MessageDTO(
        id=row["id"],
        role=row["role"],
        text=row.get("text"),
        grounded=bool(row.get("grounded")),
        answerStatus=raw_status,
        asOfDate=_format_as_of(row.get("as_of_date")),
        hideCitationsUi=hide_ui,
        verificationMeta=dict(row.get("verification_meta") or {}),
        badgeLabel=row.get("badge_label"),
        lead=row.get("lead"),
        summary=row.get("summary"),
        bullets=list(row.get("bullets") or []),
        citations=[] if (hide_ui and row["role"] == "assistant") else citations,
        feedback=row.get("feedback"),
        createdAt=format_time_hm(row.get("created_at")),
    )


async def _check_cited_docs_access(
    doc_ids: list[str],
    *,
    user_role: str,
    user_department: str,
    user_department_code: str,
) -> dict[str, dict[str, Any]]:
    unique_ids = sorted({d for d in doc_ids if d})
    if not unique_ids:
        return {}
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{settings.document_service_url.rstrip('/')}/internal/documents/check-access",
                headers={"X-Internal-Token": settings.internal_service_token},
                json={
                    "user_role": user_role,
                    "user_department": user_department,
                    "user_department_code": user_department_code,
                    "document_ids": unique_ids,
                },
            )
            if resp.status_code == 200:
                return resp.json().get("statuses") or {}
    except Exception:
        # Fail-closed when checking access for employees if document-service cannot confirm
        if user_role == "EMPLOYEE":
            return {did: {"allowed": False, "reason": "Không xác minh được quyền tài liệu."} for did in unique_ids}
    return {}


class ConversationService:
    def __init__(self, repo: ConversationRepository):
        self.repo = repo

    def _require_owned_conversation(self, conversation_id: str, user_id: str) -> dict[str, Any]:
        conv = self.repo.get_conversation_by_id(conversation_id)
        if not conv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy hội thoại.",
            )
        if conv["user_id"] != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập hội thoại của người dùng khác.",
            )
        return conv

    def list_conversations(self, user_id: str) -> list[ConversationDTO]:
        convs = self.repo.list_conversations_by_user(user_id)
        result: list[ConversationDTO] = []
        for conv in convs:
            msgs = self.repo.get_messages_for_conversation(conv["id"])
            result.append(
                ConversationDTO(
                    id=conv["id"],
                    userId=conv["user_id"],
                    title=conv["title"],
                    updatedAt=format_updated_label(conv.get("updated_at")),
                    messages=[to_message_dto(m) for m in msgs],
                )
            )
        return result

    async def list_conversations_live(
        self,
        user_id: str,
        *,
        user_role: str,
        user_department: str,
        user_department_code: str = "",
    ) -> list[ConversationDTO]:
        convs = self.repo.list_conversations_by_user(user_id)
        all_msgs_by_conv: dict[str, list[dict[str, Any]]] = {}
        doc_ids: list[str] = []
        for conv in convs:
            msgs = self.repo.get_messages_for_conversation(conv["id"])
            all_msgs_by_conv[conv["id"]] = msgs
            for m in msgs:
                for c in m.get("citations") or []:
                    did = c.get("doc_id") or c.get("docId")
                    if did:
                        doc_ids.append(did)
        redact_map = await _check_cited_docs_access(
            doc_ids,
            user_role=user_role,
            user_department=user_department,
            user_department_code=user_department_code,
        )
        return [
            ConversationDTO(
                id=conv["id"],
                userId=conv["user_id"],
                title=conv["title"],
                updatedAt=format_updated_label(conv.get("updated_at")),
                messages=[to_message_dto(m, redact_info=redact_map) for m in all_msgs_by_conv[conv["id"]]],
            )
            for conv in convs
        ]

    def create_conversation(self, user_id: str, title: str) -> ConversationDTO:
        conv = self.repo.create_conversation(user_id, title.strip() or "Cuộc hỏi mới")
        return ConversationDTO(
            id=conv["id"],
            userId=conv["user_id"],
            title=conv["title"],
            updatedAt=format_updated_label(conv.get("updated_at")),
            messages=[],
        )

    def get_conversation(self, conversation_id: str, user_id: str) -> ConversationDTO:
        conv = self._require_owned_conversation(conversation_id, user_id)
        msgs = self.repo.get_messages_for_conversation(conv["id"])
        return ConversationDTO(
            id=conv["id"],
            userId=conv["user_id"],
            title=conv["title"],
            updatedAt=format_updated_label(conv.get("updated_at")),
            messages=[to_message_dto(m) for m in msgs],
        )

    async def get_conversation_live(
        self,
        conversation_id: str,
        user_id: str,
        *,
        user_role: str,
        user_department: str,
        user_department_code: str = "",
    ) -> ConversationDTO:
        conv = self._require_owned_conversation(conversation_id, user_id)
        msgs = self.repo.get_messages_for_conversation(conv["id"])
        doc_ids = [
            (c.get("doc_id") or c.get("docId"))
            for m in msgs
            for c in (m.get("citations") or [])
            if (c.get("doc_id") or c.get("docId"))
        ]
        redact_map = await _check_cited_docs_access(
            doc_ids,
            user_role=user_role,
            user_department=user_department,
            user_department_code=user_department_code,
        )
        return ConversationDTO(
            id=conv["id"],
            userId=conv["user_id"],
            title=conv["title"],
            updatedAt=format_updated_label(conv.get("updated_at")),
            messages=[to_message_dto(m, redact_info=redact_map) for m in msgs],
        )

    async def get_bounded_context(
        self,
        conversation_id: str,
        user_id: str,
        *,
        user_role: str,
        user_department: str,
        user_department_code: str = "",
        max_turns: int = 3,
        max_chars: int = 1200,
    ) -> ConversationContextResponse:
        conv = self._require_owned_conversation(conversation_id, user_id)
        msgs = self.repo.get_messages_for_conversation(conv["id"])
        recent = msgs[-(max(1, max_turns) * 2) :]
        doc_ids = [
            (c.get("doc_id") or c.get("docId"))
            for m in recent
            for c in (m.get("citations") or [])
            if (c.get("doc_id") or c.get("docId"))
        ]
        redact_map = await _check_cited_docs_access(
            doc_ids,
            user_role=user_role,
            user_department=user_department,
            user_department_code=user_department_code,
        )
        lines: list[str] = []
        included = 0
        for m in recent:
            if m["role"] == "user" and m.get("text"):
                lines.append(f"Người dùng: {m['text'].strip()}")
                included += 1
            elif m["role"] == "assistant":
                dto = to_message_dto(m, redact_info=redact_map)
                if dto.verificationMeta.get("redactedForPermission"):
                    continue
                if dto.lead:
                    lines.append(f"Trợ lý trước (tham khảo ngữ cảnh): {dto.lead.strip()}")
        joined = "\n".join(lines)
        if len(joined) > max_chars:
            joined = joined[-max_chars:]
        return ConversationContextResponse(
            conversationId=conversation_id,
            contextText=joined,
            includedTurns=included,
        )

    def delete_conversation(self, conversation_id: str, user_id: str) -> dict[str, Any]:
        self._require_owned_conversation(conversation_id, user_id)
        self.repo.delete_conversation(conversation_id, user_id)
        return {"deleted": True, "id": conversation_id}

    def set_feedback(
        self,
        conversation_id: str,
        message_id: str,
        user_id: str,
        rating: str | None,
    ) -> FeedbackResponse:
        self._require_owned_conversation(conversation_id, user_id)
        msg = self.repo.get_message(conversation_id, message_id)
        if not msg or msg["role"] != "assistant":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy câu trả lời cần đánh giá.",
            )
        saved = self.repo.set_feedback(message_id, user_id, rating)
        return FeedbackResponse(
            conversationId=conversation_id,
            messageId=message_id,
            rating=saved,
        )

    def save_turn(self, payload: SaveTurnRequest) -> SaveTurnResponse:
        saved = self.repo.save_turn(
            user_id=payload.user_id,
            conversation_id=payload.conversation_id,
            question=payload.question,
            assistant_payload=payload.assistant.model_dump(),
        )
        u_msg = to_message_dto(saved["user_message"])
        a_row = dict(saved["assistant_message"])
        a_row["citations"] = saved["citations"]
        a_msg = to_message_dto(a_row)
        return SaveTurnResponse(
            conversationId=saved["conversation_id"],
            title=saved["title"],
            userMessage=u_msg,
            assistantMessage=a_msg,
        )

    def get_stats(self) -> ConversationStatsResponse:
        stats = self.repo.get_stats()
        return ConversationStatsResponse(
            totalAnsweredCount=stats["total_answered"],
            totalTurns=stats.get("total_turns", stats["total_answered"]),
            verifiedAnsweredCount=stats.get("verified_answered", 0),
            refusedCount=stats.get("refused_count", 0),
            errorCount=stats.get("error_count", 0),
            citedTurnsCount=stats.get("cited_turns", 0),
            satisfactionRate=stats["satisfaction_rate"],
            feedbackCount=stats.get("feedback_count", 0),
            positiveFeedbackCount=stats.get("positive_feedback_count", 0),
            negativeFeedbackCount=stats.get("negative_feedback_count", 0),
            uniqueFeedbackUsersCount=stats.get("unique_feedback_users_count", 0),
        )
