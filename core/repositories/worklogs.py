"""Worklog operations and active-only reporting."""

from core.models import RecentTaskActivity, TaskNote


def _validate(body, minutes):
    if not body.strip():
        raise ValueError("Task note cannot be empty.")
    if minutes is not None and (type(minutes) is not int or minutes < 0):
        raise ValueError("Minutes must be a nonnegative whole number.")


def touch(conn, task_id, now):
    conn.execute("UPDATE tasks SET updated_at=? WHERE id=?", (now, task_id))


def create(conn, now, task_id, body, minutes):
    _validate(body, minutes)
    conn.execute(
        """INSERT INTO task_notes (task_id, body, created_at, time_spent_minutes)
           VALUES (?, ?, ?, ?)""",
        (task_id, body.strip(), now, minutes or None),
    )
    touch(conn, task_id, now)


def update(conn, now, note_id, body, minutes):
    _validate(body, minutes)
    # Omitted time preserves the original. An explicit zero clears it.
    cur = conn.execute(
        """UPDATE task_notes SET body=?,
             time_spent_minutes=CASE WHEN ? IS NULL THEN time_spent_minutes ELSE NULLIF(?, 0) END
           WHERE id=? AND deleted_at IS NULL RETURNING task_id""",
        (body.strip(), minutes, minutes, note_id),
    )
    row = cur.fetchone()
    if not row:
        raise ValueError("Task note not found.")
    touch(conn, row["task_id"], now)


def history(conn, task_id, limit):
    rows = conn.execute(
        """SELECT id, task_id, body, created_at, time_spent_minutes FROM task_notes
           WHERE task_id=? AND deleted_at IS NULL ORDER BY created_at DESC, id DESC LIMIT ?""",
        (task_id, limit),
    )
    return [TaskNote(**dict(row)) for row in rows]


def totals(conn, task_id=None):
    sql = """SELECT task_id, COALESCE(SUM(time_spent_minutes), 0) AS minutes
             FROM task_notes WHERE deleted_at IS NULL"""
    params = ()
    if task_id is not None:
        sql += " AND task_id=?"
        params = (task_id,)
    return dict(conn.execute(sql + " GROUP BY task_id", params))


def activity(conn, limit):
    rows = conn.execute(
        """SELECT tn.id, tn.task_id, t.title AS task_title, t.priority,
                  tn.body, tn.created_at, tn.time_spent_minutes
           FROM task_notes tn JOIN tasks t ON tn.task_id=t.id
           WHERE tn.deleted_at IS NULL ORDER BY tn.created_at DESC, tn.id DESC LIMIT ?""",
        (limit,),
    )
    return [RecentTaskActivity(**dict(row)) for row in rows]
