# core/db.py

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from typing import Optional

from core.config import DATABASE_PATH
from core.migrations import (
    MIGRATIONS,
    create_database_backup,
    get_schema_version,
    run_pending_migrations,
    set_schema_version,
)
from core.models import DeletedItem, Note, RecentTaskActivity, Task, TaskNote
from core.repositories import notes, recycle_bin, tasks, worklogs
from core.time_utils import utc_now_iso

DB_PATH = DATABASE_PATH

BASELINE_SCHEMA_VERSION = 1
CURRENT_SCHEMA_VERSION = 3


BASELINE_REQUIRED_SCHEMA: dict[
    str,
    frozenset[str],
] = {
    "tasks": frozenset(
        {
            "id",
            "title",
            "priority",
            "due_date",
            "status",
            "created_at",
            "updated_at",
            "queue",
            "waiting_reason",
        }
    ),
    "notes": frozenset(
        {
            "id",
            "title",
            "body",
            "tags",
            "created_at",
            "updated_at",
            "task_id",
        }
    ),
    "task_notes": frozenset(
        {
            "id",
            "task_id",
            "body",
            "created_at",
            "time_spent_minutes",
        }
    ),
}

VERSION_2_SCHEMA = {
    **BASELINE_REQUIRED_SCHEMA,
    "task_notes": (BASELINE_REQUIRED_SCHEMA["task_notes"] | frozenset({"deleted_at"})),
}


REQUIRED_SCHEMA = {
    **VERSION_2_SCHEMA,
    "notes": VERSION_2_SCHEMA["notes"] | {"deleted_at"},
}


class UnsupportedDatabaseVersionError(RuntimeError):
    """Raised when Boardroom cannot safely open a database version."""


class DatabaseSchemaError(RuntimeError):
    """Raised when the database does not match the expected schema."""


@contextmanager
def transaction():
    """Commit or roll back, then release SQLite resources deterministically."""
    with closing(get_conn()) as conn, conn:
        yield conn


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)

    # Enable foreign key enforcement (SQLite disables it by default)
    conn.execute("PRAGMA foreign_keys = ON;")

    conn.row_factory = sqlite3.Row

    return conn


def validate_supported_schema_version(
    version: int,
) -> None:
    version = int(version)

    if version < 0:
        raise UnsupportedDatabaseVersionError("Database schema version cannot be negative.")

    if version > CURRENT_SCHEMA_VERSION:
        raise UnsupportedDatabaseVersionError(
            f"Database schema version {version} "
            "is newer than this Boardroom build "
            f"supports "
            f"({CURRENT_SCHEMA_VERSION})."
        )


def get_schema_issues(
    connection: sqlite3.Connection, required_schema: Optional[dict[str, frozenset[str]]] = None
) -> list[str]:

    expected_schema = REQUIRED_SCHEMA if required_schema is None else required_schema

    table_rows = connection.execute(
        """
        SELECT name
        FROM sqlite_schema
        WHERE type = 'table';
        """
    ).fetchall()

    table_names = {str(row[0]) for row in table_rows}

    issues: list[str] = []

    missing_tables = sorted(set(expected_schema) - table_names)

    if missing_tables:
        issues.append("missing tables: " + ", ".join(missing_tables))

    for (
        table_name,
        required_columns,
    ) in expected_schema.items():
        if table_name not in table_names:
            continue

        column_rows = connection.execute(f'PRAGMA table_info("{table_name}");').fetchall()

        existing_columns = {str(row[1]) for row in column_rows}

        missing_columns = sorted(required_columns - existing_columns)

        if missing_columns:
            issues.append(f"{table_name} missing columns: " + ", ".join(missing_columns))

    return issues


def _initialize_baseline_schema(conn: sqlite3.Connection) -> None:
    """
    Create or normalize an unversioned database
    to Boardroom's version-1 baseline.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            priority TEXT NOT NULL
                DEFAULT 'Medium',
            due_date TEXT,
            status TEXT NOT NULL
                DEFAULT 'New',
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            tags TEXT,
            created_at TEXT NOT NULL
        );
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS
            task_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (task_id)
                REFERENCES tasks(id)
                ON DELETE CASCADE
        );
        """
    )

    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS
            idx_task_notes_created
        ON task_notes(created_at DESC);
        """
    )

    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS
            idx_task_notes_task_id
        ON task_notes(task_id);
        """
    )

    ensure_columns(conn)

    schema_issues = get_schema_issues(
        conn,
        BASELINE_REQUIRED_SCHEMA,
    )

    if schema_issues:
        raise DatabaseSchemaError(
            "Unversioned database does not "
            "match Boardroom's baseline schema: " + "; ".join(schema_issues)
        )

    set_schema_version(
        conn,
        BASELINE_SCHEMA_VERSION,
    )


def _validate_current_schema(conn: sqlite3.Connection) -> None:
    issues = get_schema_issues(conn)
    if issues:
        raise DatabaseSchemaError(
            "Database schema does not match Boardroom's expected schema: " + "; ".join(issues)
        )


def init_db() -> None:
    with transaction() as conn:
        version = get_schema_version(conn)
        validate_supported_schema_version(version)
        if version == 0:
            if conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                create_database_backup(conn, DB_PATH, next_version=BASELINE_SCHEMA_VERSION)
            # SQLite DDL needs an explicit transaction, including ALTER TABLE.
            conn.execute("BEGIN IMMEDIATE")
            if get_schema_version(conn) == 0:
                _initialize_baseline_schema(conn)
            conn.commit()

        run_pending_migrations(
            connection=conn,
            database_path=DB_PATH,
            target_version=CURRENT_SCHEMA_VERSION,
            migrations=MIGRATIONS,
            validate_target=_validate_current_schema,
        )
        _validate_current_schema(conn)


def ensure_columns(conn: sqlite3.Connection) -> None:
    """Normalize legacy columns in the caller's transaction."""
    # --- TASKS ---
    task_cols = conn.execute("PRAGMA table_info(tasks);").fetchall()
    task_existing = {c["name"] for c in task_cols}

    if "queue" not in task_existing:
        conn.execute("ALTER TABLE tasks ADD COLUMN queue TEXT NOT NULL DEFAULT 'Personal';")

    if "updated_at" not in task_existing:
        conn.execute("ALTER TABLE tasks ADD COLUMN updated_at TEXT;")

    if "waiting_reason" not in task_existing:
        conn.execute("ALTER TABLE tasks ADD COLUMN waiting_reason TEXT;")

    # --- TASK NOTES ---
    task_note_cols = conn.execute("PRAGMA table_info(task_notes);").fetchall()
    task_note_existing = {c["name"] for c in task_note_cols}

    if "time_spent_minutes" not in task_note_existing:
        conn.execute("ALTER TABLE task_notes ADD COLUMN time_spent_minutes INTEGER;")

    # --- NOTES ---
    note_cols = conn.execute("PRAGMA table_info(notes);").fetchall()
    note_existing = {c["name"] for c in note_cols}

    if "updated_at" not in note_existing:
        conn.execute("ALTER TABLE notes ADD COLUMN updated_at TEXT;")

    if "task_id" not in note_existing:
        conn.execute(
            "ALTER TABLE notes ADD COLUMN task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL;"
        )


_UNCHANGED = object()


def get_task(task_id: int) -> Optional[Task]:
    with transaction() as conn:
        return tasks.get(conn, task_id)


def add_task(
    title: str,
    priority: str,
    due_date: Optional[str],
    queue="Personal",
    status="New",
    waiting_reason=None,
    *,
    initial_note=None,
) -> int:
    now = utc_now_iso()
    with transaction() as conn:
        task_id = tasks.create(
            conn,
            now,
            title=title,
            priority=priority,
            due_date=due_date,
            queue=queue,
            status=status,
            waiting_reason=waiting_reason,
        )
        if initial_note and initial_note.strip():
            worklogs.create(conn, now, task_id, initial_note, None)
        return task_id


def list_tasks(status: Optional[str] = None) -> list[Task]:
    with transaction() as conn:
        return tasks.list_tasks(conn, status)


def update_task(
    task_id: int,
    *,
    title=_UNCHANGED,
    status=None,
    priority=None,
    due_date=_UNCHANGED,
    queue=None,
    waiting_reason=_UNCHANGED,
) -> None:
    changes = {
        key: value
        for key, value in (("status", status), ("priority", priority), ("queue", queue))
        if value is not None
    }
    for key, value in (
        ("title", title),
        ("due_date", due_date),
        ("waiting_reason", waiting_reason),
    ):
        if value is not _UNCHANGED:
            changes[key] = value
    with transaction() as conn:
        tasks.update(conn, task_id, utc_now_iso(), **changes)


def update_task_title(task_id: int, title: str) -> None:
    update_task(task_id, title=title)


def add_note(title: str, body: str, tags: Optional[str], task_id=None) -> None:
    with transaction() as conn:
        notes.create(conn, utc_now_iso(), title, body, tags, task_id)


def get_note(note_id: int) -> Optional[Note]:
    with transaction() as conn:
        return notes.get(conn, note_id)


def update_note(note_id: int, title: str, body: str, tags: Optional[str], task_id=None) -> None:
    with transaction() as conn:
        notes.update(conn, utc_now_iso(), note_id, title, body, tags, task_id)


def list_notes(limit: int = 50) -> list[Note]:
    return search_notes("", limit)


def list_recent_notes(limit: int = 5) -> list[Note]:
    return list_notes(limit)


def search_notes(query: str, limit: int = 50) -> list[Note]:
    with transaction() as conn:
        return notes.find(conn, limit, query)


def get_task_time_totals() -> dict[int, int]:
    with transaction() as conn:
        return worklogs.totals(conn)


def get_task_time_total(task_id: int) -> int:
    with transaction() as conn:
        return worklogs.totals(conn, task_id).get(task_id, 0)


def list_recent_task_activity(limit: int = 8) -> list[RecentTaskActivity]:
    with transaction() as conn:
        return worklogs.activity(conn, limit)


def list_task_notes(task_id: int, limit: int = 50) -> list[TaskNote]:
    with transaction() as conn:
        return worklogs.history(conn, task_id, limit)


def add_task_note(task_id: int, body: str, time_spent_minutes: Optional[int] = None) -> None:
    with transaction() as conn:
        worklogs.create(conn, utc_now_iso(), task_id, body, time_spent_minutes)


def update_task_note(note_id: int, body: str, time_spent_minutes: Optional[int] = None) -> None:
    with transaction() as conn:
        worklogs.update(conn, utc_now_iso(), note_id, body, time_spent_minutes)


def delete_task_note(note_id: int) -> None:
    with transaction() as conn:
        recycle_bin.transition(conn, "worklog", note_id, "delete", utc_now_iso())


def delete_note(note_id: int) -> None:
    with transaction() as conn:
        recycle_bin.transition(conn, "note", note_id, "delete", utc_now_iso())


def list_deleted_items() -> list[DeletedItem]:
    with transaction() as conn:
        return recycle_bin.entries(conn)


def restore_item(item: DeletedItem) -> None:
    with transaction() as conn:
        recycle_bin.transition(conn, item.kind, item.id, "restore", utc_now_iso(), item.deleted_at)


def purge_item(item: DeletedItem) -> None:
    with transaction() as conn:
        recycle_bin.transition(conn, item.kind, item.id, "purge", utc_now_iso(), item.deleted_at)


def purge_expired_items(days: int) -> int:
    with transaction() as conn:
        return recycle_bin.purge_expired(conn, days, utc_now_iso())
