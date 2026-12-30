# app.py

from __future__ import annotations

from copy import deepcopy

import streamlit as st

from core.config import APP, DEFAULTS
from core.constants import OPEN_STATUSES, QUEUES, STATUS_ORDER
from core.db import init_db, list_tasks, purge_expired_items
from core.settings_store import load_settings
from core.task_intelligence import TaskIntelligence
from core.time_utils import resolve_timezone
from ui.board import render_board
from ui.home import render_home
from ui.notes import render_notes
from ui.settings import render_settings_tab
from ui.sidebar import render_sidebar


# --- Helpers ---
def get_setting(key: str):
    return st.session_state.get(key, DEFAULTS[key])


def init_settings():
    """
    Initialize the current Streamlit session from saved settings.

    setdefault preserves settings already active in the current session.
    """
    saved_settings = load_settings()

    # Use persisted retention so a stale tab cannot re-enable a disabled policy.
    days = saved_settings["retention_days"]
    if days and st.session_state.get("retention_checked") != days:
        removed = purge_expired_items(days)
        if removed:
            st.info(f"Removed {removed} expired Recycle Bin items.")
    st.session_state["retention_checked"] = days

    for key, value in saved_settings.items():
        st.session_state.setdefault(key, deepcopy(value))


def get_default_queues():
    v = get_setting("default_queues")
    return QUEUES if v == "ALL" else v


def get_default_statuses():
    v = get_setting("default_statuses")
    if v == "ALL":
        return STATUS_ORDER
    if v == "OPEN":
        return OPEN_STATUSES
    return v


def init_navigation_state():
    st.session_state.setdefault("selected_task_id", None)
    st.session_state.setdefault("selected_note_id", None)
    st.session_state.setdefault("board_selected_task_id", None)


# --- Tabs ---
def render_tabs():
    tab_names = get_setting("tabs")
    tabs = st.tabs(tab_names)

    tasks = list_tasks()
    intelligence = TaskIntelligence.current(
        resolve_timezone(st.session_state, DEFAULTS), get_setting("stale_days_threshold")
    )
    registry = {
        "Home": lambda: render_home(get_setting, tasks, intelligence),
        "Board": lambda: render_board(
            all_tasks=tasks,
            intelligence=intelligence,
            model_name=get_setting("ollama_model"),
            get_default_statuses=get_default_statuses,
            get_default_queues=get_default_queues,
            get_setting=get_setting,
        ),
        "Notes": lambda: render_notes(get_setting, tasks),
        "Settings": lambda: render_settings_tab(get_setting),
    }

    for tab_obj, name in zip(tabs, tab_names):
        with tab_obj:
            registry[name]()


def main():
    init_db()
    init_settings()
    init_navigation_state()

    st.title(APP["title"])
    render_sidebar(get_setting)
    render_tabs()


st.set_page_config(page_title=APP["title"], page_icon=APP["page_icon"], layout=APP["layout"])

if __name__ == "__main__":
    main()
