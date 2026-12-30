# ui/board.py

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.ai import daily_triage
from core.config import DEFAULTS
from core.constants import (
    OPEN_STATUSES,
    PRIORITIES,
    PRIORITY_ICONS,
    QUEUES,
    STATUS_ORDER,
    WAITING_REASONS,
)
from core.date_utils import is_overdue, normalize_due_date
from core.db import (
    add_task_note,
    delete_task_note,
    get_task_time_totals,
    list_task_notes,
    update_task,
    update_task_note,
)
from core.time_utils import format_timestamp_for_display, resolve_timezone
from ui.worklogs import format_minutes, render_task_notes

BOARD_SELECTED_TASK_KEY = "board_selected_task_id"


def _sync_board_selection(
    task_options: list[int],
    jump_task_id: int | None,
) -> int:
    """
    Keep the Board's selected task stable across Streamlit reruns.

    A task opened from Home takes priority. Otherwise, preserve the
    current Board selection if it is still available in the filtered list.
    """

    if jump_task_id in task_options:
        st.session_state[BOARD_SELECTED_TASK_KEY] = jump_task_id
    elif st.session_state.get(BOARD_SELECTED_TASK_KEY) not in task_options:
        st.session_state[BOARD_SELECTED_TASK_KEY] = task_options[0]

    return st.session_state[BOARD_SELECTED_TASK_KEY]


def _consume_selected_task_id():
    return st.session_state.pop("selected_task_id", None)


def _board_filters(tasks, selected_id, default_statuses, default_queues):
    """Reveal a Home jump target and retain its filters across subsequent reruns."""
    target = next((task for task in tasks if task.id == selected_id), None)
    if selected_id is not None and target is None:
        st.warning("The selected task is no longer available.")
    expanded = False
    filters = []
    for column, label, options, default in zip(
        st.columns(3),
        ("Status", "Queue", "Priority"),
        (STATUS_ORDER, QUEUES, PRIORITIES),
        (default_statuses, default_queues, PRIORITIES),
    ):
        key = "board_filter_" + label.lower()
        previous = key + "_default"
        if key not in st.session_state or st.session_state.get(previous) != tuple(default):
            st.session_state[key] = list(default)
            st.session_state[previous] = tuple(default)
        if target:
            value = getattr(target, label.lower())
            if value in options and value not in st.session_state[key]:
                st.session_state[key] = [*st.session_state[key], value]
                expanded = True
        filters.append(column.multiselect(label, options=options, key=key))
    if expanded:
        st.caption("Filters expanded to show the task opened from Home.")
    return filters


def render_board(
    all_tasks, intelligence, model_name: str, get_default_statuses, get_default_queues, get_setting
):
    st.subheader("Task Board")

    selected_task_id = _consume_selected_task_id()

    if selected_task_id:
        st.caption("Opened from Home dashboard.")

    open_like, due_today, overdue, waiting = intelligence.compute_kpis(all_tasks)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Open Tasks", len(open_like))
    c2.metric("Due Today", len(due_today))
    c3.metric("Overdue", len(overdue))
    c4.metric("Waiting", len(waiting))

    st.divider()

    # Daily Triage
    with st.expander("Daily Triage (AI)", expanded=False):
        st.caption("Generates a dispatcher-style triage report from your current task queue.")
        if st.button("Run Daily Triage", width="stretch", key="run_daily_triage"):
            try:
                with st.spinner("Running triage..."):
                    report = daily_triage(
                        model=model_name,
                        context=intelligence.build_ai_context(
                            all_tasks, get_setting("ai_context_task_limit")
                        ),
                        temperature=float(get_setting("llm_temperature")),
                        max_tokens=int(get_setting("llm_max_tokens")),
                    )
                st.session_state["daily_triage"] = (
                    intelligence.now.strftime("%Y-%m-%d %H:%M %Z"),
                    report,
                )
            except Exception as e:
                st.error(f"AI error: {e}")

        if "daily_triage" in st.session_state:
            generated, report = st.session_state["daily_triage"]
            st.caption(f"Snapshot from {generated}. Run again to include recent changes.")
            st.write(report)

    # Filters
    status_filter, queue_filter, prio_filter = _board_filters(
        all_tasks, selected_task_id, get_default_statuses(), get_default_queues()
    )

    filtered = [
        t
        for t in all_tasks
        if t.status in status_filter
        and getattr(t, "queue", "Personal") in queue_filter
        and t.priority in prio_filter
    ]

    # Queue grid
    display_tz = resolve_timezone(st.session_state, DEFAULTS)
    rows = []
    show_age_stale = bool(get_setting("show_age_stale_columns"))

    totals = get_task_time_totals()
    stale_ids = {t.id for t in filtered if intelligence.is_stale(t)}
    for t in filtered:
        age_days = intelligence.days_since(getattr(t, "created_at", None))
        stale_days = intelligence.stale_days(t)
        total_minutes = totals.get(t.id, 0)

        row = {
            "Overdue": "YES"
            if t.status in OPEN_STATUSES and is_overdue(t.due_date, intelligence.today)
            else "",
            "Stale": "",
            "Age": "",
            "ID": t.id,
            "Title": f"{PRIORITY_ICONS.get(t.priority, '')} {t.title}".strip(),
            "Status": t.status,
            "Waiting Reason": (getattr(t, "waiting_reason", "") if t.status == "Waiting" else ""),
            "Priority": t.priority,
            "Queue": getattr(t, "queue", "Personal"),
            "Due": t.due_date or "",
            "Time Logged": format_minutes(total_minutes),
            "Created": format_timestamp_for_display(getattr(t, "created_at", None), display_tz),
            "Updated": format_timestamp_for_display(getattr(t, "updated_at", None), display_tz),
        }

        if show_age_stale:
            row["Age"] = age_days if age_days is not None else ""
            row["Stale"] = stale_days if stale_days is not None else ""

        rows.append(row)

    df = pd.DataFrame(rows)

    st.markdown("### Queue")

    def highlight_stale(row):
        if row.get("ID") in stale_ids:
            return ["font-weight: 700"] * len(row)
        return [""] * len(row)

    df = df.loc[:, ~(df.fillna("").eq("").all())]
    styled = df.style.apply(highlight_stale, axis=1)
    st.dataframe(styled, width="stretch", hide_index=True)

    st.divider()
    st.markdown("### Task Details")

    if not filtered:
        st.info("No tasks match your filters.")
        return

    id_to_label = {t.id: f"#{t.id} | {t.title}" for t in filtered}
    task_options = list(id_to_label.keys())

    _sync_board_selection(task_options, selected_task_id)

    selected_id = st.selectbox(
        "Select task",
        options=task_options,
        format_func=lambda i: id_to_label[i],
        key=BOARD_SELECTED_TASK_KEY,
    )

    task = next(t for t in all_tasks if t.id == selected_id)

    top = st.columns([2, 1, 1, 1])
    new_title = top[0].text_input("Title", value=task.title, key=f"task_title_{task.id}")

    new_status = top[1].selectbox(
        "Status",
        STATUS_ORDER,
        key=f"task_status_{task.id}",
        index=STATUS_ORDER.index(task.status),
    )
    new_priority = top[2].selectbox(
        "Priority",
        PRIORITIES,
        key=f"task_priority_{task.id}",
        index=PRIORITIES.index(task.priority),
    )
    new_queue = top[3].selectbox(
        "Queue",
        QUEUES,
        key=f"task_queue_{task.id}",
        index=QUEUES.index(getattr(task, "queue", "Personal")),
    )

    current_waiting_reason = getattr(task, "waiting_reason", "") or ""

    if new_status == "Waiting":
        default_idx = (
            WAITING_REASONS.index(current_waiting_reason)
            if current_waiting_reason in WAITING_REASONS
            else 0
        )

        new_waiting_reason = st.selectbox(
            "Waiting reason",
            WAITING_REASONS,
            index=default_idx,
            key=f"task_waiting_{task.id}",
        )
    else:
        new_waiting_reason = None

    d1, _ = st.columns([1, 2])
    new_due = d1.text_input(
        "Due (YYYY-MM-DD or blank).",
        value=task.due_date or "",
        key=f"task_due_{task.id}",
    )

    a1, a2, _ = st.columns([1, 1, 2])

    if a1.button("Save Changes", type="primary", width="stretch"):
        normalized_due, due_error = normalize_due_date(new_due)

        if due_error:
            st.error(due_error)
        elif not new_title.strip():
            st.error("Task title cannot be empty.")
        else:
            update_task(
                task.id,
                title=new_title,
                status=new_status,
                priority=new_priority,
                due_date=normalized_due,
                queue=new_queue,
                waiting_reason=(new_waiting_reason if new_status == "Waiting" else None),
            )

            st.success("Updated.")
            st.rerun()

    if a2.button("Mark Done", width="stretch"):
        update_task(task.id, status="Done")
        st.success("Closed.")
        st.rerun()

    st.markdown("### Task Notes")
    total_minutes = totals.get(task.id, 0)
    st.caption(f"Total time logged: {format_minutes(total_minutes)}")

    task_notes_limit = int(get_setting("task_notes_limit"))

    existing_notes = list_task_notes(task.id, limit=task_notes_limit)
    render_task_notes(
        task_id=task.id,
        existing_notes=existing_notes,
        display_tz=display_tz,
        add_task_note=add_task_note,
        update_task_note=update_task_note,
        delete_task_note=delete_task_note,
        get_setting=get_setting,
    )
