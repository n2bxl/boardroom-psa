import sqlite3
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from streamlit.testing.v1 import AppTest

from core import db, db_health, settings_store
from core.config import DEFAULTS
from core.migrations import MigrationError
from core.settings_store import load_settings
from core.task_intelligence import TaskIntelligence
from ui import board


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "  "},
        {"priority": "bad"},
        {"queue": "bad"},
        {"status": "bad"},
        {"status": "Waiting", "waiting_reason": "bad"},
    ],
)
def test_invalid_task_writes_are_atomic(temp_db, bad):
    fields = dict(title="Test", priority="Medium", due_date=None)
    with pytest.raises(ValueError):
        db.add_task(**(fields | bad))
    assert db.list_tasks() == []
    task = db.add_task(**fields)
    before = db.get_task(task)
    with pytest.raises(ValueError):
        db.update_task(task, **({"title": "Edited"} | bad))
    assert db.get_task(task) == before


def test_mark_done_clears_reason(temp_db):
    task = db.add_task("Test", "High", None, status="Waiting", waiting_reason="External")
    db.update_task(task, priority="Medium")
    assert db.get_task(task).waiting_reason == "External"
    db.update_task(task, status="Done")
    assert db.get_task(task).waiting_reason is None


def test_initial_note_failure_rolls_back_task(temp_db, monkeypatch):
    def fail(*args):
        raise sqlite3.OperationalError("simulated error")

    monkeypatch.setattr(db.worklogs, "create", fail)
    with pytest.raises(sqlite3.OperationalError):
        db.add_task("Test", "Low", None, initial_note="Test note")
    assert not db.list_tasks()


@pytest.mark.parametrize("bad", [-1, 2.5, True, "10"])
def test_reject_invalid_minutes(temp_db, bad):
    task = db.add_task("Test", "Low", None)
    db.add_task_note(task, "Original", 6)
    original = db.list_task_notes(task)[0]
    with pytest.raises(ValueError):
        db.add_task_note(task, "Test", bad)
    with pytest.raises(ValueError):
        db.update_task_note(original.id, "Test", bad)
    assert db.list_task_notes(task) == [original]


def test_worklog_lifecycle_and_stale_confirmation(temp_db, monkeypatch):
    task = db.add_task("Test", "Low", None)
    other = db.add_task("Other", "Medium", None)
    db.add_task_note(task, "Keep", 5)
    db.add_task_note(task, "Restore", 6)
    db.add_task_note(other, "Other", 9)
    note = db.list_task_notes(task)[0]
    db.delete_task_note(note.id)
    (item,) = db.list_deleted_items()
    assert item.minutes == 6
    assert db.get_task_time_totals() == {task: 5, other: 9}
    assert all(row.id != note.id for row in db.list_recent_task_activity())
    with pytest.raises(ValueError):
        db.update_task_note(note.id, "Hidden", 90)
    monkeypatch.setattr(db, "utc_now_iso", lambda: "2030-01-01T00:00:00+00:00")
    db.restore_item(item)
    assert db.get_task(task).updated_at == "2030-01-01T00:00:00+00:00"
    assert db.list_task_notes(task)[0] == note
    assert db.get_task_time_total(task) == 11
    assert db.get_task_time_totals()[task] == 11
    assert len(db.list_recent_task_activity()) == 3
    with pytest.raises(ValueError):
        db.purge_item(item)
    db.delete_task_note(note.id)
    with pytest.raises(ValueError):
        db.purge_item(item)
    db.purge_item(db.list_deleted_items()[0])
    assert not db.list_deleted_items()
    assert db.get_task_time_total(task) == 5
    with pytest.raises(ValueError):
        db.restore_item(item)


def test_standalone_notes_excluded_from_search_and_activity(temp_db):
    task = db.add_task("Test", "Low", None)
    db.add_note("secret", "secret", "secret", task)
    (original,) = db.list_notes()
    db.delete_note(original.id)
    (item,) = db.list_deleted_items()
    assert not db.list_recent_notes()
    assert not db.search_notes("secret")
    assert not db.get_note(original.id)
    with pytest.raises(ValueError):
        db.update_note(original.id, "Changed", "body", None)
    db.restore_item(item)
    assert db.get_note(original.id) == original
    db.delete_note(original.id)
    db.purge_item(db.list_deleted_items()[0])
    assert not db.list_deleted_items()


def test_retention_defaults_to_never_and_respects_cutoff(temp_db, monkeypatch):
    monkeypatch.setattr(db, "utc_now_iso", lambda: "2026-02-01T00:00:00+00:00")
    task = db.add_task("Test", "Low", None, initial_note="old")
    db.delete_task_note(db.list_task_notes(task)[0].id)
    monkeypatch.setattr(db, "utc_now_iso", lambda: "2026-02-08T00:00:00+00:00")
    db.add_note("New", "new", None)
    db.delete_note(db.list_notes()[0].id)
    db.add_task_note(task, "Active", 5)
    assert db.purge_expired_items(DEFAULTS["retention_days"]) == 0
    assert db.purge_expired_items(8) == 0
    assert db.purge_expired_items(7) == 1
    assert db.list_deleted_items()[0].kind == "note"
    assert db.get_task_time_total(task) == 5
    with pytest.raises(ValueError):
        db.purge_expired_items(-1)


def test_legacy_failure_preserves_original_schema_and_backup(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO tasks VALUES (42)")
        before = list(conn.iterdump())
    with pytest.raises(db.DatabaseSchemaError):
        db.init_db()
    (backup,) = (tmp_path / "backups").glob("*before-v1*.db")
    for candidate in (path, backup):
        with sqlite3.connect(candidate) as conn:
            assert list(conn.iterdump()) == before
            assert db.get_schema_version(conn) == 0


def test_upgrade_v2_and_preserve_notes(temp_db):
    db.add_note("Existing", "Body", None)
    with db.transaction() as conn:
        conn.execute("ALTER TABLE notes DROP COLUMN deleted_at")
        db.set_schema_version(conn, 2)
    assert db_health.is_healthy(db_health.check_database(temp_db))
    db.init_db()
    db.init_db()
    assert db.list_notes()[0].title == "Existing"
    assert db.list_notes()[0].deleted_at is None
    with db.transaction() as conn:
        assert db.get_schema_version(conn) == 3
    (backup,) = (temp_db.parent / "backups").glob("*before-v3*.db")
    with sqlite3.connect(backup) as conn:
        assert conn.execute("SELECT title FROM notes").fetchone()[0] == "Existing"
        assert db.get_schema_version(conn) == 2


def test_final_schema_validation_precedes_version_commit(temp_db, monkeypatch):
    with db.transaction() as conn:
        conn.execute("ALTER TABLE notes DROP COLUMN deleted_at")
        db.set_schema_version(conn, 2)
    monkeypatch.setattr(db, "MIGRATIONS", {3: lambda c: c.execute("CREATE TABLE wrong (id)")})
    with pytest.raises(MigrationError):
        db.init_db()
    with db.transaction() as conn:
        assert db.get_schema_version(conn) == 2
        assert not conn.execute("SELECT 1 FROM sqlite_schema WHERE name='wrong'").fetchone()


def test_rankings_timezone_staleness_and_context_limit(temp_db):
    fixed = datetime.fromisoformat("2026-12-30T02:00:00+00:00")
    now = fixed.astimezone(ZoneInfo("America/Chicago"))
    intel = TaskIntelligence(now, 5)
    db.add_task("Closed", "High", "2026-12-28", status="Done")
    db.add_task("Due", "Low", "2026-12-29")
    db.add_task("Other", "High", None)
    tasks = db.list_tasks()
    active, due, overdue, waiting = intel.compute_kpis(tasks)
    assert len(active) == 2 and len(due) == 1 and not overdue and not waiting
    due[0].updated_at = "2026-12-26T02:00:00+00:00"
    assert not intel.is_stale(due[0])
    assert TaskIntelligence(now, 4).is_stale(due[0])
    assert TaskIntelligence(fixed, 5).compute_kpis(tasks)[2] == due
    assert intel.ranked(tasks)[0] == due[0]
    context = intel.build_ai_context(tasks, 1)
    assert "2026-12-29" in context and "title=Due" in context
    assert "Closed" not in context and "Other" not in context
    assert "stale=no" in context and "showing 1 of 2" in context


@pytest.fixture
def app(temp_db, monkeypatch):
    monkeypatch.setattr(settings_store, "load_settings", lambda: deepcopy(DEFAULTS))
    return AppTest.from_file(
        str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=10
    )


def test_home_jump_expands_board_filters_and_preserves_selection(app):
    db.add_task("Shown", "Low", None)
    hidden = db.add_task("Hidden", "High", None, queue="Work")
    app.run()
    assert not app.exception
    app.multiselect(key="board_filter_queue").set_value(["Personal"]).run()
    app.button(key=f"focus_open_{hidden}").click().run()
    assert not app.exception
    assert app.selectbox(key="board_selected_task_id").value == hidden
    assert app.multiselect(key="board_filter_queue").value == ["Personal", "Work"]
    app.run()
    assert app.selectbox(key="board_selected_task_id").value == hidden


def test_triage_survives_rerun_without_second_model_call(app, monkeypatch):
    calls = []

    def fake_triage(**kwargs):
        calls.append(kwargs)
        return "Example triage"

    monkeypatch.setattr(board, "daily_triage", fake_triage)
    app.run()
    assert not app.exception
    app.button(key="run_daily_triage").click().run()
    app.run()
    assert not app.exception
    assert len(calls) == 1
    assert any("Example triage" in element.value for element in app.markdown)


def test_recycle_bin_ui_restores_and_requires_purge_confirmation(app):
    task = db.add_task("Test", "High", None)
    db.add_task_note(task, "Test worklog", 6)
    note = db.list_task_notes(task)[0]
    db.delete_task_note(note.id)
    app.run()
    assert not app.exception
    app.button(key="bin_purge").click().run()
    assert db.list_deleted_items()
    app.button(key="bin_cancel").click().run()
    app.button(key="bin_restore").click().run()
    assert not app.exception
    assert db.get_task_time_total(task) == 6
    db.delete_task_note(note.id)
    app.run()
    app.button(key="bin_purge").click().run()
    app.button(key="bin_confirm_purge").click().run()
    assert not app.exception
    assert not db.list_deleted_items()
    assert db.get_task_time_total(task) == 0


def test_standalone_note_restore_via_settings(app):
    task = db.add_task("Linked", "Low", None)
    db.add_note("Read me", "Remember", "test", task)
    (note,) = db.list_notes()
    app.run()
    assert not app.exception
    app.button(key=f"delete_note_btn_{note.id}").click().run()
    app.button(key=f"confirm_delete_note_btn_{note.id}").click().run()
    assert not app.exception and not db.list_notes()
    app.button(key="bin_restore").click().run()
    assert not app.exception and db.get_note(note.id) == note


def test_recycle_bin_selection_cannot_transfer_confirmation(app):
    for title in ("First", "Second"):
        db.add_note(title, "Body", None)
        db.delete_note(db.list_notes()[0].id)
    app.run()
    app.button(key="bin_purge").click().run()
    other = db.list_deleted_items()[1]
    app.selectbox(key="bin_selection").set_value((other.kind, other.id, other.deleted_at)).run()
    assert not app.exception
    assert not any(button.key == "bin_confirm_purge" for button in app.button)
    assert len(db.list_deleted_items()) == 2


def test_configured_retention_only_purges_after_save(app, monkeypatch, tmp_path):
    from ui import settings

    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_store, "load_settings", lambda: load_settings(path))
    original = settings.persist_settings_drafts
    monkeypatch.setattr(
        settings,
        "persist_settings_drafts",
        lambda state: original(
            state, writer=lambda value: settings_store.save_settings(value, path)
        ),
    )
    db.add_note("Old", "Body", None)
    with db.transaction() as conn:
        conn.execute("UPDATE notes SET deleted_at='2000-01-01T00:00:00+00:00'")
    app.run()
    assert not app.exception and len(db.list_deleted_items()) == 1
    app.number_input(key="draft_setting_retention_days").set_value(30)
    assert len(db.list_deleted_items()) == 1
    next(button for button in app.button if button.label == "Save Settings").click().run()
    assert not app.exception
    assert not db.list_deleted_items()


def test_all_filters_off_and_empty_queue_are_safe(app):
    db.add_task("No selection", "Medium", None)
    app.run()
    app.multiselect(key="board_filter_status").set_value([]).run()
    assert not app.exception
    assert any("No tasks match" in message.value for message in app.info)


def test_saved_custom_filters_round_trip(app, monkeypatch):
    custom = dict(DEFAULTS, default_statuses=["New", "Waiting"], default_queues=["Work", "Money"])
    monkeypatch.setattr(settings_store, "load_settings", lambda: deepcopy(custom))
    app.run()
    assert not app.exception
    assert app.multiselect(key="board_filter_status").value == ["New", "Waiting"]
    assert app.multiselect(key="board_filter_queue").value == ["Work", "Money"]
    assert app.selectbox(key="draft_setting_default_queues").value == ["Work", "Money"]


def test_successful_legacy_upgrade_preserves_pre_normalization_backup(tmp_path, monkeypatch):
    path = tmp_path / "v0.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT,
                        priority TEXT, due_date TEXT, status TEXT, created_at TEXT)""")
        conn.execute("""INSERT INTO tasks VALUES (42, 'Legacy', 'Medium', NULL, 'New',
                        '2026-06-30T00:00:00+00:00')""")
    db.init_db()
    assert db.get_task(42).queue == "Personal"
    assert db_health.is_healthy(db_health.check_database(path))
    (backup,) = (tmp_path / "backups").glob("*before-v1*.db")
    with sqlite3.connect(backup) as conn:
        assert db.get_schema_version(conn) == 0
        assert "queue" not in {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
        assert conn.execute("SELECT title FROM tasks").fetchone()[0] == "Legacy"


def test_failing_legacy_backup_blocks_schema_changes(tmp_path, monkeypatch):
    path = tmp_path / "v0.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY)")
    (tmp_path / "backups").write_text("directory unavailable")
    before = path.read_bytes()
    with pytest.raises(MigrationError, match="backup directory"):
        db.init_db()
    assert path.read_bytes() == before


def test_time_decrease_preserves_minute_precision(temp_db):
    task = db.add_task("Test", "Medium", None)
    db.add_task_note(task, "Entry", 25)
    note = db.list_task_notes(task)[0]
    db.update_task_note(note.id, note.body, 6)
    assert db.get_task_time_total(task) == 6
    db.update_task_note(note.id, "Text only")
    assert db.get_task_time_total(task) == 6
