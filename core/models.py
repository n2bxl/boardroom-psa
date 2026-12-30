from dataclasses import dataclass
from typing import Optional


@dataclass
class Task:
    id: int
    title: str
    priority: str
    due_date: Optional[str]
    status: str
    created_at: str
    updated_at: Optional[str]
    queue: str = "Personal"
    waiting_reason: Optional[str] = None


@dataclass
class Note:
    id: int
    title: str
    body: str
    tags: Optional[str]
    created_at: str
    updated_at: Optional[str] = None
    task_id: Optional[int] = None
    deleted_at: Optional[str] = None


@dataclass
class TaskNote:
    id: int
    task_id: int
    body: str
    created_at: str
    time_spent_minutes: Optional[int] = None


@dataclass
class RecentTaskActivity:
    id: int
    task_id: int
    task_title: str
    priority: str
    body: str
    created_at: str
    time_spent_minutes: Optional[int] = None


@dataclass(frozen=True)
class DeletedItem:
    kind: str
    id: int
    title: str
    body: str
    task_id: Optional[int]
    deleted_at: str
    minutes: Optional[int]
