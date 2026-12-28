from fastapi import APIRouter, Depends

from app.api.dependencies import (
    LiveUser,
    get_conversation_service,
    get_current_user,
    get_current_user_id,
    verify_internal_token,
)
from app.schemas.conversation import (
    ConversationContextResponse,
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
async def list_conversations(
    user: LiveUser = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
):
    return await service.list_conversations_live(
        user.id,
        user_role=user.role,
        user_department=user.department,
        user_department_code=user.department_code,
    )


@router.post("/api/conversations", response_model=ConversationDTO, status_code=201)
def create_conversation(
    payload: CreateConversationRequest,
    user_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.create_conversation(user_id, payload.title)


@router.get("/api/conversations/{conversation_id}", response_model=ConversationDTO)
async def get_conversation(
    conversation_id: str,
    user: LiveUser = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
):
    return await service.get_conversation_live(
        conversation_id,
        user.id,
        user_role=user.role,
        user_department=user.department,
        user_department_code=user.department_code,
    )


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


@router.get(
    "/internal/conversations/{conversation_id}/context",
    response_model=ConversationContextResponse,
    dependencies=[Depends(verify_internal_token)],
)
async def get_conversation_context(
    conversation_id: str,
    user_id: str,
    user_role: str = "EMPLOYEE",
    user_department: str = "",
    user_department_code: str = "",
    max_turns: int = 3,
    max_chars: int = 1200,
    service: ConversationService = Depends(get_conversation_service),
):
    return await service.get_bounded_context(
        conversation_id,
        user_id,
        user_role=user_role,
        user_department=user_department,
        user_department_code=user_department_code,
        max_turns=max_turns,
        max_chars=max_chars,
    )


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
