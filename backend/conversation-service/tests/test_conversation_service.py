import asyncio
from fastapi import HTTPException
import pytest

from app.services.conversation_service import ConversationService


class FakeConvRepo:
    def __init__(self):
        self.convs = {
            "conv-1": {"id": "conv-1", "user_id": "user-a", "title": "Hỏi đáp", "updated_at": None}
        }
        self.msgs = {
            "msg-u1": {"id": "msg-u1", "role": "user", "text": "Quy định hoàn tiền?"},
            "msg-1": {
                "id": "msg-1",
                "role": "assistant",
                "grounded": True,
                "answer_status": "VERIFIED",
                "lead": "Hoàn tiền trong 7 ngày.",
                "citations": [
                    {
                        "doc_id": "doc-secret",
                        "doc_title": "Mật.pdf",
                        "location": "Trang 1",
                        "preview": "Mật",
                        "excerpt": "Mật",
                        "document_version": 1,
                        "source_kind": "EXTRACTED_TEXT",
                    }
                ],
            },
        }
        self.fb = {}
        self.stats_override = {
            "total_answered": 3,
            "total_turns": 3,
            "verified_answered": 1,
            "refused_count": 1,
            "error_count": 1,
            "cited_turns": 1,
            "satisfaction_rate": None,
            "feedback_count": 0,
            "positive_feedback_count": 0,
            "negative_feedback_count": 0,
            "unique_feedback_users_count": 0,
        }

    def list_conversations_by_user(self, user_id):
        return [c for c in self.convs.values() if c["user_id"] == user_id]

    def get_conversation_by_id(self, conversation_id):
        return self.convs.get(conversation_id)

    def get_messages_for_conversation(self, conversation_id):
        return list(self.msgs.values())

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

    def get_stats(self):
        return dict(self.stats_override)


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


def test_honest_nullable_metrics_never_fake_100_percent():
    repo = FakeConvRepo()
    svc = ConversationService(repo)

    stats0 = svc.get_stats()
    assert stats0.satisfactionRate is None  # 0 feedback != 100%!
    assert stats0.refusedCount == 1
    assert stats0.errorCount == 1
    assert stats0.verifiedAnsweredCount == 1

    repo.stats_override["satisfaction_rate"] = 0
    repo.stats_override["feedback_count"] = 2
    assert svc.get_stats().satisfactionRate == 0

    repo.stats_override["satisfaction_rate"] = 50
    assert svc.get_stats().satisfactionRate == 50


def test_live_rbac_redaction_preserves_db_rows_and_excludes_from_context(monkeypatch):
    async def deny_doc(_ids, **_kw):
        return {"doc-secret": {"allowed": False, "reason": "Revoked"}}

    monkeypatch.setattr("app.services.conversation_service._check_cited_docs_access", deny_doc)

    repo = FakeConvRepo()
    svc = ConversationService(repo)
    conv = asyncio.run(
        svc.get_conversation_live("conv-1", "user-a", user_role="EMPLOYEE", user_department="Phòng HC-TH")
    )
    a_msg = next(m for m in conv.messages if m.role == "assistant")
    assert a_msg.verificationMeta["redactedForPermission"] is True
    assert a_msg.citations[0].redacted is True
    assert "Mật" not in (a_msg.lead or "")
    # Original row MUST remain preserved in repository for audit!
    assert repo.msgs["msg-1"]["lead"] == "Hoàn tiền trong 7 ngày."

    ctx = asyncio.run(
        svc.get_bounded_context("conv-1", "user-a", user_role="EMPLOYEE", user_department="Phòng HC-TH")
    )
    assert "Hoàn tiền" not in ctx.contextText
