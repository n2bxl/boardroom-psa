# Boardroom Personal PSA

Boardroom is a personal productivity system inspired by IT ticketing platforms and Professional Services Automation (PSA) tools.

It combines task management, worklogs, notes, and AI-assisted triage into a single lightweight dashboard built with Streamlit and SQLite.

The goal is to bring structured "operations thinking" to personal productivity.

---
## Project Roadmap

See [ROADMAP.md](ROADMAP.md) for current priorities, planned features, and future ideas.

---
## Core Concepts

Boardroom treats personal work the same way a help desk treats tickets.

Tasks move through a lifecycle:
> New → In Progress → Waiting → Done

Each task can include:
- priority
- queue/category
- due date
- waiting reason
- worklog entries
- time tracking

Notes and worklogs create a history of progress and decision-making over time.

---
## Key Features
### Task Board
A dispatcher-style task board with filtering and operational metrics.

Includes:
- task queues (Personal, School, Work, Health, Money)
- priority indicators
- waiting reason tracking
- due-date monitoring
- stale task detection
- time logged per task

---
## Worklogs / Time Tracking
Each task supports worklog entries with optional time tracking.

Worklogs function similarly to ticket notes in PSA systems and allow you to track:
- what was done
- what was learned
- next steps
- time spent

---
## Home Dashboard
The Home tab acts as a personal operations dashboard.

It provides:
- open task metrics
- today's focus list
- recent activity feed
- quick navigation into tasks

---
## AI Daily Triage

Boardroom includes an AI dispatcher that reviews your task board and produces a triage report.

The AI identifies:
- highest priority tasks
- approaching deadlines
- potential blockers
- recommended next actions

AI integration runs locally through Ollama.

---
# Architecture

This application follows a modular architecture:
- app.py
- core/
    - ai.py
    - config.py
    - constants.py
    - date_utils.py
    - db.py (database initialization and public API)
    - db_health.py
    - migrations.py
    - models.py
    - repositories/ (tasks, standalone notes, worklogs and recovery)
    - settings_store.py
    - task_intelligence.py
    - note_service.py
    - time_utils.py
    - version.py
- ui/
    - board.py
    - home.py
    - notes.py
    - recycle_bin.py
    - settings.py
    - sidebar.py
    - text_utils.py
    - worklogs.py

## core/
Contains business logic, database access, configuration, and AI integrations.

## ui/
Contains Streamlit rendering modules.

## app.py
Application entry point and tab routing.

---
## Local-First Design

Boardroom is intentionally simple and local-first.
- SQLite database
- local AI models
- no external services required

This keeps the system fast, private, and easy to maintain.

---
## Database Health and Migrations

Boardroom tracks its SQLite schema using
`PRAGMA user_version`.

Run the read-only database health check with:

```bash
python -m core.db_health
```
---
## Data protection and recovery

Boardroom uses `data/life.db` and `data/settings.json` under the project root, even when
launched from another directory. If you used a different working directory with an older
build, locate and back up that database before upgrading. Keep runtime files out of Git.
Only `data/.gitkeep` belongs in version control. Untracking files leaves older commits intact.

Before upgrading, stop Boardroom and make a separate private copy of the data directory.
The first launch upgrades the database to schema v3. Validated migration snapshots live
in `data/backups/`. A snapshot protects the pre-upgrade state and does not include later edits.
To recover, stop Boardroom, move the current database and any associated SQLite sidecar
files into a separate private folder, then copy the chosen backup into place as `data/life.db`.
Keep the original backup. Relaunch to migrate if needed, run the health check and verify
your tasks and worklog totals. Settings are stored separately.

Delete moves a worklog or standalone note to **Settings → Recycle Bin**. Restore preserves
the original entry and logged minutes. Permanent deletion requires confirmation. The default
retention of **0** keeps items indefinitely. Saving a positive number of days enables
permanent deletion of expired items, including previously deleted entries. Cleanup runs
when that policy changes and on new app sessions. It does not modify existing backups.

Home and Daily Triage rank open tasks using the same urgency rules. Date comparisons
use the selected timezone. The last triage report is a session snapshot. Run it again
to reflect edits. Opening a task from Home expands filters if necessary.

### Developer checks

Use Python 3.14 with SQLite 3.35 or newer. In the project virtual environment, run
`python -m pytest -q` and `python -m pip check`. Install Ruff with
`python -m pip install ruff` and run `python -m ruff check app.py core ui tests`.
The tests use temporary databases and a simulated triage response.

## Running the Application

Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate

python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

python3 -m streamlit run app.py
```

Ollama must be running before using AI Daily Triage. The Ollama
desktop application may already provide the local service. Otherwise,
start it separately with:

```bash
ollama serve
```