from pathlib import Path
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import get_settings
from app.core.security import build_initials, hash_password

_pool: ConnectionPool | None = None

SEED_DEMO_USERS = [
    ("minh.anh@knowdesk.vn", "Admin@123", "Minh Anh", "Quản trị hệ thống ĐH Vinh", "ADMIN", "Ban Giám hiệu", "ACTIVE"),
    ("lan.phuong@knowdesk.vn", "Manager@123", "Lan Phương", "Chuyên viên quản lý tri thức", "KNOWLEDGE_MANAGER", "Phòng Đào tạo", "ACTIVE"),
    ("hoang.nam@knowdesk.vn", "Employee@123", "Hoàng Nam", "Chuyên viên đào tạo", "EMPLOYEE", "Phòng Đào tạo", "ACTIVE"),
    ("thu.ha@knowdesk.vn", "Employee@123", "Thu Hà", "Chuyên viên công tác HSSV", "EMPLOYEE", "Phòng CT HSSV", "ACTIVE"),
    ("quoc.bao@knowdesk.vn", "Employee@123", "Quốc Bảo", "Chuyên viên tài chính", "EMPLOYEE", "Phòng KH-TC", "INACTIVE"),
]


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = ConnectionPool(
            conninfo=settings.database_dsn,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def run_migrations_and_seed() -> None:
    pool = get_pool()
    migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
    migration_files = sorted(migrations_dir.glob("*.sql"))

    with pool.connection() as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS identity;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS identity.schema_migrations (
                filename TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        applied_rows = conn.execute("SELECT filename FROM identity.schema_migrations").fetchall()
        applied = {row["filename"] for row in applied_rows}

        for sql_file in migration_files:
            if sql_file.name in applied:
                continue
            sql = sql_file.read_text(encoding="utf-8")
            conn.execute(sql)
            conn.execute(
                "INSERT INTO identity.schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                (sql_file.name,),
            )

        if get_settings().should_seed_demo_users:
            for email, raw_password, full_name, title, role_code, dept_name, status in SEED_DEMO_USERS:
                existing = conn.execute(
                    "SELECT id FROM identity.users WHERE email = %s",
                    (email,),
                ).fetchone()
                if existing:
                    continue
                dept = conn.execute(
                    "SELECT id FROM identity.departments WHERE name = %s",
                    (dept_name,),
                ).fetchone()
                if not dept:
                    dept = conn.execute(
                        "INSERT INTO identity.departments (name) VALUES (%s) RETURNING id",
                        (dept_name,),
                    ).fetchone()
                conn.execute(
                    """
                    INSERT INTO identity.users (
                        email, password_hash, full_name, initials, title, role_code, department_id, status
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (email) DO NOTHING
                    """,
                    (
                        email,
                        hash_password(raw_password),
                        full_name,
                        build_initials(full_name),
                        title,
                        role_code,
                        dept["id"],
                        status,
                    ),
                )
        conn.commit()


def check_db_health() -> bool:
    pool = get_pool()
    with pool.connection() as conn:
        conn.execute("SELECT 1").fetchone()
    return True
