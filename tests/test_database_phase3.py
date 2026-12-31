import sqlite3
from datetime import date, datetime, timedelta

import pytest

import database as dbmod

TODAY = date.today().isoformat()


# ------------------------------------------------------------- migrations
def make_v12_database(path):
    """A database exactly as version 1.2 created it (no 1.3 columns or tables)."""
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            due_time TEXT NOT NULL DEFAULT '', priority TEXT NOT NULL DEFAULT 'Normal',
            completed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '');
        CREATE TABLE task_steps (id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            title TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE routines (id INTEGER PRIMARY KEY AUTOINCREMENT, routine_date TEXT NOT NULL,
            title TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0, UNIQUE(routine_date, title));
        CREATE TABLE routine_templates (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1, position INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE thoughts (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE reflections (id INTEGER PRIMARY KEY AUTOINCREMENT, prompt TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE safety_items (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO tasks (title,due_time,priority,completed,created_at,description)
            VALUES ('Old done','09:00','Important',1,'2026-10-01T08:00:00','notes'),
                   ('Old open','','Normal',0,'2026-10-02T08:00:00','');
        INSERT INTO task_steps (task_id,title,completed,position) VALUES (2,'step',1,0);
        INSERT INTO routine_templates (title,position) VALUES ('My routine',0);
        INSERT INTO routines (routine_date,title,completed) VALUES ('2026-10-01','My routine',1);
        INSERT INTO thoughts (content,created_at) VALUES ('old thought','2026-10-01T08:00:00');
        INSERT INTO reflections (content,created_at) VALUES ('private','2026-10-01T08:00:00');
        INSERT INTO safety_items (title) VALUES ('Custom safety');
        INSERT INTO preferences VALUES ('planning_style','Structured'), ('seeded_routines','1'),
            ('seeded_safety','1'), ('focus_minutes','40');
    """)
    con.commit(); con.close()


def test_migration_from_v12_keeps_all_data_and_adds_columns(tmp_path, monkeypatch):
    path = tmp_path / "v12.db"
    make_v12_database(path)
    monkeypatch.setattr(dbmod, "DB_PATH", path)
    dbmod.init_db(); dbmod.init_db()  # idempotent
    tasks = {t["title"]: t for t in dbmod.get_tasks()}
    assert tasks["Old done"]["description"] == "notes" and tasks["Old done"]["completed"] == 1
    assert tasks["Old open"]["scheduled_date"] == "" and tasks["Old open"]["duration_minutes"] == 0
    assert tasks["Old open"]["is_flexible"] == 0 and tasks["Old open"]["completed_at"] == ""
    assert dbmod.get_steps(tasks["Old open"]["id"])[0]["completed"] == 1
    assert [t["title"] for t in dbmod.list_routine_templates()] == ["My routine"]  # no reseed
    assert dbmod.get_routines("2026-10-01")[0]["completed"] == 1
    assert dbmod.get_thoughts()[0]["content"] == "old thought"
    assert dbmod.get_reflections()[0]["content"] == "private"
    assert [i["title"] for i in dbmod.get_safety_items()] == ["Custom safety"]
    s = dbmod.get_settings()
    assert s["planning_style"] == "Structured" and s["focus_minutes"] == 40
    assert s["ai_enabled"] is False and s["day_start"] == "09:00"      # new defaults
    con = sqlite3.connect(path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"schedule_items", "captured_items", "focus_sessions", "safety_checks"} <= tables
    assert con.execute("SELECT value FROM preferences WHERE key='schema_version'").fetchone()[0] == "3"


def test_fresh_database_has_schema_version(temp_db):
    with temp_db.connect() as c:
        assert c.execute("SELECT value FROM preferences WHERE key='schema_version'").fetchone()[0] == "3"


# ---------------------------------------------------- scheduling columns
def test_update_task_schedule_partial_and_validated(temp_db):
    tid = temp_db.add_task("T", "10:00", "Normal")
    temp_db.update_task_schedule(tid, duration_minutes=45, is_flexible=True)
    t = temp_db.get_task(tid)
    assert (t["duration_minutes"], t["is_flexible"], t["due_time"]) == (45, 1, "10:00")
    temp_db.update_task_schedule(tid, due_time="", scheduled_date=TODAY, deadline=TODAY)
    t = temp_db.get_task(tid)
    assert (t["due_time"], t["scheduled_date"], t["deadline"]) == ("", TODAY, TODAY)
    for bad in [dict(duration_minutes=999), dict(duration_minutes=-1), dict(due_time="9am"),
                dict(priority="x"), dict(scheduled_date="tomorrow"), dict(deadline="2026-13-45")]:
        with pytest.raises(ValueError):
            temp_db.update_task_schedule(tid, **bad)
    assert temp_db.get_task(tid)["duration_minutes"] == 45


def test_planning_candidates_groups(temp_db):
    a = temp_db.add_task("today"); b = temp_db.add_task("earlier"); c = temp_db.add_task("none")
    d = temp_db.add_task("done"); temp_db.set_task_completed(d, True)
    temp_db.update_task_schedule(a, scheduled_date=TODAY)
    temp_db.update_task_schedule(b, scheduled_date="2020-01-01")
    g = temp_db.get_planning_candidates(TODAY)
    assert [t["title"] for t in g["scheduled"]] == ["today"]
    assert [t["title"] for t in g["carried"]] == ["earlier"]
    assert [t["title"] for t in g["unassigned"]] == ["none"]


def test_completed_at_is_recorded_kept_and_cleared(temp_db):
    tid = temp_db.add_task("x")
    assert temp_db.get_task(tid)["completed_at"] == ""
    temp_db.set_task_completed(tid, True)
    first = temp_db.get_task(tid)["completed_at"]
    assert first.startswith(TODAY)
    temp_db.update_task(tid, "x", "", "Normal", True)       # still completed: keep timestamp
    assert temp_db.get_task(tid)["completed_at"] == first
    temp_db.set_task_completed(tid, False)
    assert temp_db.get_task(tid)["completed_at"] == ""


# ----------------------------------------------------------- saved plans
def plan_items(tid):
    return [dict(task_id=tid, title="Work", kind="task", start=540, end=600),
            dict(task_id=None, title="Break", kind="break", start=600, end=630)]


def test_save_plan_roundtrip_replaces_and_assigns_date(temp_db):
    tid = temp_db.add_task("Work")
    temp_db.save_plan(TODAY, plan_items(tid))
    plan = temp_db.get_plan(TODAY)
    assert [(p["title"], p["start"], p["end"], p["status"]) for p in plan] == [
        ("Work", 540, 600, "planned"), ("Break", 600, 630, "planned")]
    assert temp_db.get_task(tid)["scheduled_date"] == TODAY
    temp_db.save_plan(TODAY, plan_items(tid)[:1])     # user-approved replacement
    assert len(temp_db.get_plan(TODAY)) == 1
    assert temp_db.get_task(tid)["title"] == "Work"   # the task itself is never rewritten


@pytest.mark.parametrize("bad", [dict(start=600, end=600), dict(start=-5, end=10),
                                 dict(start=10, end=2000), dict(kind="meeting"),
                                 dict(status="lost"), dict(title=" ")])
def test_save_plan_rejects_bad_items(temp_db, bad):
    item = dict(task_id=None, title="x", kind="task", start=540, end=600)
    item.update(bad)
    with pytest.raises(ValueError):
        temp_db.save_plan(TODAY, [item])
    assert temp_db.get_plan(TODAY) == []


def test_plan_item_statuses_skip_is_not_failure(temp_db):
    a = temp_db.add_task("A"); b = temp_db.add_task("B"); c = temp_db.add_task("C")
    temp_db.save_plan(TODAY, [dict(task_id=t, title=n, kind="task", start=540 + i * 60,
                                   end=600 + i * 60) for i, (t, n) in enumerate([(a, "A"), (b, "B"), (c, "C")])])
    ids = {p["title"]: p["id"] for p in temp_db.get_plan(TODAY)}
    temp_db.set_plan_item_status(ids["A"], "done")
    assert temp_db.get_task(a)["completed"] == 1 and temp_db.get_task(a)["completed_at"]
    temp_db.set_plan_item_status(ids["B"], "skipped")
    assert temp_db.get_task(b)["completed"] == 0 and temp_db.get_task(b)["scheduled_date"] == ""
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    temp_db.set_plan_item_status(ids["C"], "moved", tomorrow)
    assert temp_db.get_task(c)["scheduled_date"] == tomorrow
    with pytest.raises(ValueError):
        temp_db.set_plan_item_status(ids["C"], "nonsense")
    with pytest.raises(ValueError):
        temp_db.set_plan_item_status(99999, "done")


def test_deleting_a_task_keeps_its_plan_row_without_crashing(temp_db):
    tid = temp_db.add_task("Work")
    temp_db.save_plan(TODAY, plan_items(tid))
    temp_db.delete_task(tid)
    assert temp_db.get_plan(TODAY)[0]["task_id"] is None


# ------------------------------------------------- brain dump organisation
def test_captured_items_tasks_go_to_planner_others_to_notes(temp_db):
    n = temp_db.add_captured_items([("Task", "Buy glue"), ("Idea", "Volcano"), ("Question", "Why?"),
                                    ("Reminder", "Form"), ("Discuss with someone", "Extension")])
    assert n == 5
    assert [t["title"] for t in temp_db.get_tasks()] == ["Buy glue"]
    assert sorted(c["category"] for c in temp_db.get_captured_items()) == [
        "Discuss with someone", "Idea", "Question", "Reminder"]
    with pytest.raises(ValueError):
        temp_db.add_captured_items([("Task", "ok"), ("Nonsense", "bad")])
    assert len(temp_db.get_tasks()) == 1              # all-or-nothing
    with pytest.raises(ValueError):
        temp_db.add_captured_items([])


def test_captured_to_task_is_atomic(temp_db):
    temp_db.add_captured_items([("Idea", "Build model")])
    cid = temp_db.get_captured_items()[0]["id"]
    assert temp_db.captured_to_task(cid) is True
    assert temp_db.get_captured_items() == [] and temp_db.get_tasks()[0]["title"] == "Build model"
    assert temp_db.captured_to_task(cid) is False


# ----------------------------------------------------------- reordering
def test_steps_reorder_stays_inside_their_task(temp_db):
    a = temp_db.add_task("A"); b = temp_db.add_task("B")
    temp_db.add_steps(a, ["a1", "a2", "a3"]); temp_db.add_steps(b, ["b1", "b2"])
    ids = [s["id"] for s in temp_db.get_steps(a)]
    assert temp_db.move_step(ids[2], -1) is True
    assert [s["title"] for s in temp_db.get_steps(a)] == ["a1", "a3", "a2"]
    assert temp_db.move_step(ids[0], -1) is False      # already first
    assert temp_db.move_step(ids[1], 1) is False        # a2 is now last
    assert [s["title"] for s in temp_db.get_steps(b)] == ["b1", "b2"]
    temp_db.move_step(ids[0], 1)
    assert [s["title"] for s in temp_db.get_steps(a)] == ["a3", "a1", "a2"]


def test_step_completion_and_rename_survive_reordering(temp_db):
    t = temp_db.add_task("T"); temp_db.add_steps(t, ["one", "two"])
    s = temp_db.get_steps(t)
    temp_db.set_step_completed(s[0]["id"], True)
    temp_db.update_step_title(s[0]["id"], "uno")
    temp_db.move_step(s[0]["id"], 1)
    now = temp_db.get_steps(t)
    assert [(x["title"], x["completed"]) for x in now] == [("two", 0), ("uno", 1)]
    with pytest.raises(ValueError):
        temp_db.update_step_title(s[0]["id"], " ")


def test_routine_and_safety_reorder(temp_db):
    ids = [t["id"] for t in temp_db.list_routine_templates()]
    temp_db.move_routine_template(ids[0], 1)
    assert [t["id"] for t in temp_db.list_routine_templates()][:2] == [ids[1], ids[0]]
    assert [r["id"] for r in temp_db.get_routines()][0] != 0
    assert temp_db.get_routines()[0]["title"] == temp_db.list_routine_templates()[0]["title"]
    sid = [i["id"] for i in temp_db.get_safety_items()]
    temp_db.move_safety_item(sid[-1], -1)
    assert [i["id"] for i in temp_db.get_safety_items()][-2] == sid[-1]
    assert temp_db.move_safety_item(99999, 1) is False


# ------------------------------------------------------ safety ticks
def test_safety_ticks_persist_per_day_and_cascade(temp_db):
    a, b = [i["id"] for i in temp_db.get_safety_items()][:2]
    temp_db.set_safety_check(a, True); temp_db.set_safety_check(a, True)
    temp_db.set_safety_check(b, True, "2020-01-01")
    assert temp_db.get_safety_checks() == {a} and temp_db.get_safety_checks("2020-01-01") == {b}
    temp_db.set_safety_check(a, False)
    assert temp_db.get_safety_checks() == set()
    temp_db.set_safety_check(a, True)
    temp_db.delete_safety_item(a)
    assert temp_db.get_safety_checks() == set()


# ----------------------------------------------------- focus persistence
def test_focus_session_lifecycle(temp_db):
    now = 1_000_000.0
    assert temp_db.get_active_focus_session() is None
    sid = temp_db.start_focus_session("Focus", 25, now)
    active = temp_db.get_active_focus_session()
    assert active["id"] == sid and active["end_at"] == now + 1500
    temp_db.start_focus_session("Break", 5, now + 10)       # replaces the running one
    assert temp_db.get_active_focus_session()["mode"] == "Break"
    temp_db.end_focus_session(now + 100)                      # before its end -> stopped
    assert temp_db.get_active_focus_session() is None
    with temp_db.connect() as c:
        assert [r["status"] for r in c.execute("SELECT status FROM focus_sessions ORDER BY id")] == [
            "stopped", "stopped"]
    for bad in [("Nap", 5), ("Focus", 0), ("Focus", 500)]:
        with pytest.raises(ValueError):
            temp_db.start_focus_session(*bad)


def test_focus_completion_counts_only_finished_focus_sessions(temp_db):
    start = datetime.now().timestamp() - 3600
    temp_db.start_focus_session("Focus", 25, start)
    temp_db.end_focus_session(start + 1600)                   # completed
    temp_db.start_focus_session("Focus", 25, start)
    temp_db.end_focus_session(start + 60)                     # stopped early: not counted
    temp_db.start_focus_session("Break", 5, start)
    temp_db.end_focus_session(start + 400)                    # break: not counted
    temp_db.start_focus_session("Focus", 10, start)           # ended by time, never "finished"
    done = temp_db.get_focus_completions(TODAY)
    assert sorted(m for _, m in done) == [10, 25]


# ----------------------------------------------------------- preferences
def test_new_preferences_persist_and_validate(temp_db):
    temp_db.set_setting("ai_enabled", True)
    temp_db.set_setting("ai_url", "http://localhost:11434")
    temp_db.set_setting("ai_model", "qwen2.5-coder:3b")
    temp_db.set_setting("comm_tone", "Direct")
    temp_db.set_setting("day_start", "08:30"); temp_db.set_setting("day_end", "17:45")
    temp_db.set_setting("fixed_break_start", "12:15"); temp_db.set_setting("gap_minutes", 10)
    temp_db.set_setting("high_contrast", True); temp_db.set_setting("show_seconds", False)
    temp_db.set_setting("hidden_cards", ["insights", "backup", "insights"])
    s = temp_db.get_settings()
    assert (s["ai_enabled"], s["ai_url"], s["ai_model"], s["comm_tone"]) == (
        True, "http://localhost:11434", "qwen2.5-coder:3b", "Direct")
    assert (s["day_start"], s["day_end"], s["fixed_break_start"], s["gap_minutes"]) == (
        "08:30", "17:45", "12:15", 10)
    assert s["high_contrast"] is True and s["show_seconds"] is False
    assert s["hidden_cards"] == ["backup", "insights"]
    temp_db.set_setting("fixed_break_start", "")
    assert temp_db.get_settings()["fixed_break_start"] == ""
    for name, bad in [("day_start", ""), ("day_end", "25:00"), ("comm_tone", "Rude"),
                      ("gap_minutes", 99), ("hidden_cards", ["Bad Key!"]),
                      ("fixed_break_minutes", 2), ("ai_url", "x" * 300)]:
        with pytest.raises(ValueError):
            temp_db.set_setting(name, bad)


def test_defaults_are_sensible_and_ai_is_off(temp_db):
    s = temp_db.get_settings()
    assert s["ai_enabled"] is False and s["ai_url"] == "" and s["ai_model"] == ""
    assert (s["day_start"], s["day_end"], s["gap_minutes"]) == ("09:00", "18:00", 5)
    assert s["hidden_cards"] == [] and s["comm_tone"] == "Gentle"
