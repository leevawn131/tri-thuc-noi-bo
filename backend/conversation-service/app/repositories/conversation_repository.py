import json
from typing import Any
from psycopg_pool import ConnectionPool


class ConversationRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool
        self._has_anchor_cols: bool | None = None

    def _citation_has_anchor_cols(self, conn) -> bool:
        if self._has_anchor_cols is True:
            return True
        rows = conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'conversations'
              AND table_name = 'citations'
              AND column_name IN ('document_code', 'clause_path', 'stable_section_id', 'content_hash')
            """
        ).fetchall()
        found = {r["column_name"] for r in (rows or [])}
        self._has_anchor_cols = {"document_code", "clause_path", "stable_section_id", "content_hash"}.issubset(found)
        return self._has_anchor_cols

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
                    COALESCE(m.answer_status, 'LEGACY_UNVERIFIED') AS answer_status,
                    m.as_of_date,
                    COALESCE(m.hide_citations_ui, FALSE) AS hide_citations_ui,
                    COALESCE(m.verification_meta, '{}'::jsonb) AS verification_meta,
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
            extra_select = (
                "document_code, clause_path, stable_section_id, content_hash,"
                if self._citation_has_anchor_cols(conn)
                else "NULL::text AS document_code, NULL::text AS clause_path, section_id AS stable_section_id, NULL::text AS content_hash,"
            )
            citations = conn.execute(
                f"""
                SELECT
                    message_id::text AS message_id,
                    document_id::text AS doc_id,
                    doc_title,
                    location,
                    preview,
                    excerpt,
                    chunk_id,
                    section_id,
                    {extra_select}
                    COALESCE(document_version, 1) AS document_version,
                    COALESCE(source_kind, 'LEGACY_UNKNOWN') AS source_kind,
                    sheet_name,
                    row_start,
                    row_end,
                    page_number,
                    access_scope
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
                RETURNING id::text AS id, role, text, grounded,
                          COALESCE(answer_status, 'LEGACY_UNVERIFIED') AS answer_status,
                          as_of_date, hide_citations_ui, verification_meta,
                          badge_label, lead, summary, bullets, created_at
                """,
                (conv_id, question),
            ).fetchone()

            assistant_msg = conn.execute(
                """
                INSERT INTO conversations.messages (
                    conversation_id, role, grounded, answer_status, as_of_date,
                    hide_citations_ui, verification_meta, badge_label, lead, summary, bullets
                )
                VALUES (%s::uuid, 'assistant', %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s::jsonb)
                RETURNING id::text AS id, role, text, grounded,
                          answer_status, as_of_date, hide_citations_ui, verification_meta,
                          badge_label, lead, summary, bullets, created_at
                """,
                (
                    conv_id,
                    bool(assistant_payload["grounded"]),
                    assistant_payload.get("answerStatus") or "LEGACY_UNVERIFIED",
                    assistant_payload.get("asOfDate"),
                    bool(assistant_payload.get("hideCitationsUi", False)),
                    json.dumps(assistant_payload.get("verificationMeta") or {}, ensure_ascii=False),
                    assistant_payload["badgeLabel"],
                    assistant_payload["lead"],
                    assistant_payload["summary"],
                    json.dumps(assistant_payload.get("bullets") or [], ensure_ascii=False),
                ),
            ).fetchone()

            assert assistant_msg is not None
            has_anchors = self._citation_has_anchor_cols(conn)
            saved_citations = []
            for cit in assistant_payload.get("citations") or []:
                if has_anchors:
                    conn.execute(
                        """
                        INSERT INTO conversations.citations (
                            message_id, document_id, doc_title, location, preview, excerpt,
                            chunk_id, section_id, document_code, clause_path, stable_section_id, content_hash,
                            document_version, source_kind,
                            sheet_name, row_start, row_end, page_number, access_scope
                        )
                        VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            assistant_msg["id"],
                            cit["docId"],
                            cit["docTitle"],
                            cit["location"],
                            cit["preview"],
                            cit["excerpt"],
                            cit.get("chunkId"),
                            cit.get("sectionId"),
                            cit.get("documentCode"),
                            cit.get("clausePath"),
                            cit.get("stableSectionId") or cit.get("sectionId"),
                            cit.get("contentHash"),
                            int(cit.get("documentVersion") or 1),
                            cit.get("sourceKind") or "LEGACY_UNKNOWN",
                            cit.get("sheetName"),
                            cit.get("rowStart"),
                            cit.get("rowEnd"),
                            cit.get("pageNumber"),
                            cit.get("accessScope"),
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO conversations.citations (
                            message_id, document_id, doc_title, location, preview, excerpt,
                            chunk_id, section_id, document_version, source_kind,
                            sheet_name, row_start, row_end, page_number, access_scope
                        )
                        VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            assistant_msg["id"],
                            cit["docId"],
                            cit["docTitle"],
                            cit["location"],
                            cit["preview"],
                            cit["excerpt"],
                            cit.get("chunkId"),
                            cit.get("sectionId"),
                            int(cit.get("documentVersion") or 1),
                            cit.get("sourceKind") or "LEGACY_UNKNOWN",
                            cit.get("sheetName"),
                            cit.get("rowStart"),
                            cit.get("rowEnd"),
                            cit.get("pageNumber"),
                            cit.get("accessScope"),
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

    def get_stats(self) -> dict[str, Any]:
        with self.pool.connection() as conn:
            msg_row = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_turns,
                    COUNT(*) FILTER (WHERE grounded = TRUE OR answer_status = 'VERIFIED')::int AS verified_answered,
                    COUNT(*) FILTER (WHERE answer_status IN ('INSUFFICIENT_EVIDENCE', 'NEED_CLARIFICATION', 'CONFLICT'))::int AS refused_count,
                    COUNT(*) FILTER (WHERE answer_status = 'TECHNICAL_ERROR')::int AS error_count,
                    COUNT(*) FILTER (
                        WHERE EXISTS (SELECT 1 FROM conversations.citations c WHERE c.message_id = m.id)
                    )::int AS cited_turns
                FROM conversations.messages m
                WHERE role = 'assistant'
                """
            ).fetchone()
            fb_row = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_fb,
                    COUNT(*) FILTER (WHERE rating = 'up')::int AS up_fb,
                    COUNT(*) FILTER (WHERE rating = 'down')::int AS down_fb,
                    COUNT(DISTINCT user_id)::int AS unique_users
                FROM conversations.feedback
                """
            ).fetchone()

            total_turns = msg_row["total_turns"] if msg_row else 0
            verified_answered = msg_row["verified_answered"] if msg_row else 0
            refused_count = msg_row["refused_count"] if msg_row else 0
            error_count = msg_row["error_count"] if msg_row else 0
            cited_turns = msg_row["cited_turns"] if msg_row else 0

            total_fb = fb_row["total_fb"] if fb_row else 0
            up_fb = fb_row["up_fb"] if fb_row else 0
            down_fb = fb_row["down_fb"] if fb_row else 0
            unique_users = fb_row["unique_users"] if fb_row else 0

            # Honest metrics: None when 0 feedback (NEVER fabricate 100%!)
            satisfaction_rate = round((up_fb / total_fb) * 100) if total_fb > 0 else None
            return {
                "total_answered": total_turns,
                "total_turns": total_turns,
                "verified_answered": verified_answered,
                "refused_count": refused_count,
                "error_count": error_count,
                "cited_turns": cited_turns,
                "satisfaction_rate": satisfaction_rate,
                "feedback_count": total_fb,
                "positive_feedback_count": up_fb,
                "negative_feedback_count": down_fb,
                "unique_feedback_users_count": unique_users,
            }
