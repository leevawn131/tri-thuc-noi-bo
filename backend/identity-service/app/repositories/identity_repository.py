from typing import Any
from psycopg_pool import ConnectionPool

from app.core.security import build_initials


class IdentityRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def _base_user_select(self) -> str:
        return """
            SELECT
                u.id::text AS id,
                u.email,
                u.password_hash,
                u.full_name,
                u.initials,
                u.title,
                u.role_code,
                r.label AS role_label,
                d.name AS department,
                u.status,
                u.last_active_at,
                COALESCE(
                    ARRAY_AGG(rp.permission_code ORDER BY rp.permission_code)
                    FILTER (WHERE rp.permission_code IS NOT NULL),
                    ARRAY[]::text[]
                ) AS permissions
            FROM identity.users u
            JOIN identity.roles r ON r.code = u.role_code
            JOIN identity.departments d ON d.id = u.department_id
            LEFT JOIN identity.role_permissions rp ON rp.role_code = u.role_code
        """

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        sql = (
            self._base_user_select()
            + " WHERE LOWER(u.email) = LOWER(%s) GROUP BY u.id, r.label, d.name"
        )
        with self.pool.connection() as conn:
            return conn.execute(sql, (email.strip(),)).fetchone()

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        sql = (
            self._base_user_select()
            + " WHERE u.id::text = %s GROUP BY u.id, r.label, d.name"
        )
        with self.pool.connection() as conn:
            return conn.execute(sql, (user_id,)).fetchone()

    def touch_last_active(self, user_id: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE identity.users SET last_active_at = NOW(), updated_at = NOW() WHERE id::text = %s",
                (user_id,),
            )
            conn.commit()

    def list_users(self) -> list[dict[str, Any]]:
        sql = (
            self._base_user_select()
            + " GROUP BY u.id, r.label, d.name ORDER BY u.created_at DESC, u.full_name ASC"
        )
        with self.pool.connection() as conn:
            return conn.execute(sql).fetchall()

    def _get_or_create_department_id(self, conn, department_name: str) -> str:
        row = conn.execute(
            "SELECT id::text AS id FROM identity.departments WHERE name = %s",
            (department_name,),
        ).fetchone()
        if row:
            return row["id"]
        created = conn.execute(
            "INSERT INTO identity.departments (name) VALUES (%s) RETURNING id::text AS id",
            (department_name,),
        ).fetchone()
        return created["id"]

    def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        full_name: str,
        title: str,
        role_code: str,
        department_name: str,
    ) -> dict[str, Any]:
        clean_name = full_name.strip()
        clean_email = email.strip().lower()
        clean_title = title.strip()
        initials = build_initials(clean_name)

        with self.pool.connection() as conn:
            dept_id = self._get_or_create_department_id(conn, department_name.strip())
            created = conn.execute(
                """
                INSERT INTO identity.users (
                    email, password_hash, full_name, initials, title, role_code, department_id, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::uuid, 'ACTIVE')
                RETURNING id::text AS id
                """,
                (clean_email, password_hash, clean_name, initials, clean_title, role_code, dept_id),
            ).fetchone()
            conn.commit()

        user = self.get_user_by_id(created["id"])
        assert user is not None
        return user

    def update_user(
        self,
        user_id: str,
        *,
        full_name: str | None = None,
        email: str | None = None,
        title: str | None = None,
        role_code: str | None = None,
        department_name: str | None = None,
        status: str | None = None,
        password_hash: str | None = None,
    ) -> dict[str, Any] | None:
        fields: list[str] = []
        params: list[Any] = []

        with self.pool.connection() as conn:
            if full_name is not None:
                clean_name = full_name.strip()
                fields.append("full_name = %s")
                params.append(clean_name)
                fields.append("initials = %s")
                params.append(build_initials(clean_name))
            if email is not None:
                fields.append("email = %s")
                params.append(email.strip().lower())
            if title is not None:
                fields.append("title = %s")
                params.append(title.strip())
            if role_code is not None:
                fields.append("role_code = %s")
                params.append(role_code)
            if department_name is not None:
                dept_id = self._get_or_create_department_id(conn, department_name.strip())
                fields.append("department_id = %s::uuid")
                params.append(dept_id)
            if status is not None:
                fields.append("status = %s")
                params.append(status)
            if password_hash is not None:
                fields.append("password_hash = %s")
                params.append(password_hash)

            if fields:
                fields.append("updated_at = NOW()")
                params.append(user_id)
                sql = f"UPDATE identity.users SET {', '.join(fields)} WHERE id::text = %s RETURNING id::text AS id"
                row = conn.execute(sql, tuple(params)).fetchone()
                conn.commit()
                if not row:
                    return None

        return self.get_user_by_id(user_id)

    def get_settings(self) -> dict[str, Any]:
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                SELECT strictness, tone, always_show_citations, upload_permission, remind_stale_documents
                FROM identity.system_settings
                WHERE id = 1
                """
            ).fetchone()
            if row:
                return row
            conn.execute("INSERT INTO identity.system_settings (id) VALUES (1) ON CONFLICT DO NOTHING")
            conn.commit()
            return {
                "strictness": "strict",
                "tone": "friendly",
                "always_show_citations": True,
                "upload_permission": "leaders",
                "remind_stale_documents": True,
            }

    def update_settings(
        self,
        *,
        strictness: str,
        tone: str,
        always_show_citations: bool,
        upload_permission: str,
        remind_stale_documents: bool,
    ) -> dict[str, Any]:
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO identity.system_settings (
                    id, strictness, tone, always_show_citations, upload_permission, remind_stale_documents, updated_at
                )
                VALUES (1, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    strictness = EXCLUDED.strictness,
                    tone = EXCLUDED.tone,
                    always_show_citations = EXCLUDED.always_show_citations,
                    upload_permission = EXCLUDED.upload_permission,
                    remind_stale_documents = EXCLUDED.remind_stale_documents,
                    updated_at = NOW()
                RETURNING strictness, tone, always_show_citations, upload_permission, remind_stale_documents
                """,
                (strictness, tone, always_show_citations, upload_permission, remind_stale_documents),
            ).fetchone()
            conn.commit()
            assert row is not None
            return row

    def get_stats(self) -> dict[str, int]:
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_users,
                    COUNT(*) FILTER (WHERE status = 'ACTIVE')::int AS active_users_count,
                    COUNT(*) FILTER (WHERE role_code IN ('ADMIN', 'KNOWLEDGE_MANAGER'))::int AS manager_count
                FROM identity.users
                """
            ).fetchone()
            return row or {"total_users": 0, "active_users_count": 0, "manager_count": 0}
