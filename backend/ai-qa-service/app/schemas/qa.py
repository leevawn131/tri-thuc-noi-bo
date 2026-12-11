from typing import Literal
from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: str | None = None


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


class AskResponse(BaseModel):
    conversationId: str
    title: str
    userMessage: MessageDTO
    assistantMessage: MessageDTO
