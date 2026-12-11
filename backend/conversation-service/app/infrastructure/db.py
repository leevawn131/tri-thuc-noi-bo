from pathlib import Path
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import get_settings

_pool: ConnectionPool | None = None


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


def run_migrations() -> None:
    pool = get_pool()
    migrations_dir = Path(__file__).resolve().parent.parent / "migrations"
    migration_files = sorted(migrations_dir.glob("*.sql"))

    with pool.connection() as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS conversations;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations.schema_migrations (
                filename TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        applied_rows = conn.execute("SELECT filename FROM conversations.schema_migrations").fetchall()
        applied = {row["filename"] for row in applied_rows}

        for sql_file in migration_files:
            if sql_file.name in applied:
                continue
            conn.execute(sql_file.read_text(encoding="utf-8"))
            conn.execute(
                "INSERT INTO conversations.schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                (sql_file.name,),
            )
        conn.commit()


def check_db_health() -> bool:
    pool = get_pool()
    with pool.connection() as conn:
        conn.execute("SELECT 1").fetchone()
    return True
