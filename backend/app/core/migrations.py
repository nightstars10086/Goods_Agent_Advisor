"""Idempotent, additive migrations for existing local databases."""
from sqlalchemy import text


async def migrate_session_controls(connection):
    await connection.execute(text(
        "CREATE TABLE IF NOT EXISTS schema_migrations "
        "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    ))
    columns = {row[1] for row in (await connection.exec_driver_sql(
        "PRAGMA table_info(sessions)"
    )).fetchall()}
    additions = {
        "section_id": "ALTER TABLE sessions ADD COLUMN section_id VARCHAR(128)",
        "is_pinned": "ALTER TABLE sessions ADD COLUMN is_pinned BOOLEAN NOT NULL DEFAULT 0",
        "is_locked": "ALTER TABLE sessions ADD COLUMN is_locked BOOLEAN NOT NULL DEFAULT 0",
    }
    for name, statement in additions.items():
        if name not in columns:
            await connection.exec_driver_sql(statement)
    await connection.execute(text(
        "INSERT OR IGNORE INTO schema_migrations(version) VALUES (1)"
    ))
