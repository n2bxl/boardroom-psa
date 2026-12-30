"""Task validation and SQL. The caller owns the transaction."""

from core.constants import PRIORITIES, QUEUES, STATUS_ORDER, WAITING_REASONS
from core.date_utils import normalize_due_date
from core.models import Task


def _fields(title, priority, due_date, queue, status, waiting_reason):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Task title cannot be empty.")
    for name, value, choices in (
        ("status", status, STATUS_ORDER),
        ("priority", priority, PRIORITIES),
        ("queue", queue, QUEUES),
    ):
        if value not in choices:
            raise ValueError(f"Invalid task {name}.")
    if status != "Waiting" or waiting_reason in ("", WAITING_REASONS[0]):
        waiting_reason = None
    if waiting_reason is not None and waiting_reason not in WAITING_REASONS:
        raise ValueError("Invalid waiting reason.")
    due, error = normalize_due_date(due_date)
    if error:
        raise ValueError(error)
    return title.strip(), priority, due, queue, status, waiting_reason


def get(conn, task_id):
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return Task(**dict(row)) if row else None


def list_tasks(conn, status=None):
    sql = "SELECT * FROM tasks"
    params = ()
    if status:
        sql += " WHERE status = ?"
        params = (status,)
    sql += " ORDER BY (due_date IS NULL), due_date, created_at DESC, id DESC"
    return [Task(**dict(row)) for row in conn.execute(sql, params)]


def create(conn, now, **fields):
    values = _fields(**fields)
    cur = conn.execute(
        """INSERT INTO tasks (title, priority, due_date, queue, status, waiting_reason,
                              created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (*values, now, now),
    )
    return cur.lastrowid


def update(conn, task_id, now, **changes):
    conn.execute("BEGIN IMMEDIATE")
    current = get(conn, task_id)
    if current is None:
        raise ValueError("Task not found.")
    fields = {
        name: getattr(current, name)
        for name in ("title", "priority", "due_date", "queue", "status", "waiting_reason")
    }
    values = _fields(**(fields | changes))
    conn.execute(
        """UPDATE tasks SET title=?, priority=?, due_date=?, queue=?, status=?,
                            waiting_reason=?, updated_at=? WHERE id=?""",
        (*values, now, task_id),
    )
