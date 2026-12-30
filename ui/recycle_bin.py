"""Recovery and permanent removal of deleted records."""

import streamlit as st

from core import db
from core.config import DEFAULTS
from core.time_utils import format_timestamp_for_display, resolve_timezone
from ui.text_utils import preview_text
from ui.worklogs import format_minutes


def render_recycle_bin():
    st.divider()
    st.subheader("Recycle Bin")
    if message := st.session_state.pop("bin_message", None):
        st.success(message)
    items = db.list_deleted_items()
    if not items:
        st.caption("No deleted notes or worklogs.")
        st.session_state.pop("bin_confirm", None)
        return

    zone = resolve_timezone(st.session_state, DEFAULTS)
    choices = {(item.kind, item.id, item.deleted_at): item for item in items}

    def label(key):
        item = choices[key]
        timestamp = format_timestamp_for_display(item.deleted_at, zone)
        return f"{item.kind.title()} #{item.id} · {item.title} · {timestamp}"

    key = st.selectbox("Deleted item", list(choices), format_func=label, key="bin_selection")
    item = choices[key]
    if st.session_state.get("bin_confirm") != key:
        st.session_state.pop("bin_confirm", None)
    if item.task_id is not None:
        st.caption(
            f"Task #{item.task_id}" + (f" · {format_minutes(item.minutes)}" if item.minutes else "")
        )
    st.text(preview_text(item.body, 300))
    try:
        if st.session_state.get("bin_confirm") == key:
            st.warning("Permanently delete this item? This cannot be undone.")
            confirm, cancel = st.columns(2)
            if cancel.button("Cancel", key="bin_cancel"):
                st.session_state.pop("bin_confirm", None)
                st.rerun()
            if confirm.button("Confirm permanent deletion", key="bin_confirm_purge"):
                db.purge_item(item)
                st.session_state["bin_message"] = "Item permanently deleted."
                st.session_state.pop("bin_confirm", None)
                st.rerun()
        else:
            restore, purge = st.columns(2)
            if restore.button("Restore", key="bin_restore"):
                db.restore_item(item)
                st.session_state["bin_message"] = "Item restored."
                st.rerun()
            if purge.button("Delete permanently", key="bin_purge"):
                st.session_state["bin_confirm"] = key
                st.rerun()
    except ValueError:
        st.warning("This item has changed. Refresh the page and try again.")
