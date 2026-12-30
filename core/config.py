# core/config.py

from __future__ import annotations

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATABASE_PATH = DATA_DIR / "life.db"
SETTINGS_PATH = DATA_DIR / "settings.json"

APP = {
    "title": "Boardroom",
    "page_icon": "🏛️",
    "layout": "wide"
}

DEFAULTS = { # TODO: complete AI integrations
    # AI
    "ollama_model": "gpt-oss:20b",
    "llm_temperature": 0.2,
    "llm_max_tokens": 512,
    "ai_context_task_limit": 20,

    # UI sizes
    "task_note_height": 120,
    "note_body_height": 180,

    # Filters
    "default_queues": "ALL",
    "default_statuses": "OPEN",

    # Tabs
    "tabs": ["Home", "Board", "Notes", "Settings"],

    # Age + Staleness
    "stale_days_threshold": 3,
    "show_age_stale_columns": True,

    # Time
    "timezone_override": "",
    "use_system_timezone": True,

    # Home
    "recent_activity_limit": 8,
    "note_preview_length": 50,
    "today_focus_limit": 6,
    "recent_notes_limit": 20,

    # Retention in days. Zero keeps records until an explicit purge.
    "retention_days": 0,

    # Worklog
    "time_log_step_minutes": 5,
    "task_notes_limit": 25,
}