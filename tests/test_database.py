import sqlite3

import pytest


def test_add_and_get_task(temp_db):
    temp_db.add_task("  Read chapter  ", "09:00", "Important")
    tasks = temp_db.get_tasks()
    assert len(tasks) == 1 and tasks[0]["title"] == "Read chapter"


def test_blank_task_rejected(temp_db):
    with pytest.raises(ValueError):
        temp_db.add_task("   ")
    assert temp_db.get_tasks() == []


def test_set_task_completed_only_changes_flag(temp_db):
    temp_db.add_task("A", "10:00", "Important")
    task_id = temp_db.get_tasks()[0]["id"]
    temp_db.set_task_completed(task_id, True)
    task = temp_db.get_tasks()[0]
    assert task["completed"] == 1 and task["title"] == "A"
    assert task["due_time"] == "10:00" and task["priority"] == "Important"
    temp_db.set_task_completed(task_id, False)
    assert temp_db.get_tasks()[0]["completed"] == 0


def test_task_ordering(temp_db):
    temp_db.add_task("flex", "08:00", "Flexible")
    temp_db.add_task("important late", "15:00", "Important")
    temp_db.add_task("important early", "09:00", "Important")
    temp_db.add_task("done", "07:00", "Important")
    done_id = [t for t in temp_db.get_tasks() if t["title"] == "done"][0]["id"]
    temp_db.set_task_completed(done_id, True)
    assert [t["title"] for t in temp_db.get_tasks()] == [
        "important early", "important late", "flex", "done"]


def test_routines_persist_and_reset(temp_db):
    routines = temp_db.get_routines("2026-01-01")
    assert len(routines) == len(temp_db.DEFAULT_ROUTINES)
    temp_db.set_routine(routines[0]["id"], True)
    again = temp_db.get_routines("2026-01-01")  # re-fetch must not reset
    assert again[0]["completed"] == 1
    temp_db.reset_routines("2026-01-01")
    assert sum(r["completed"] for r in temp_db.get_routines("2026-01-01")) == 0


def test_thought_to_task_is_atomic(temp_db):
    temp_db.add_thought("Email teacher\nabout the deadline")
    tid = temp_db.get_thoughts()[0]["id"]
    assert temp_db.thought_to_task(tid) is True
    assert temp_db.get_thoughts() == []
    assert [t["title"] for t in temp_db.get_tasks()] == ["Email teacher"]
    assert temp_db.thought_to_task(tid) is False  # no duplicate task
    assert len(temp_db.get_tasks()) == 1


def test_init_db_keeps_existing_records(tmp_path, monkeypatch):
    """Simulate a database created by version 1.1 (no thoughts table)."""
    import database as db
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, due_time TEXT NOT NULL DEFAULT '',
        priority TEXT NOT NULL DEFAULT 'Normal',
        completed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""")
    con.execute("INSERT INTO tasks (title, due_time, priority, completed, created_at)"
                " VALUES ('Old task', '12:30', 'Important', 1, '2026-01-01T09:00:00')")
    con.commit(); con.close()
    monkeypatch.setattr(db, "DB_PATH", path)
    db.init_db(); db.init_db()  # idempotent
    tasks = db.get_tasks()
    assert len(tasks) == 1 and tasks[0]["title"] == "Old task"
    assert tasks[0]["completed"] == 1 and tasks[0]["due_time"] == "12:30"
