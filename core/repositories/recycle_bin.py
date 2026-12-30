"""Shared state transitions for standalone notes and task worklogs."""

from datetime import datetime, timedelta, timezone

from core.models import DeletedItem
from core.repositories.worklogs import touch
from core.settings_store import INT_RANGES

_TABLES = {"note": "notes", "worklog": "task_notes"}


def entries(conn):
    rows = conn.execute("""
        SELECT 'note' AS kind, id, title, body, task_id, deleted_at, NULL AS minutes
        FROM notes WHERE deleted_at IS NOT NULL
        UNION ALL
        SELECT 'worklog', w.id, t.title, w.body, w.task_id, w.deleted_at, w.time_spent_minutes
        FROM task_notes w JOIN tasks t ON t.id=w.task_id WHERE w.deleted_at IS NOT NULL
        ORDER BY deleted_at DESC, kind, id DESC
    """)
    return [DeletedItem(**dict(row)) for row in rows]


def transition(conn, kind, item_id, action, now, expected_deleted_at=None):
    if kind not in _TABLES:
        raise ValueError("Unknown record type.")
    table = _TABLES[kind]
    params = (item_id,)
    if action == "delete":
        sql = f"UPDATE {table} SET deleted_at=? WHERE id=? AND deleted_at IS NULL"
        params = (now, item_id)
    elif action in ("restore", "purge"):
        operation = "DELETE FROM" if action == "purge" else "UPDATE"
        sql = f"{operation} {table}"
        if action == "restore":
            sql += " SET deleted_at=NULL"
        sql += " WHERE id=? AND deleted_at IS NOT NULL"
        if expected_deleted_at is not None:
            sql += " AND deleted_at=?"
            params += (expected_deleted_at,)
    else:
        raise ValueError("Unknown recycle bin action.")
    row = conn.execute(sql + " RETURNING task_id", params).fetchone()
    if row is None:
        raise ValueError("Task note not found." if kind == "worklog" else "Note not found.")
    if kind == "worklog" and action != "purge":
        touch(conn, row["task_id"], now)


def purge_expired(conn, days, now):
    low, high = INT_RANGES["retention_days"]
    if type(days) is not int or not low <= days <= high:
        raise ValueError("Invalid retention period.")
    if not days:
        return 0
    cutoff = datetime.fromisoformat(now).astimezone(timezone.utc) - timedelta(days=days)
    count = 0
    for table in _TABLES.values():
        count += conn.execute(
            f"DELETE FROM {table} WHERE julianday(deleted_at) <= julianday(?)",
            (cutoff.isoformat(),),
        ).rowcount
    return count
