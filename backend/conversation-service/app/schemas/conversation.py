from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class CitationDTO(BaseModel):
    docId: str
    docTitle: str
    location: str
    preview: str
    excerpt: str


class MessageDTO(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str | None = None
    grounded: bool = False
    badgeLabel: str | None = None
    lead: str | None = None
    summary: str | None = None
    bullets: list[str] = []
    citations: list[CitationDTO] = []
    feedback: Literal["up", "down"] | None = None
    createdAt: str


class ConversationDTO(BaseModel):
    id: str
    userId: str
    title: str
    updatedAt: str
    messages: list[MessageDTO] = []


class CreateConversationRequest(BaseModel):
    title: str = Field(default="Cuộc hỏi mới", min_length=1, max_length=200)


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"] | None = None


class FeedbackResponse(BaseModel):
    conversationId: str
    messageId: str
    rating: Literal["up", "down"] | None = None


class SaveTurnAssistantPayload(BaseModel):
    grounded: bool
    badgeLabel: str
    lead: str
    summary: str
    bullets: list[str] = []
    citations: list[CitationDTO] = []


class SaveTurnRequest(BaseModel):
    user_id: str
    conversation_id: str | None = None
    question: str
    assistant: SaveTurnAssistantPayload


class SaveTurnResponse(BaseModel):
    conversationId: str
    title: str
    userMessage: MessageDTO
    assistantMessage: MessageDTO


class ConversationStatsResponse(BaseModel):
    totalAnsweredCount: int
    satisfactionRate: int


def format_time_hm(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.astimezone().strftime("%H:%M")


def format_updated_label(dt: datetime | None) -> str:
    if dt is None:
        return ""
    local_dt = dt.astimezone()
    now_local = datetime.now(local_dt.tzinfo)
    if local_dt.date() == now_local.date():
        return f"Hôm nay, {local_dt.strftime('%H:%M')}"
    return local_dt.strftime("%d/%m/%Y %H:%M")
