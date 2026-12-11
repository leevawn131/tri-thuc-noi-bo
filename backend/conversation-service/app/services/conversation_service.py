from typing import Any
from fastapi import HTTPException, status

from app.repositories.conversation_repository import ConversationRepository
from app.schemas.conversation import (
    CitationDTO,
    ConversationDTO,
    ConversationStatsResponse,
    FeedbackResponse,
    MessageDTO,
    SaveTurnRequest,
    SaveTurnResponse,
    format_time_hm,
    format_updated_label,
)


def to_message_dto(row: dict[str, Any]) -> MessageDTO:
    citations = [
        CitationDTO(
            docId=c.get("doc_id") or c.get("docId"),
            docTitle=c.get("doc_title") or c.get("docTitle"),
            location=c["location"],
            preview=c["preview"],
            excerpt=c["excerpt"],
        )
        for c in (row.get("citations") or [])
    ]
    return MessageDTO(
        id=row["id"],
        role=row["role"],
        text=row.get("text"),
        grounded=bool(row.get("grounded")),
        badgeLabel=row.get("badge_label"),
        lead=row.get("lead"),
        summary=row.get("summary"),
        bullets=list(row.get("bullets") or []),
        citations=citations,
        feedback=row.get("feedback"),
        createdAt=format_time_hm(row.get("created_at")),
    )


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
            satisfactionRate=stats["satisfaction_rate"],
        )
