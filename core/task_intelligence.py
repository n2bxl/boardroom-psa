"""One clock and ranking policy for Home, Board, and AI triage."""

from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from core.constants import OPEN_STATUSES
from core.date_utils import due_date_sort_key, is_due_today, is_overdue
from core.models import Task


@dataclass(frozen=True)
class TaskIntelligence:
    now: datetime
    stale_threshold: int

    @classmethod
    def current(cls, timezone_name, stale_threshold):
        return cls(datetime.now(ZoneInfo(timezone_name)), stale_threshold)

    @property
    def today(self):
        return self.now.date()

    def days_since(self, timestamp):
        if not timestamp:
            return None
        try:
            stamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            return None
        # Older naive timestamps use the host zone, as in timestamp display.
        elapsed = self.now.astimezone(timezone.utc) - stamp.astimezone(timezone.utc)
        return max(elapsed.days, 0)

    def stale_days(self, task):
        return self.days_since(task.updated_at or task.created_at)

    def is_stale(self, task):
        return task.status in OPEN_STATUSES and (self.stale_days(task) or 0) >= self.stale_threshold

    def compute_kpis(self, tasks):
        active = [t for t in tasks if t.status in OPEN_STATUSES]
        return (
            active,
            [t for t in active if is_due_today(t.due_date, self.today)],
            [t for t in active if is_overdue(t.due_date, self.today)],
            [t for t in active if t.status == "Waiting"],
        )

    def score(self, task: Task) -> int:
        points = {"High": 20, "Medium": 10}.get(task.priority, 0)
        if is_overdue(task.due_date, self.today):
            points += 50
        elif is_due_today(task.due_date, self.today):
            points += 30
        if task.status == "Waiting":
            points += 5
        if self.is_stale(task):
            # Preserve the original 3/7-day weighting at the default threshold.
            points += 10 if self.stale_days(task) >= self.stale_threshold + 4 else 5
        return points

    def ranked(self, tasks):
        return sorted(
            (task for task in tasks if task.status in OPEN_STATUSES),
            key=lambda t: (-self.score(t), due_date_sort_key(t.due_date), t.title.casefold(), t.id),
        )

    def build_ai_context(self, tasks, limit):
        ranked = self.ranked(tasks)
        lines = [f"DATE: {self.today.isoformat()}", "BOARD TYPE: Personal Task Board"]
        if not ranked:
            return "\n".join([*lines, "OPEN TASKS: none"])
        lines.append(f"OPEN TASKS: showing {min(len(ranked), limit)} of {len(ranked)} by urgency")
        for task in ranked[:limit]:
            reason = task.waiting_reason if task.status == "Waiting" else None
            lines.append(
                f"- title={task.title} — status={task.status} — priority={task.priority} "
                f"— queue={task.queue} — due={task.due_date or 'none'} "
                f"— due_today={'yes' if is_due_today(task.due_date, self.today) else 'no'} "
                f"— overdue={'yes' if is_overdue(task.due_date, self.today) else 'no'} "
                f"— waiting_reason={reason or 'none'} — stale_days={self.stale_days(task) or 0} "
                f"— stale={'yes' if self.is_stale(task) else 'no'} — urgency_score={self.score(task)}"
            )
        return "\n".join(lines)
