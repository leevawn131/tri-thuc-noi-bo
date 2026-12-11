from fastapi import APIRouter, Depends

from app.api.dependencies import get_conversation_service, get_current_user_id, verify_internal_token
from app.schemas.conversation import (
    ConversationDTO,
    ConversationStatsResponse,
    CreateConversationRequest,
    FeedbackRequest,
    FeedbackResponse,
    SaveTurnRequest,
    SaveTurnResponse,
)
from app.services.conversation_service import ConversationService

router = APIRouter(tags=["conversations"])


@router.get("/api/conversations", response_model=list[ConversationDTO])
def list_conversations(
    user_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.list_conversations(user_id)


@router.post("/api/conversations", response_model=ConversationDTO, status_code=201)
def create_conversation(
    payload: CreateConversationRequest,
    user_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.create_conversation(user_id, payload.title)


@router.get("/api/conversations/{conversation_id}", response_model=ConversationDTO)
def get_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.get_conversation(conversation_id, user_id)


@router.delete("/api/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.delete_conversation(conversation_id, user_id)


@router.post(
    "/api/conversations/{conversation_id}/messages/{message_id}/feedback",
    response_model=FeedbackResponse,
)
def set_feedback(
    conversation_id: str,
    message_id: str,
    payload: FeedbackRequest,
    user_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.set_feedback(conversation_id, message_id, user_id, payload.rating)


@router.post(
    "/internal/conversations/turn",
    response_model=SaveTurnResponse,
    dependencies=[Depends(verify_internal_token)],
)
def save_turn(
    payload: SaveTurnRequest,
    service: ConversationService = Depends(get_conversation_service),
):
    return service.save_turn(payload)


@router.get(
    "/internal/stats",
    response_model=ConversationStatsResponse,
    dependencies=[Depends(verify_internal_token)],
)
def get_stats(service: ConversationService = Depends(get_conversation_service)):
    return service.get_stats()
