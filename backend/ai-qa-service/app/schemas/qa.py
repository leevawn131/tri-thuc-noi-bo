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


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: str | None = None
    as_of: str | None = None


class CitationDTO(BaseModel):
    docId: str
    docTitle: str
    location: str
    preview: str
    excerpt: str
    chunkId: str | None = None
    sectionId: str | None = None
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


class AskResponse(BaseModel):
    conversationId: str
    title: str
    userMessage: MessageDTO
    assistantMessage: MessageDTO
