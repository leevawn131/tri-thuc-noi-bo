from fastapi import HTTPException
import pytest

from app.services.conversation_service import ConversationService


class FakeConvRepo:
    def __init__(self):
        self.convs = {
            "conv-1": {"id": "conv-1", "user_id": "user-a", "title": "Hỏi đáp", "updated_at": None}
        }
        self.msgs = {
            "msg-1": {"id": "msg-1", "role": "assistant"}
        }
        self.fb = {}

    def get_conversation_by_id(self, conversation_id):
        return self.convs.get(conversation_id)

    def get_messages_for_conversation(self, conversation_id):
        return []

    def delete_conversation(self, conversation_id, user_id):
        if self.convs.get(conversation_id, {}).get("user_id") == user_id:
            del self.convs[conversation_id]
            return True
        return False

    def get_message(self, conversation_id, message_id):
        return self.msgs.get(message_id)

    def set_feedback(self, message_id, user_id, rating):
        self.fb[message_id] = rating
        return rating


def test_cross_user_isolation_blocks_access():
    svc = ConversationService(FakeConvRepo())

    with pytest.raises(HTTPException) as exc:
        svc.get_conversation("conv-1", "user-b")
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc_del:
        svc.delete_conversation("conv-1", "user-b")
    assert exc_del.value.status_code == 403


def test_feedback_persists_for_owner():
    svc = ConversationService(FakeConvRepo())
    res = svc.set_feedback("conv-1", "msg-1", "user-a", "up")
    assert res.rating == "up"
