"""Standalone notes. Ordinary reads and writes only see active rows."""

from core.models import Note


def _values(title, body, tags, task_id):
    if not title.strip() or not body.strip():
        raise ValueError("Title and body are required.")
    return title.strip(), body.strip(), (tags or "").strip() or None, task_id


def create(conn, now, title, body, tags, task_id):
    conn.execute(
        """INSERT INTO notes (title, body, tags, task_id, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (*_values(title, body, tags, task_id), now, now),
    )


def update(conn, now, note_id, title, body, tags, task_id):
    cur = conn.execute(
        """UPDATE notes SET title=?, body=?, tags=?, task_id=?, updated_at=?
           WHERE id=? AND deleted_at IS NULL""",
        (*_values(title, body, tags, task_id), now, note_id),
    )
    if not cur.rowcount:
        raise ValueError("Note not found.")


def get(conn, note_id):
    row = conn.execute(
        "SELECT * FROM notes WHERE id=? AND deleted_at IS NULL", (note_id,)
    ).fetchone()
    return Note(**dict(row)) if row else None


def find(conn, limit, query=""):
    sql = "SELECT * FROM notes WHERE deleted_at IS NULL"
    params = ()
    if query.strip():
        sql += " AND (title LIKE ? OR body LIKE ? OR COALESCE(tags,'') LIKE ?)"
        params = (f"%{query.strip()}%",) * 3
    sql += " ORDER BY COALESCE(updated_at, created_at) DESC, created_at DESC, id DESC LIMIT ?"
    return [Note(**dict(row)) for row in conn.execute(sql, (*params, limit))]
