import json
from typing import Any
from psycopg_pool import ConnectionPool


class ConversationRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def list_conversations_by_user(self, user_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT id::text AS id, user_id::text AS user_id, title, created_at, updated_at
                FROM conversations.conversations
                WHERE user_id::text = %s
                ORDER BY updated_at DESC, created_at DESC
                """,
                (user_id,),
            ).fetchall()

    def get_conversation_by_id(self, conversation_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT id::text AS id, user_id::text AS user_id, title, created_at, updated_at
                FROM conversations.conversations
                WHERE id::text = %s
                """,
                (conversation_id,),
            ).fetchone()

    def create_conversation(self, user_id: str, title: str) -> dict[str, Any]:
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO conversations.conversations (user_id, title)
                VALUES (%s::uuid, %s)
                RETURNING id::text AS id, user_id::text AS user_id, title, created_at, updated_at
                """,
                (user_id, title[:200]),
            ).fetchone()
            conn.commit()
            assert row is not None
            return row

    def delete_conversation(self, conversation_id: str, user_id: str) -> bool:
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                DELETE FROM conversations.conversations
                WHERE id::text = %s AND user_id::text = %s
                RETURNING id::text AS id
                """,
                (conversation_id, user_id),
            ).fetchone()
            conn.commit()
            return row is not None

    def get_messages_for_conversation(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            msgs = conn.execute(
                """
                SELECT
                    m.id::text AS id,
                    m.role,
                    m.text,
                    m.grounded,
                    m.badge_label,
                    m.lead,
                    m.summary,
                    m.bullets,
                    m.created_at,
                    f.rating AS feedback
                FROM conversations.messages m
                LEFT JOIN conversations.feedback f ON f.message_id = m.id
                WHERE m.conversation_id::text = %s
                ORDER BY m.created_at ASC
                """,
                (conversation_id,),
            ).fetchall()

            if not msgs:
                return []

            msg_ids = [m["id"] for m in msgs]
            citations = conn.execute(
                """
                SELECT
                    message_id::text AS message_id,
                    document_id::text AS doc_id,
                    doc_title,
                    location,
                    preview,
                    excerpt
                FROM conversations.citations
                WHERE message_id::text = ANY(%s)
                """,
                (msg_ids,),
            ).fetchall()

            by_msg: dict[str, list[dict[str, Any]]] = {}
            for c in citations:
                by_msg.setdefault(c["message_id"], []).append(c)

            for m in msgs:
                m["citations"] = by_msg.get(m["id"], [])
            return msgs

    def get_message(self, conversation_id: str, message_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT id::text AS id, role
                FROM conversations.messages
                WHERE id::text = %s AND conversation_id::text = %s
                """,
                (message_id, conversation_id),
            ).fetchone()

    def set_feedback(self, message_id: str, user_id: str, rating: str | None) -> str | None:
        with self.pool.connection() as conn:
            if rating is None:
                conn.execute(
                    "DELETE FROM conversations.feedback WHERE message_id::text = %s AND user_id::text = %s",
                    (message_id, user_id),
                )
                conn.commit()
                return None

            row = conn.execute(
                """
                INSERT INTO conversations.feedback (message_id, user_id, rating)
                VALUES (%s::uuid, %s::uuid, %s)
                ON CONFLICT (message_id) DO UPDATE SET
                    rating = EXCLUDED.rating,
                    updated_at = NOW()
                RETURNING rating
                """,
                (message_id, user_id, rating),
            ).fetchone()
            conn.commit()
            assert row is not None
            return row["rating"]

    def save_turn(
        self,
        *,
        user_id: str,
        conversation_id: str | None,
        question: str,
        assistant_payload: dict[str, Any],
    ) -> dict[str, Any]:
        clean_title = question.strip()[:56] or "Cuộc hỏi mới"

        with self.pool.connection() as conn:
            conv = None
            if conversation_id:
                conv = conn.execute(
                    """
                    SELECT id::text AS id, user_id::text AS user_id, title
                    FROM conversations.conversations
                    WHERE id::text = %s AND user_id::text = %s
                    """,
                    (conversation_id, user_id),
                ).fetchone()

            if not conv:
                conv = conn.execute(
                    """
                    INSERT INTO conversations.conversations (user_id, title)
                    VALUES (%s::uuid, %s)
                    RETURNING id::text AS id, user_id::text AS user_id, title
                    """,
                    (user_id, clean_title),
                ).fetchone()
            else:
                existing_count = conn.execute(
                    "SELECT COUNT(*)::int AS cnt FROM conversations.messages WHERE conversation_id::text = %s",
                    (conv["id"],),
                ).fetchone()
                new_title = clean_title if (existing_count and existing_count["cnt"] == 0) else conv["title"]
                conv = conn.execute(
                    """
                    UPDATE conversations.conversations
                    SET title = %s, updated_at = NOW()
                    WHERE id::text = %s
                    RETURNING id::text AS id, user_id::text AS user_id, title
                    """,
                    (new_title, conv["id"]),
                ).fetchone()

            assert conv is not None
            conv_id = conv["id"]

            user_msg = conn.execute(
                """
                INSERT INTO conversations.messages (conversation_id, role, text)
                VALUES (%s::uuid, 'user', %s)
                RETURNING id::text AS id, role, text, grounded, badge_label, lead, summary, bullets, created_at
                """,
                (conv_id, question),
            ).fetchone()

            assistant_msg = conn.execute(
                """
                INSERT INTO conversations.messages (
                    conversation_id, role, grounded, badge_label, lead, summary, bullets
                )
                VALUES (%s::uuid, 'assistant', %s, %s, %s, %s, %s::jsonb)
                RETURNING id::text AS id, role, text, grounded, badge_label, lead, summary, bullets, created_at
                """,
                (
                    conv_id,
                    bool(assistant_payload["grounded"]),
                    assistant_payload["badgeLabel"],
                    assistant_payload["lead"],
                    assistant_payload["summary"],
                    json.dumps(assistant_payload.get("bullets") or [], ensure_ascii=False),
                ),
            ).fetchone()

            assert assistant_msg is not None
            saved_citations = []
            for cit in assistant_payload.get("citations") or []:
                conn.execute(
                    """
                    INSERT INTO conversations.citations (
                        message_id, document_id, doc_title, location, preview, excerpt
                    )
                    VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s)
                    """,
                    (
                        assistant_msg["id"],
                        cit["docId"],
                        cit["docTitle"],
                        cit["location"],
                        cit["preview"],
                        cit["excerpt"],
                    ),
                )
                saved_citations.append(cit)

            conn.execute(
                "UPDATE conversations.conversations SET updated_at = NOW() WHERE id::text = %s",
                (conv_id,),
            )
            conn.commit()

        return {
            "conversation_id": conv_id,
            "title": conv["title"],
            "user_message": user_msg,
            "assistant_message": assistant_msg,
            "citations": saved_citations,
        }

    def get_stats(self) -> dict[str, int]:
        with self.pool.connection() as conn:
            ans_row = conn.execute(
                """
                SELECT COUNT(*)::int AS total_answered
                FROM conversations.messages
                WHERE role = 'assistant'
                """
            ).fetchone()
            fb_row = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_fb,
                    COUNT(*) FILTER (WHERE rating = 'up')::int AS up_fb
                FROM conversations.feedback
                """
            ).fetchone()

            total_answered = ans_row["total_answered"] if ans_row else 0
            total_fb = fb_row["total_fb"] if fb_row else 0
            up_fb = fb_row["up_fb"] if fb_row else 0
            satisfaction_rate = round((up_fb / total_fb) * 100) if total_fb > 0 else 100
            return {
                "total_answered": total_answered,
                "satisfaction_rate": satisfaction_rate,
            }
