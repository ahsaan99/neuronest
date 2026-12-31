"""SQLite persistence for Neuronest AI (1.3).

All schema changes are additive: existing tables and rows are never dropped.
"""
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "data" / "neuronest.db"

PRIORITIES = ["Flexible", "Normal", "Important"]
DEFAULT_ROUTINES = [
    "Get ready for the day",
    "Check my timetable",
    "Pack the things I need",
    "Drink water and take a break",
    "Prepare for tomorrow",
]
DEFAULT_SAFETY_ITEMS = [
    "I know where I am going",
    "I have my phone or another way to contact someone",
    "I know which trusted person to contact",
    "I have my essential belongings",
    "I know where to go if I feel unsafe",
]

MAX_TITLE = 200
MAX_TEXT = 5000
DUPLICATE_WINDOW_SECONDS = 5

SCHEMA_VERSION = 3
CAPTURE_CATEGORIES = ["Task", "Reminder", "Idea", "Question", "Discuss with someone"]
DASHBOARD_CARDS = {  # key -> label (can be hidden by the user)
    "smart_planner": "Smart Daily Planner", "breakdown": "Task Breakdown",
    "reschedule": "Adaptive Rescheduling", "insights": "Weekly Insights",
    "backup": "Backup and Restore", "ai_settings": "AI Settings",
    "focus_card": "Focus status", "checkin": "Energy check-in",
}

# name -> (default, rule). rule: list of options | (min, max) ints | bool |
# "time" | "time_or_empty" | "csv" | None (free text up to 100 chars)
SETTINGS_SCHEMA = {
    "planning_style": ("A mix of both", ["Flexible", "Structured", "A mix of both"]),
    "reminder_style": ("Gentle", ["Off", "Minimal", "Gentle", "Standard"]),
    "text_size": ("Standard", ["Standard", "Large", "Extra large"]),
    "reduce_motion": (False, bool),
    "focus_minutes": (25, (1, 180)),
    "break_minutes": (5, (1, 60)),
    "emergency_number": ("", None),
    "trusted_contact": ("", None),
    # --- added in 1.3
    "ai_enabled": (False, bool),
    "ai_url": ("", "url"),
    "ai_model": ("", None),
    "comm_tone": ("Gentle", ["Gentle", "Direct", "Casual"]),
    "day_start": ("09:00", "time"),
    "day_end": ("18:00", "time"),
    "gap_minutes": (5, (0, 30)),
    "fixed_break_start": ("", "time_or_empty"),
    "fixed_break_minutes": (30, (5, 120)),
    "high_contrast": (False, bool),
    "show_seconds": (True, bool),
    "hidden_cards": ([], "csv"),
}


class DuplicateError(ValueError):
    """Raised when an identical item was just submitted."""


@contextmanager
def connect():
    """Commit on success, roll back on error, always close (Windows-safe)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _clean_text(value, label, max_len, required=True):
    value = (value or "").strip()
    if required and not value:
        raise ValueError(f"{label} cannot be empty.")
    if len(value) > max_len:
        raise ValueError(f"{label} must be {max_len} characters or fewer.")
    return value


def _clean_time(due_time):
    due_time = (due_time or "").strip()
    if due_time and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", due_time):
        raise ValueError("Time must look like HH:MM.")
    return due_time


def _clean_priority(priority):
    if priority not in PRIORITIES:
        raise ValueError(f"Priority must be one of: {', '.join(PRIORITIES)}.")
    return priority


def init_db():
    """Create missing tables/columns and seed defaults once. Never deletes data."""
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due_time TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Normal',
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )""")
        columns = {r["name"] for r in db.execute("PRAGMA table_info(tasks)")}
        if "description" not in columns:  # migration from 1.1 / phase 1
            db.execute("ALTER TABLE tasks ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        # Migration to 1.3: scheduling columns (existing rows get safe defaults).
        for name, ddl in [("scheduled_date", "TEXT NOT NULL DEFAULT ''"),
                          ("duration_minutes", "INTEGER NOT NULL DEFAULT 0"),
                          ("is_flexible", "INTEGER NOT NULL DEFAULT 0"),
                          ("deadline", "TEXT NOT NULL DEFAULT ''"),
                          ("completed_at", "TEXT NOT NULL DEFAULT ''")]:
            if name not in columns:
                db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {ddl}")
        db.execute("""
            CREATE TABLE IF NOT EXISTS task_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                position INTEGER NOT NULL DEFAULT 0
            )""")
        # routines = per-day completion records (history); templates = the list.
        db.execute("""
            CREATE TABLE IF NOT EXISTS routines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                routine_date TEXT NOT NULL,
                title TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                UNIQUE(routine_date, title)
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS routine_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                position INTEGER NOT NULL DEFAULT 0
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS thoughts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS reflections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prompt TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS safety_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS preferences (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS schedule_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_date TEXT NOT NULL,
                task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'task',
                start_minute INTEGER NOT NULL,
                end_minute INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned'
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS captured_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mode TEXT NOT NULL,
                minutes INTEGER NOT NULL,
                start_at REAL NOT NULL,
                end_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'running',
                ended_at TEXT NOT NULL DEFAULT ''
            )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS safety_checks (
                item_id INTEGER NOT NULL REFERENCES safety_items(id) ON DELETE CASCADE,
                check_date TEXT NOT NULL,
                PRIMARY KEY (item_id, check_date)
            )""")
        db.execute("INSERT INTO preferences (key, value) VALUES ('schema_version', ?) "
                   "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                   (str(SCHEMA_VERSION),))
        # Seed defaults exactly once, so deleting everything stays deleted.
        if not db.execute("SELECT 1 FROM preferences WHERE key='seeded_routines'").fetchone():
            db.executemany(
                "INSERT INTO routine_templates (title, position) VALUES (?, ?)",
                [(t, i) for i, t in enumerate(DEFAULT_ROUTINES)])
            db.execute("INSERT INTO preferences VALUES ('seeded_routines', '1')")
        if not db.execute("SELECT 1 FROM preferences WHERE key='seeded_safety'").fetchone():
            db.executemany(
                "INSERT INTO safety_items (title, position) VALUES (?, ?)",
                [(t, i) for i, t in enumerate(DEFAULT_SAFETY_ITEMS)])
            db.execute("INSERT INTO preferences VALUES ('seeded_safety', '1')")


# ------------------------------------------------------------------ tasks
def add_task(title, due_time="", priority="Normal", description=""):
    """Insert a task and return its id. Rejects bad input and instant duplicates."""
    title = _clean_text(title, "Task title", MAX_TITLE)
    due_time = _clean_time(due_time)
    priority = _clean_priority(priority)
    description = _clean_text(description, "Description", MAX_TEXT, required=False)
    with connect() as db:
        cutoff = (datetime.now() - timedelta(seconds=DUPLICATE_WINDOW_SECONDS)
                  ).isoformat(timespec="seconds")
        dup = db.execute(
            "SELECT 1 FROM tasks WHERE lower(title)=lower(?) AND due_time=? "
            "AND priority=? AND created_at >= ?",
            (title, due_time, priority, cutoff)).fetchone()
        if dup:
            raise DuplicateError("That task was just added.")
        cur = db.execute(
            "INSERT INTO tasks (title, due_time, priority, created_at, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (title, due_time, priority, _now(), description))
        return cur.lastrowid


def get_tasks():
    with connect() as db:
        rows = db.execute("""
            SELECT * FROM tasks
            ORDER BY completed ASC,
            CASE priority WHEN 'Important' THEN 0 WHEN 'Normal' THEN 1 ELSE 2 END,
            CASE WHEN due_time = '' THEN 1 ELSE 0 END,
            due_time ASC, id DESC
        """).fetchall()
        return [dict(row) for row in rows]


def get_task(task_id):
    with connect() as db:
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (int(task_id),)).fetchone()
        return dict(row) if row else None


def update_task(task_id, title, due_time, priority, completed, description=None):
    title = _clean_text(title, "Task title", MAX_TITLE)
    due_time = _clean_time(due_time)
    priority = _clean_priority(priority)
    with connect() as db:
        db.execute(
            "UPDATE tasks SET title=?, due_time=?, priority=?, completed=? WHERE id=?",
            (title, due_time, priority, int(bool(completed)), int(task_id)))
        _stamp_completion(db, task_id, completed)
        if description is not None:
            description = _clean_text(description, "Description", MAX_TEXT, required=False)
            db.execute("UPDATE tasks SET description=? WHERE id=?",
                       (description, int(task_id)))


def _stamp_completion(db, task_id, completed):
    """Record when a task was completed (kept if it was already completed)."""
    if completed:
        db.execute("UPDATE tasks SET completed_at = ? WHERE id = ? AND completed_at = ''",
                   (_now(), int(task_id)))
    else:
        db.execute("UPDATE tasks SET completed_at = '' WHERE id = ?", (int(task_id),))


def set_task_completed(task_id, completed):
    with connect() as db:
        db.execute("UPDATE tasks SET completed = ? WHERE id = ?",
                   (int(bool(completed)), int(task_id)))
        _stamp_completion(db, task_id, completed)


def delete_task(task_id):
    with connect() as db:  # steps are removed by ON DELETE CASCADE
        db.execute("DELETE FROM tasks WHERE id = ?", (int(task_id),))


# ------------------------------------------------------------- task steps
def add_steps(task_id, titles):
    """Add several steps at once; blank lines are ignored. Returns count added."""
    cleaned = [_clean_text(t, "Step", MAX_TITLE) for t in titles if t and t.strip()]
    if not cleaned:
        raise ValueError("Enter at least one step.")
    with connect() as db:
        if not db.execute("SELECT 1 FROM tasks WHERE id=?", (int(task_id),)).fetchone():
            raise ValueError("That task no longer exists.")
        start = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM task_steps "
                           "WHERE task_id=?", (int(task_id),)).fetchone()[0]
        db.executemany(
            "INSERT INTO task_steps (task_id, title, position) VALUES (?, ?, ?)",
            [(int(task_id), t, start + i) for i, t in enumerate(cleaned)])
    return len(cleaned)


def get_steps(task_id):
    with connect() as db:
        rows = db.execute("SELECT * FROM task_steps WHERE task_id=? ORDER BY position, id",
                          (int(task_id),)).fetchall()
        return [dict(r) for r in rows]


def get_step_counts():
    """{task_id: (done, total)} for every task that has steps."""
    with connect() as db:
        rows = db.execute("SELECT task_id, SUM(completed) AS done, COUNT(*) AS total "
                          "FROM task_steps GROUP BY task_id").fetchall()
        return {r["task_id"]: (r["done"], r["total"]) for r in rows}


def set_step_completed(step_id, completed):
    with connect() as db:
        db.execute("UPDATE task_steps SET completed=? WHERE id=?",
                   (int(bool(completed)), int(step_id)))


def delete_step(step_id):
    with connect() as db:
        db.execute("DELETE FROM task_steps WHERE id=?", (int(step_id),))


# --------------------------------------------------------------- routines
def list_routine_templates(include_inactive=False):
    with connect() as db:
        sql = "SELECT * FROM routine_templates"
        if not include_inactive:
            sql += " WHERE active = 1"
        return [dict(r) for r in db.execute(sql + " ORDER BY position, id")]


def add_routine_template(title):
    title = _clean_text(title, "Routine name", 100)
    with connect() as db:
        row = db.execute("SELECT id, active FROM routine_templates "
                         "WHERE lower(title)=lower(?)", (title,)).fetchone()
        if row and row["active"]:
            raise DuplicateError("You already have a routine with that name.")
        if row:  # bring a removed routine back instead of duplicating it
            db.execute("UPDATE routine_templates SET active=1 WHERE id=?", (row["id"],))
            return row["id"]
        pos = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM routine_templates"
                         ).fetchone()[0]
        return db.execute("INSERT INTO routine_templates (title, position) VALUES (?, ?)",
                          (title, pos)).lastrowid


def rename_routine_template(template_id, title):
    """Rename the template and today's record only; past days keep their old name."""
    title = _clean_text(title, "Routine name", 100)
    today = date.today().isoformat()
    with connect() as db:
        old = db.execute("SELECT title FROM routine_templates WHERE id=?",
                         (int(template_id),)).fetchone()
        if not old:
            raise ValueError("That routine no longer exists.")
        clash = db.execute("SELECT 1 FROM routine_templates WHERE lower(title)=lower(?) "
                           "AND id != ? AND active = 1", (title, int(template_id))).fetchone()
        if clash:
            raise DuplicateError("You already have a routine with that name.")
        db.execute("UPDATE routine_templates SET title=? WHERE id=?", (title, int(template_id)))
        taken = db.execute("SELECT 1 FROM routines WHERE routine_date=? AND title=?",
                           (today, title)).fetchone()
        if not taken:
            db.execute("UPDATE routines SET title=? WHERE routine_date=? AND title=?",
                       (title, today, old["title"]))


def remove_routine_template(template_id):
    """Archive (not delete) so saved completion history is kept."""
    with connect() as db:
        db.execute("UPDATE routine_templates SET active=0 WHERE id=?", (int(template_id),))


def restore_default_routines():
    restored = 0
    for title in DEFAULT_ROUTINES:
        try:
            add_routine_template(title)
            restored += 1
        except DuplicateError:
            pass
    return restored


def ensure_routines(day=None):
    day = day or date.today().isoformat()
    templates = list_routine_templates()
    with connect() as db:
        db.executemany(
            "INSERT OR IGNORE INTO routines (routine_date, title, completed) VALUES (?, ?, 0)",
            [(day, t["title"]) for t in templates])


def get_routines(day=None):
    """Records for one day, limited to routines the user currently keeps."""
    day = day or date.today().isoformat()
    ensure_routines(day)
    with connect() as db:
        rows = db.execute("""
            SELECT r.* FROM routines r
            JOIN routine_templates t ON t.title = r.title AND t.active = 1
            WHERE r.routine_date = ?
            ORDER BY t.position, r.id
        """, (day,)).fetchall()
        return [dict(row) for row in rows]


def set_routine(routine_id, completed):
    with connect() as db:
        db.execute("UPDATE routines SET completed = ? WHERE id = ?",
                   (int(bool(completed)), int(routine_id)))


def reset_routines(day=None):
    """Untick one day's checklist. Other days are never touched."""
    day = day or date.today().isoformat()
    with connect() as db:
        db.execute("UPDATE routines SET completed = 0 WHERE routine_date = ?", (day,))


def get_routine_history(days=7):
    """[(date, done, total)] for recent days that have saved records, newest first."""
    since = (date.today() - timedelta(days=days - 1)).isoformat()
    with connect() as db:
        rows = db.execute(
            "SELECT routine_date, SUM(completed) AS done, COUNT(*) AS total FROM routines "
            "WHERE routine_date >= ? GROUP BY routine_date ORDER BY routine_date DESC",
            (since,)).fetchall()
        return [(r["routine_date"], r["done"], r["total"]) for r in rows]


# ------------------------------------------------------------ brain dump
def add_thought(content):
    content = _clean_text(content, "A thought", MAX_TEXT)
    with connect() as db:
        db.execute("INSERT INTO thoughts (content, created_at) VALUES (?, ?)",
                   (content, _now()))


def get_thoughts():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM thoughts ORDER BY id DESC")]


def delete_thought(thought_id):
    with connect() as db:
        db.execute("DELETE FROM thoughts WHERE id = ?", (int(thought_id),))


def thought_to_task(thought_id, priority="Normal"):
    """Turn a thought into a task in one transaction (no duplicates, no loss)."""
    with connect() as db:
        row = db.execute("SELECT content FROM thoughts WHERE id = ?",
                         (int(thought_id),)).fetchone()
        if row is None:
            return False
        title = row["content"].strip().splitlines()[0][:120]
        db.execute("INSERT INTO tasks (title, due_time, priority, created_at) "
                   "VALUES (?, '', ?, ?)", (title, priority, _now()))
        db.execute("DELETE FROM thoughts WHERE id = ?", (int(thought_id),))
        return True


# ------------------------------------------------------------ reflections
def add_reflection(content, prompt=""):
    content = _clean_text(content, "Reflection", MAX_TEXT)
    prompt = _clean_text(prompt, "Prompt", 200, required=False)
    with connect() as db:
        return db.execute("INSERT INTO reflections (prompt, content, created_at) "
                          "VALUES (?, ?, ?)", (prompt, content, _now())).lastrowid


def get_reflections():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM reflections ORDER BY id DESC")]


def delete_reflection(reflection_id):
    with connect() as db:
        db.execute("DELETE FROM reflections WHERE id = ?", (int(reflection_id),))


def delete_all_reflections():
    with connect() as db:
        return db.execute("DELETE FROM reflections").rowcount


# ----------------------------------------------------------- safety items
def get_safety_items():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM safety_items ORDER BY position, id")]


def add_safety_item(title):
    title = _clean_text(title, "Checklist item", 200)
    with connect() as db:
        if db.execute("SELECT 1 FROM safety_items WHERE lower(title)=lower(?)",
                      (title,)).fetchone():
            raise DuplicateError("That item is already on your checklist.")
        pos = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM safety_items"
                         ).fetchone()[0]
        return db.execute("INSERT INTO safety_items (title, position) VALUES (?, ?)",
                          (title, pos)).lastrowid


def rename_safety_item(item_id, title):
    title = _clean_text(title, "Checklist item", 200)
    with connect() as db:
        if db.execute("SELECT 1 FROM safety_items WHERE lower(title)=lower(?) AND id != ?",
                      (title, int(item_id))).fetchone():
            raise DuplicateError("That item is already on your checklist.")
        db.execute("UPDATE safety_items SET title=? WHERE id=?", (title, int(item_id)))


def delete_safety_item(item_id):
    with connect() as db:
        db.execute("DELETE FROM safety_items WHERE id=?", (int(item_id),))


def restore_default_safety_items():
    added = 0
    for title in DEFAULT_SAFETY_ITEMS:
        try:
            add_safety_item(title)
            added += 1
        except DuplicateError:
            pass
    return added


# ------------------------------------------------------------ preferences
def _validate_setting(name, value):
    if name not in SETTINGS_SCHEMA:
        raise ValueError(f"Unknown setting: {name}")
    default, rule = SETTINGS_SCHEMA[name]
    if rule is bool:
        return bool(value)
    if isinstance(rule, list):
        if value not in rule:
            raise ValueError(f"{name} must be one of: {', '.join(rule)}")
        return value
    if isinstance(rule, tuple):
        value = int(value)
        if not rule[0] <= value <= rule[1]:
            raise ValueError(f"{name} must be between {rule[0]} and {rule[1]}.")
        return value
    if rule in ("time", "time_or_empty"):
        value = _clean_time(str(value))
        if not value and rule == "time":
            raise ValueError(f"{name} must be a time like 09:00.")
        return value
    if rule == "csv":
        items = [v.strip() for v in (value if isinstance(value, (list, tuple)) else str(value).split(",")) if str(v).strip()]
        for item in items:
            if not re.fullmatch(r"[a-z_]{1,40}", item):
                raise ValueError("Invalid list value.")
        return sorted(set(items))
    if rule == "url":
        return _clean_text(str(value), name, 200, required=False)
    return _clean_text(str(value), name, 100, required=False)


def get_settings():
    """All settings with defaults filled in and values converted to proper types."""
    with connect() as db:
        stored = {r["key"]: r["value"] for r in db.execute("SELECT * FROM preferences")}
    result = {}
    for name, (default, rule) in SETTINGS_SCHEMA.items():
        raw = stored.get(name)
        if raw is None:
            result[name] = default
        elif rule is bool:
            result[name] = raw == "1"
        elif rule == "csv":
            result[name] = [v for v in raw.split(",") if v]
        elif isinstance(rule, tuple):
            try:
                result[name] = int(raw)
            except ValueError:
                result[name] = default
        else:
            result[name] = raw
    return result


def set_setting(name, value):
    value = _validate_setting(name, value)
    if isinstance(value, bool):
        stored = "1" if value else "0"
    elif isinstance(value, list):
        stored = ",".join(value)
    else:
        stored = str(value)
    with connect() as db:
        db.execute("INSERT INTO preferences (key, value) VALUES (?, ?) "
                   "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (name, stored))


# ======================================================================
# Version 1.3 additions
# ======================================================================
def _clean_date(value, allow_empty=True):
    value = (value or "").strip()
    if not value and allow_empty:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Date must look like YYYY-MM-DD.")


# ------------------------------------------------- task scheduling fields
def update_task_schedule(task_id, duration_minutes=None, is_flexible=None, due_time=None,
                         priority=None, scheduled_date=None, deadline=None):
    """Change only the scheduling fields that are provided (None = leave as is)."""
    fields, values = [], []
    if duration_minutes is not None:
        duration_minutes = int(duration_minutes)
        if not 0 <= duration_minutes <= 480:
            raise ValueError("Duration must be between 0 and 480 minutes.")
        fields.append("duration_minutes=?"); values.append(duration_minutes)
    if is_flexible is not None:
        fields.append("is_flexible=?"); values.append(int(bool(is_flexible)))
    if due_time is not None:
        fields.append("due_time=?"); values.append(_clean_time(due_time))
    if priority is not None:
        fields.append("priority=?"); values.append(_clean_priority(priority))
    if scheduled_date is not None:
        fields.append("scheduled_date=?"); values.append(_clean_date(scheduled_date))
    if deadline is not None:
        fields.append("deadline=?"); values.append(_clean_date(deadline))
    if not fields:
        return
    with connect() as db:
        db.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id=?", (*values, int(task_id)))


def get_planning_candidates(day):
    """Pending tasks for one date, grouped by where they come from."""
    day = _clean_date(day, allow_empty=False)
    pending = [t for t in get_tasks() if not t["completed"]]
    return {
        "scheduled": [t for t in pending if t["scheduled_date"] == day],
        "carried": [t for t in pending if t["scheduled_date"] and t["scheduled_date"] < day],
        "unassigned": [t for t in pending if not t["scheduled_date"]],
    }


# ----------------------------------------------------------- saved plans
def save_plan(plan_date, items):
    """Replace the saved timetable for a date with a user-approved one.

    items: dicts with title, kind, start, end, status, task_id (optional).
    Tasks in the plan are assigned to that date; the tasks themselves are not rewritten.
    """
    plan_date = _clean_date(plan_date, allow_empty=False)
    rows = []
    for it in items:
        title = _clean_text(it.get("title"), "Title", MAX_TITLE)
        start, end = int(it["start"]), int(it["end"])
        if not (0 <= start < end <= 24 * 60):
            raise ValueError("Each item needs a start before its end, within one day.")
        kind = it.get("kind", "task")
        status = it.get("status", "planned")
        if kind not in ("task", "break") or status not in ("planned", "done", "skipped", "moved"):
            raise ValueError("Invalid timetable item.")
        rows.append((plan_date, it.get("task_id"), title, kind, start, end, status))
    with connect() as db:
        db.execute("DELETE FROM schedule_items WHERE plan_date=?", (plan_date,))
        db.executemany("INSERT INTO schedule_items (plan_date, task_id, title, kind, "
                       "start_minute, end_minute, status) VALUES (?,?,?,?,?,?,?)", rows)
        for row in rows:
            if row[1] is not None and row[6] in ("planned", "done"):
                db.execute("UPDATE tasks SET scheduled_date=? WHERE id=?", (plan_date, row[1]))


def get_plan(plan_date):
    with connect() as db:
        rows = db.execute("SELECT * FROM schedule_items WHERE plan_date=? "
                          "ORDER BY start_minute, id", (plan_date,)).fetchall()
    return [{"id": r["id"], "plan_date": r["plan_date"], "task_id": r["task_id"],
             "title": r["title"], "kind": r["kind"], "start": r["start_minute"],
             "end": r["end_minute"], "status": r["status"]} for r in rows]


def set_plan_item_status(item_id, status, move_to_date=None):
    """done -> also completes the task. skipped -> task stays pending and is carried
    forward (unassigned). moved -> task is assigned to another date."""
    if status not in ("planned", "done", "skipped", "moved"):
        raise ValueError("Invalid status.")
    with connect() as db:
        row = db.execute("SELECT task_id FROM schedule_items WHERE id=?",
                         (int(item_id),)).fetchone()
        if row is None:
            raise ValueError("That timetable item no longer exists.")
        db.execute("UPDATE schedule_items SET status=? WHERE id=?", (status, int(item_id)))
        tid = row["task_id"]
        if tid is None:
            return
        if status == "done":
            db.execute("UPDATE tasks SET completed=1 WHERE id=?", (tid,))
            _stamp_completion(db, tid, True)
        elif status == "skipped":
            db.execute("UPDATE tasks SET scheduled_date='' WHERE id=?", (tid,))
        elif status == "moved":
            db.execute("UPDATE tasks SET scheduled_date=? WHERE id=?",
                       (_clean_date(move_to_date or "", allow_empty=False), tid))


# ---------------------------------------------------------- captured items
def add_captured_items(entries):
    """entries: [(category, content)]. Tasks go to the planner, the rest are saved
    as categorised notes. Everything happens in one transaction."""
    cleaned = []
    for category, content in entries:
        if category not in CAPTURE_CATEGORIES:
            raise ValueError(f"Unknown category: {category}")
        cleaned.append((category, _clean_text(content, "Item", MAX_TITLE)))
    if not cleaned:
        raise ValueError("Nothing to save.")
    with connect() as db:
        for category, content in cleaned:
            if category == "Task":
                db.execute("INSERT INTO tasks (title, due_time, priority, created_at) "
                           "VALUES (?, '', 'Normal', ?)", (content, _now()))
            else:
                db.execute("INSERT INTO captured_items (category, content, created_at) "
                           "VALUES (?, ?, ?)", (category, content, _now()))
    return len(cleaned)


def get_captured_items():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM captured_items ORDER BY id DESC")]


def delete_captured_item(item_id):
    with connect() as db:
        db.execute("DELETE FROM captured_items WHERE id=?", (int(item_id),))


# ------------------------------------------------------------- reordering
def _reorder(table, item_id, direction, scope_sql="", scope_args=()):
    """Move one row up (-1) or down (+1) inside its scope by rewriting positions."""
    with connect() as db:
        ids = [r["id"] for r in db.execute(
            f"SELECT id FROM {table} WHERE 1=1 {scope_sql} ORDER BY position, id", scope_args)]
        if int(item_id) not in ids:
            return False
        i = ids.index(int(item_id))
        j = i + (1 if direction > 0 else -1)
        if not 0 <= j < len(ids):
            return False
        ids[i], ids[j] = ids[j], ids[i]
        db.executemany(f"UPDATE {table} SET position=? WHERE id=?",
                       [(pos, rid) for pos, rid in enumerate(ids)])
        return True


def move_step(step_id, direction):
    with connect() as db:
        row = db.execute("SELECT task_id FROM task_steps WHERE id=?", (int(step_id),)).fetchone()
    return bool(row) and _reorder("task_steps", step_id, direction,
                                  "AND task_id=?", (row["task_id"],))


def move_routine_template(template_id, direction):
    return _reorder("routine_templates", template_id, direction, "AND active=1")


def move_safety_item(item_id, direction):
    return _reorder("safety_items", item_id, direction)


def update_step_title(step_id, title):
    title = _clean_text(title, "Step", MAX_TITLE)
    with connect() as db:
        db.execute("UPDATE task_steps SET title=? WHERE id=?", (title, int(step_id)))


# ---------------------------------------------------- safety checklist ticks
def get_safety_checks(day=None):
    day = day or date.today().isoformat()
    with connect() as db:
        return {r["item_id"] for r in db.execute(
            "SELECT item_id FROM safety_checks WHERE check_date=?", (day,))}


def set_safety_check(item_id, checked, day=None):
    day = day or date.today().isoformat()
    with connect() as db:
        if checked:
            db.execute("INSERT OR IGNORE INTO safety_checks (item_id, check_date) VALUES (?, ?)",
                       (int(item_id), day))
        else:
            db.execute("DELETE FROM safety_checks WHERE item_id=? AND check_date=?",
                       (int(item_id), day))


# ------------------------------------------------------- focus sessions
def start_focus_session(mode, minutes, now=None):
    """Record a running session (ending any other running one as stopped)."""
    import time as _time
    now = _time.time() if now is None else now
    if mode not in ("Focus", "Break"):
        raise ValueError("Mode must be Focus or Break.")
    minutes = int(minutes)
    if not 1 <= minutes <= 180:
        raise ValueError("Minutes must be between 1 and 180.")
    with connect() as db:
        db.execute("UPDATE focus_sessions SET status='stopped', ended_at=? WHERE status='running'",
                   (_now(),))
        return db.execute("INSERT INTO focus_sessions (mode, minutes, start_at, end_at) "
                          "VALUES (?,?,?,?)", (mode, minutes, now, now + minutes * 60)).lastrowid


def get_active_focus_session():
    with connect() as db:
        row = db.execute("SELECT * FROM focus_sessions WHERE status='running' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None


def end_focus_session(now=None):
    """Finish the running session: 'completed' if its time elapsed, else 'stopped'."""
    import time as _time
    now = _time.time() if now is None else now
    with connect() as db:
        db.execute("UPDATE focus_sessions SET status = CASE WHEN end_at <= ? "
                   "THEN 'completed' ELSE 'stopped' END, ended_at=? WHERE status='running'",
                   (now, _now()))


# -------------------------------------------------------- insights queries
def get_completed_task_dates(since_date):
    """Dates (YYYY-MM-DD) on which tasks were completed since a date."""
    with connect() as db:
        return [r["completed_at"][:10] for r in db.execute(
            "SELECT completed_at FROM tasks WHERE completed=1 AND completed_at >= ?",
            (since_date,))]


def get_completed_without_date():
    with connect() as db:
        return db.execute("SELECT COUNT(*) FROM tasks WHERE completed=1 AND completed_at=''"
                          ).fetchone()[0]


def get_focus_completions(since_date, now=None):
    """[(date, minutes)] for finished focus sessions (not breaks) since a date."""
    import time as _time
    now = _time.time() if now is None else now
    with connect() as db:
        rows = db.execute(
            "SELECT start_at, minutes FROM focus_sessions WHERE mode='Focus' AND "
            "(status='completed' OR (status='running' AND end_at <= ?))", (now,)).fetchall()
    out = []
    for r in rows:
        d = datetime.fromtimestamp(r["start_at"]).date().isoformat()
        if d >= since_date:
            out.append((d, r["minutes"]))
    return out


def get_routine_title_stats(since_date):
    """[(title, days_done, days_recorded)] over recent days."""
    with connect() as db:
        rows = db.execute(
            "SELECT r.title, SUM(r.completed) AS done, COUNT(*) AS total FROM routines r "
            "JOIN routine_templates t ON t.title=r.title AND t.active=1 "
            "WHERE r.routine_date >= ? GROUP BY r.title ORDER BY t.position", (since_date,)).fetchall()
        return [(r["title"], r["done"], r["total"]) for r in rows]


def get_carried_forward(today):
    """Pending tasks that were assigned to an earlier date, plus recently skipped items."""
    with connect() as db:
        stale = [dict(r) for r in db.execute(
            "SELECT * FROM tasks WHERE completed=0 AND scheduled_date != '' AND scheduled_date < ?",
            (today,))]
        skipped = db.execute(
            "SELECT COUNT(*) FROM schedule_items WHERE status IN ('skipped','moved') "
            "AND plan_date >= ?", ((date.fromisoformat(today) - timedelta(days=6)).isoformat(),)
        ).fetchone()[0]
    return stale, skipped


def captured_to_task(item_id):
    """Turn a saved note (idea, question, ...) into a task, in one transaction."""
    with connect() as db:
        row = db.execute("SELECT content FROM captured_items WHERE id=?", (int(item_id),)).fetchone()
        if row is None:
            return False
        db.execute("INSERT INTO tasks (title, due_time, priority, created_at) VALUES (?, '', 'Normal', ?)",
                   (row["content"][:MAX_TITLE], _now()))
        db.execute("DELETE FROM captured_items WHERE id=?", (int(item_id),))
        return True
