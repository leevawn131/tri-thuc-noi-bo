from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field

AnswerStatus = Literal[
    "VERIFIED",
    "NEED_CLARIFICATION",
    "INSUFFICIENT_EVIDENCE",
    "CONFLICT",
    "TECHNICAL_ERROR",
    "LEGACY_UNVERIFIED",
]


class CitationDTO(BaseModel):
    docId: str
    documentCode: str | None = None
    docTitle: str
    clausePath: str | None = None
    location: str
    preview: str
    excerpt: str
    chunkId: str | None = None
    sectionId: str | None = None
    stableSectionId: str | None = None
    contentHash: str | None = None
    documentVersion: int = 1
    sourceKind: str = "LEGACY_UNKNOWN"
    sheetName: str | None = None
    rowStart: int | None = None
    rowEnd: int | None = None
    pageNumber: int | None = None
    accessScope: str | None = None
    redacted: bool = False


class MessageDTO(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    text: str | None = None
    grounded: bool = False
    answerStatus: AnswerStatus = "LEGACY_UNVERIFIED"
    asOfDate: str | None = None
    hideCitationsUi: bool = False
    verificationMeta: dict[str, Any] = Field(default_factory=dict)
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
    answerStatus: AnswerStatus = "LEGACY_UNVERIFIED"
    asOfDate: str | None = None
    hideCitationsUi: bool = False
    verificationMeta: dict[str, Any] = Field(default_factory=dict)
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


class ConversationContextResponse(BaseModel):
    conversationId: str
    contextText: str
    includedTurns: int


class ConversationStatsResponse(BaseModel):
    totalAnsweredCount: int
    totalTurns: int = 0
    verifiedAnsweredCount: int = 0
    refusedCount: int = 0
    errorCount: int = 0
    citedTurnsCount: int = 0
    satisfactionRate: int | None = None
    feedbackCount: int = 0
    positiveFeedbackCount: int = 0
    negativeFeedbackCount: int = 0
    uniqueFeedbackUsersCount: int = 0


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
