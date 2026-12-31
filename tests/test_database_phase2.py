import sqlite3
from datetime import date, timedelta

import pytest

import database as dbmod


# ---- tasks: validation, description, duplicates, steps -----------------
def test_task_validation(temp_db):
    for bad in [dict(title=" "), dict(title="x" * 201), dict(title="ok", due_time="25:99"),
                dict(title="ok", priority="Urgent"), dict(title="ok", description="d" * 5001)]:
        with pytest.raises(ValueError):
            temp_db.add_task(**bad)
    assert temp_db.get_tasks() == []


def test_description_roundtrip_and_update_keeps_it_when_omitted(temp_db):
    tid = temp_db.add_task("Essay", "10:00", "Important", "Intro + 3 points")
    assert temp_db.get_task(tid)["description"] == "Intro + 3 points"
    temp_db.update_task(tid, "Essay v2", "", "Normal", False)  # description omitted
    t = temp_db.get_task(tid)
    assert t["title"] == "Essay v2" and t["due_time"] == "" and t["description"] == "Intro + 3 points"
    temp_db.update_task(tid, "Essay v2", "", "Normal", False, "")
    assert temp_db.get_task(tid)["description"] == ""


def test_instant_duplicate_rejected_but_different_task_allowed(temp_db):
    temp_db.add_task("Same", "", "Normal")
    with pytest.raises(dbmod.DuplicateError):
        temp_db.add_task("same", "", "Normal")
    temp_db.add_task("Same", "", "Important")  # different priority = different task
    assert len(temp_db.get_tasks()) == 2


def test_steps_add_toggle_count_and_cascade(temp_db):
    tid = temp_db.add_task("Big project")
    assert temp_db.add_steps(tid, ["Plan", " ", "Draft", "Review"]) == 3
    steps = temp_db.get_steps(tid)
    assert [s["title"] for s in steps] == ["Plan", "Draft", "Review"]
    temp_db.set_step_completed(steps[0]["id"], True)
    assert temp_db.get_step_counts()[tid] == (1, 3)
    temp_db.add_steps(tid, ["Submit"])
    assert [s["title"] for s in temp_db.get_steps(tid)][-1] == "Submit"
    temp_db.delete_step(steps[1]["id"])
    assert len(temp_db.get_steps(tid)) == 3
    temp_db.delete_task(tid)
    assert temp_db.get_steps(tid) == [] and temp_db.get_step_counts() == {}
    with pytest.raises(ValueError):
        temp_db.add_steps(tid, ["orphan"])
    with pytest.raises(ValueError):
        temp_db.add_steps(temp_db.add_task("T2"), ["  "])


# ---- routines: templates vs. history --------------------------------
def test_default_templates_seeded_once(temp_db):
    assert [t["title"] for t in temp_db.list_routine_templates()] == temp_db.DEFAULT_ROUTINES
    for t in temp_db.list_routine_templates():
        temp_db.remove_routine_template(t["id"])
    temp_db.init_db()  # restart must not re-add removed defaults
    assert temp_db.list_routine_templates() == []


def test_add_rename_remove_routine(temp_db):
    temp_db.add_routine_template("Stretch")
    with pytest.raises(dbmod.DuplicateError):
        temp_db.add_routine_template("stretch")
    with pytest.raises(ValueError):
        temp_db.add_routine_template("  ")
    titles = [r["title"] for r in temp_db.get_routines()]
    assert "Stretch" in titles and len(titles) == 6
    tid = [t for t in temp_db.list_routine_templates() if t["title"] == "Stretch"][0]["id"]
    temp_db.rename_routine_template(tid, "Walk outside")
    assert "Walk outside" in [r["title"] for r in temp_db.get_routines()]
    with pytest.raises(dbmod.DuplicateError):
        temp_db.rename_routine_template(tid, "Check my timetable")
    temp_db.remove_routine_template(tid)
    assert "Walk outside" not in [r["title"] for r in temp_db.get_routines()]
    temp_db.add_routine_template("walk outside")  # re-adding revives, no duplicate row
    assert len([t for t in temp_db.list_routine_templates(True) if t["title"] == "Walk outside"]) == 1


def test_removing_routine_keeps_history(temp_db):
    first = temp_db.get_routines()[0]
    temp_db.set_routine(first["id"], True)
    tid = temp_db.list_routine_templates()[0]["id"]
    temp_db.remove_routine_template(tid)
    with temp_db.connect() as c:
        row = c.execute("SELECT completed FROM routines WHERE id=?", (first["id"],)).fetchone()
    assert row["completed"] == 1  # completion record still stored
    assert temp_db.get_routine_history(1)[0][1] == 1


def test_reset_only_touches_one_day(temp_db):
    yday = (date.today() - timedelta(days=1)).isoformat()
    for d in (yday, date.today().isoformat()):
        temp_db.set_routine(temp_db.get_routines(d)[0]["id"], True)
    temp_db.reset_routines()
    assert temp_db.get_routines(yday)[0]["completed"] == 1
    assert temp_db.get_routines()[0]["completed"] == 0


def test_existing_routine_history_survives_migration(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE routines (id INTEGER PRIMARY KEY AUTOINCREMENT,
        routine_date TEXT NOT NULL, title TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0,
        UNIQUE(routine_date, title))""")
    con.execute("INSERT INTO routines (routine_date, title, completed) "
                "VALUES ('2026-01-02', 'Get ready for the day', 1)")
    con.commit(); con.close()
    monkeypatch.setattr(dbmod, "DB_PATH", path)
    dbmod.init_db()
    assert [r["completed"] for r in dbmod.get_routines("2026-01-02")][0] == 1
    assert len(dbmod.get_routines("2026-01-02")) == 5  # no duplicate of the old record


# ---- reflections -------------------------------------------------------
def test_reflections_crud_and_delete_all(temp_db):
    a = temp_db.add_reflection("Good day", "What went well today?")
    temp_db.add_reflection("Tired")
    with pytest.raises(ValueError):
        temp_db.add_reflection("  ")
    assert [r["content"] for r in temp_db.get_reflections()] == ["Tired", "Good day"]
    temp_db.delete_reflection(a)
    assert len(temp_db.get_reflections()) == 1
    assert temp_db.delete_all_reflections() == 1 and temp_db.get_reflections() == []


# ---- safety items --------------------------------------------------------
def test_safety_items_customise(temp_db):
    assert len(temp_db.get_safety_items()) == 5
    temp_db.add_safety_item("Charge my phone")
    with pytest.raises(dbmod.DuplicateError):
        temp_db.add_safety_item("charge my phone")
    item = temp_db.get_safety_items()[-1]
    temp_db.rename_safety_item(item["id"], "Charge phone and bring charger")
    assert temp_db.get_safety_items()[-1]["title"] == "Charge phone and bring charger"
    for i in temp_db.get_safety_items():
        temp_db.delete_safety_item(i["id"])
    temp_db.init_db()
    assert temp_db.get_safety_items() == []  # not re-seeded
    assert temp_db.restore_default_safety_items() == 5


# ---- settings --------------------------------------------------------------
def test_settings_defaults_persist_and_validate(temp_db):
    s = temp_db.get_settings()
    assert s["focus_minutes"] == 25 and s["break_minutes"] == 5 and s["reduce_motion"] is False
    temp_db.set_setting("focus_minutes", 40)
    temp_db.set_setting("reduce_motion", True)
    temp_db.set_setting("planning_style", "Structured")
    temp_db.set_setting("emergency_number", " 999 ")
    s = temp_db.get_settings()
    assert (s["focus_minutes"], s["reduce_motion"], s["planning_style"], s["emergency_number"]) == (
        40, True, "Structured", "999")
    for name, bad in [("focus_minutes", 0), ("focus_minutes", 999), ("planning_style", "Chaos"),
                      ("nonsense", 1), ("break_minutes", "abc")]:
        with pytest.raises(ValueError):
            temp_db.set_setting(name, bad)
    assert temp_db.get_settings()["focus_minutes"] == 40
