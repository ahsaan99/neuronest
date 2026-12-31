"""End-to-end workflow tests for the 1.3 pages (Streamlit AppTest, temporary database)."""
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import backup
from scheduler import to_minutes

MAIN = str(Path(__file__).resolve().parent.parent / "main.py")
TODAY = date.today().isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def new_app():
    at = AppTest.from_file(MAIN, default_timeout=25)
    at.run()
    assert not at.exception, at.exception
    return at


def open_page(at, page):
    at.sidebar.button(key=f"nav_{page}").click().run()
    assert not at.exception, at.exception
    assert at.session_state.page == page
    return at


def btn(at, key):
    return [b for b in at.button if b.key == key][0]


def has_btn(at, key):
    return any(b.key == key for b in at.button)


def el(collection, label):
    return [e for e in collection if e.label == label][0]


def submit(at, label, index=0):
    [b for b in at.get("form_submit_button") if b.proto.label == label][index].click().run()
    assert not at.exception, at.exception


def text(at):
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [i.value for i in at.info] + [w.value for w in at.warning] + [s.value for s in at.success]
    parts += [c.label for c in at.checkbox]
    return " ".join(parts)


def add_tasks(db, *specs):
    ids = []
    for spec in specs:
        title, minutes = spec[0], spec[1]
        tid = db.add_task(title, spec[2] if len(spec) > 2 else "", spec[3] if len(spec) > 3 else "Normal")
        db.update_task_schedule(tid, duration_minutes=minutes)
        ids.append(tid)
    return ids


# ======================================================== Smart Daily Planner
def test_smart_planner_generate_edit_and_save(temp_db):
    a, b = add_tasks(temp_db, ("Maths", 60, "", "Important"), ("Reading", 30))
    at = open_page(new_app(), "Smart Planner")
    at.checkbox(key=f"sp_inc_{a}").check()
    at.checkbox(key=f"sp_inc_{b}").check()
    btn(at, "sp_generate").click().run()
    assert not at.exception
    assert any("Suggested timetable" in s.value for s in at.subheader)
    assert "All 2 task(s) fit" in text(at)
    assert temp_db.get_plan(TODAY) == []                       # a draft is not saved yet
    # move Reading to another available time, then save
    options = at.selectbox(key=f"sp_move_{b}").options
    target = [o for o in options if o != at.selectbox(key=f"sp_move_{b}").value][-1]
    at.selectbox(key=f"sp_move_{b}").select(target).run()
    assert not at.exception
    btn(at, "sp_save").click().run()
    plan = {p["title"]: p for p in temp_db.get_plan(TODAY)}
    assert plan["Reading"]["start"] == to_minutes(target)          # options are shown as HH:MM
    assert plan["Maths"]["end"] - plan["Maths"]["start"] == 60
    assert temp_db.get_task(a)["title"] == "Maths" and temp_db.get_task(a)["scheduled_date"] == TODAY
    assert any("Timetable saved" in s.value for s in at.success)
    assert any("Saved timetable" in s.value for s in at.subheader)


def test_smart_planner_row_edits_are_saved(temp_db):
    (a,) = add_tasks(temp_db, ("Essay", 30))
    at = open_page(new_app(), "Smart Planner")
    at.number_input(key=f"sp_dur_{a}").set_value(90).run()
    at.checkbox(key=f"sp_flex_{a}").check().run()
    at.selectbox(key=f"sp_prio_{a}").select("Important").run()
    at.checkbox(key=f"sp_hastime_{a}").check().run()
    at.time_input(key=f"sp_time_{a}").set_value(dtime(14, 30)).run()
    t = temp_db.get_task(a)
    assert (t["duration_minutes"], t["is_flexible"], t["priority"], t["due_time"]) == (90, 1, "Important", "14:30")


def test_smart_planner_explains_when_time_is_short_and_offers_alternatives(temp_db):
    temp_db.set_setting("day_start", "09:00"); temp_db.set_setting("day_end", "11:00")
    temp_db.set_setting("gap_minutes", 0)
    a, b, c = add_tasks(temp_db, ("Essay", 90, "", "Important"), ("Revision", 90), ("Tidy", 30, "", "Flexible"))
    at = open_page(new_app(), "Smart Planner")
    for t in (a, b, c):
        at.checkbox(key=f"sp_inc_{t}").check()
    btn(at, "sp_generate").click().run()
    body = text(at)
    assert "Not everything fits" in body and "Not placed today" in body
    assert "another day" in body and "extend your day" in body
    assert "fail" not in body.lower()
    saved_before = temp_db.get_plan(TODAY)
    assert saved_before == []                                  # nothing forced or saved
    nxt = [b_ for b_ in at.button if b_.key.startswith("sp_next_")]
    if nxt:                                                    # flexible task can be moved on request
        nxt[0].click().run()
        assert temp_db.get_task(c)["scheduled_date"] == TOMORROW or \
            any(t["scheduled_date"] == TOMORROW for t in temp_db.get_tasks())


def test_smart_planner_skip_is_gentle_and_task_stays_on_list(temp_db):
    a, b = add_tasks(temp_db, ("One", 30), ("Two", 30))
    at = open_page(new_app(), "Smart Planner")
    for t in (a, b):
        at.checkbox(key=f"sp_inc_{t}").check()
    btn(at, "sp_generate").click().run()
    btn(at, f"sp_skip_{a}").click().run()
    assert "skipped for now" in text(at)
    btn(at, "sp_save").click().run()
    statuses = {p["title"]: p["status"] for p in temp_db.get_plan(TODAY)}
    assert statuses == {"One": "skipped", "Two": "planned"}
    assert temp_db.get_task(a)["completed"] == 0 and temp_db.get_task(a)["scheduled_date"] == ""
    # skipping from the saved timetable
    item = [p for p in temp_db.get_plan(TODAY) if p["title"] == "Two"][0]
    btn(at, f"sp_sskip_{item['id']}").click().run()
    assert any("completely fine" in s.value for s in at.success)
    assert temp_db.get_task(b)["completed"] == 0


def test_saved_timetable_item_can_be_marked_done(temp_db):
    (a,) = add_tasks(temp_db, ("Do it", 30))
    temp_db.save_plan(TODAY, [dict(task_id=a, title="Do it", kind="task", start=540, end=570)])
    at = open_page(new_app(), "Smart Planner")
    item = temp_db.get_plan(TODAY)[0]
    btn(at, f"sp_done_{item['id']}").click().run()
    assert temp_db.get_task(a)["completed"] == 1
    assert "done" in text(at)


def test_smart_planner_empty_state_and_discard(temp_db):
    at = open_page(new_app(), "Smart Planner")
    assert any("no pending tasks" in i.value for i in at.info)
    (a,) = add_tasks(temp_db, ("X", 30))
    at.run()
    at.checkbox(key=f"sp_inc_{a}").check()
    btn(at, "sp_generate").click().run()
    btn(at, "sp_discard").click().run()
    assert not has_btn(at, "sp_save") and temp_db.get_plan(TODAY) == []


# ============================================================ Task Breakdown
def test_breakdown_template_edit_reorder_save_keeps_task_and_existing_steps(temp_db):
    tid = temp_db.add_task("Prepare my science project", "", "Important", "original notes")
    temp_db.add_steps(tid, ["Existing step"])
    at = open_page(new_app(), "Task Breakdown")
    assert "Local AI is off" in text(at)
    btn(at, "bd_template").click().run()
    assert any("generic starting template" in i.value for i in at.info)
    boxes = [t for t in at.text_input if t.label.startswith("Step ") and t.key.startswith("bd_draft_")]
    assert len(boxes) == 6
    boxes[0].set_value("Read the project instructions").run()
    downs = [b for b in at.button if b.key.startswith("bd_down_")]
    downs[0].click().run()                                    # first draft step moves down
    drops = [b for b in at.button if b.key.startswith("bd_drop_")]
    drops[-1].click().run()                                   # remove the last one
    btn(at, "bd_save").click().run()
    steps = [s["title"] for s in temp_db.get_steps(tid)]
    assert steps[0] == "Existing step" and len(steps) == 1 + 5   # appended, not replaced
    assert steps[2] == "Read the project instructions"           # edited step moved to 2nd draft slot
    t = temp_db.get_task(tid)
    assert (t["title"], t["description"], t["priority"], t["completed"]) == (
        "Prepare my science project", "original notes", "Important", 0)
    assert not has_btn(at, "bd_save")                              # draft cleared


def test_breakdown_steps_can_be_edited_completed_reordered_and_removed(temp_db):
    tid = temp_db.add_task("Project")
    temp_db.add_steps(tid, ["first", "second", "third"])
    ids = [s["id"] for s in temp_db.get_steps(tid)]
    at = open_page(new_app(), "Task Breakdown")
    at.text_input(key=f"step_title_{ids[0]}").set_value("FIRST EDITED").run()
    at.checkbox(key=f"step_{ids[1]}").check().run()
    btn(at, f"step_down_{ids[0]}").click().run()
    btn(at, f"step_up_{ids[2]}").click().run()
    btn(at, f"step_del_{ids[1]}").click().run()
    steps = temp_db.get_steps(tid)
    assert [s["title"] for s in steps] == ["third", "FIRST EDITED"] or \
           [s["title"] for s in steps] == ["FIRST EDITED", "third"]
    assert ids[1] not in [s["id"] for s in steps]


def test_breakdown_manual_fallback(temp_db):
    tid = temp_db.add_task("Clean room")
    at = open_page(new_app(), "Task Breakdown")
    at.text_area[0].set_value("- bin\n- floor\n\n- desk")
    submit(at, "Add steps")
    assert [s["title"] for s in temp_db.get_steps(tid)] == ["bin", "floor", "desk"]


def test_breakdown_with_local_ai(temp_db, fake_ollama):
    fake_ollama.reply = ('{"steps": ["Read the project instructions", "List the materials needed", '
                         '"Choose a topic", "Gather information", "Prepare the project", "Review the result"]}')
    temp_db.set_setting("ai_enabled", True); temp_db.set_setting("ai_url", fake_ollama.url)
    tid = temp_db.add_task("Prepare my science project.")
    at = open_page(new_app(), "Task Breakdown")
    btn(at, "bd_ai").click().run()
    assert not at.exception and any("local AI model" in i.value for i in at.info)
    assert len([t for t in at.text_input if t.key.startswith("bd_draft_")]) == 6
    assert temp_db.get_steps(tid) == []                         # draft only; nothing saved yet
    btn(at, "bd_save").click().run()
    assert [s["title"] for s in temp_db.get_steps(tid)][0] == "Read the project instructions"
    assert temp_db.get_task(tid)["title"] == "Prepare my science project."


def test_breakdown_ai_unavailable_falls_back_without_crashing(temp_db):
    temp_db.set_setting("ai_enabled", True); temp_db.set_setting("ai_url", "http://127.0.0.1:9")
    temp_db.add_task("Write report")
    at = open_page(new_app(), "Task Breakdown")
    btn(at, "bd_ai").click().run()
    assert not at.exception
    assert any("Is Ollama running" in w.value and "template" in w.value for w in at.warning)
    assert has_btn(at, "bd_template")                          # manual/template options still there
    btn(at, "bd_template").click().run()
    assert has_btn(at, "bd_save")


def test_breakdown_ai_bad_answer_is_rejected(temp_db, fake_ollama):
    fake_ollama.reply = '{"steps": ["only one"]}'
    temp_db.set_setting("ai_enabled", True); temp_db.set_setting("ai_url", fake_ollama.url)
    temp_db.add_task("Anything")
    at = open_page(new_app(), "Task Breakdown")
    btn(at, "bd_ai").click().run()
    assert any("enough usable steps" in w.value for w in at.warning) and not has_btn(at, "bd_save")


def test_breakdown_without_tasks_points_to_planner(temp_db):
    at = open_page(new_app(), "Task Breakdown")
    assert any("no pending tasks" in i.value for i in at.info)
    btn(at, "bd_open_planner").click().run()
    assert at.session_state.page == "Planner"


# ================================================================ Brain Dump
DUMP = ("buy poster board\nWhy is the report due early?\nAsk my teacher about the extension\n"
        "Maybe build a volcano model\nremember the permission form tomorrow")


def test_brain_dump_organise_review_and_approve(temp_db):
    at = open_page(new_app(), "Brain Dump")
    at.text_area[0].set_value(DUMP)
    submit(at, "Organize into groups")
    assert any("Review before saving" in s.value for s in at.subheader)
    assert temp_db.get_tasks() == [] and temp_db.get_captured_items() == []   # nothing saved yet
    keeps = [c for c in at.checkbox if c.label == "Keep"]
    assert len(keeps) == 5
    keeps[3].uncheck().run()                                          # drop the volcano idea
    texts = [t for t in at.text_input if t.key.startswith("bdr_txt_")]
    texts[0].set_value("Buy poster board (white)").run()
    btn(at, "bdr_save").click().run()
    assert [t["title"] for t in temp_db.get_tasks()] == ["Buy poster board (white)"]
    cats = {c["content"]: c["category"] for c in temp_db.get_captured_items()}
    assert cats == {"Why is the report due early?": "Question",
                    "Ask my teacher about the extension": "Discuss with someone",
                    "remember the permission form tomorrow": "Reminder"}
    assert not has_btn(at, "bdr_save")
    assert not at.exception


def test_brain_dump_changing_group_decides_whether_it_becomes_a_task(temp_db):
    at = open_page(new_app(), "Brain Dump")
    at.text_area[0].set_value("buy glue\nmaybe paint the shelf")
    submit(at, "Organize into groups")
    groups = [s for s in at.selectbox if s.label == "Group"]
    assert groups[0].value == "Task" and groups[1].value == "Idea"
    groups[0].select("Idea").run()                                    # user overrides: not a task
    [s for s in at.selectbox if s.label == "Group"][1].select("Task").run()
    btn(at, "bdr_save").click().run()
    assert [t["title"] for t in temp_db.get_tasks()] == ["maybe paint the shelf"]
    assert [c["content"] for c in temp_db.get_captured_items()] == ["buy glue"]


def test_brain_dump_cancel_and_remove_item(temp_db):
    at = open_page(new_app(), "Brain Dump")
    at.text_area[0].set_value("one\ntwo")
    submit(at, "Organize into groups")
    [b for b in at.button if b.key.startswith("bdr_rm_")][0].click().run()
    assert len([c for c in at.checkbox if c.label == "Keep"]) == 1
    btn(at, "bdr_cancel").click().run()
    assert not has_btn(at, "bdr_save") and temp_db.get_captured_items() == []


def test_brain_dump_blank_organise_warns_and_plain_save_still_works(temp_db):
    at = open_page(new_app(), "Brain Dump")
    at.text_area[0].set_value("   ")
    submit(at, "Organize into groups")
    assert any("Write something first" in w.value for w in at.warning)
    at.text_area[0].set_value("just keep this")
    submit(at, "Save thought")
    assert [t["content"] for t in temp_db.get_thoughts()] == ["just keep this"]


def test_brain_dump_saved_items_can_become_tasks_or_be_deleted(temp_db):
    temp_db.add_captured_items([("Idea", "build model"), ("Question", "why?")])
    at = open_page(new_app(), "Brain Dump")
    items = {c["content"]: c["id"] for c in temp_db.get_captured_items()}
    btn(at, f"cap_task_{items['build model']}").click().run()
    btn(at, f"cap_del_{items['why?']}").click().run()
    assert [t["title"] for t in temp_db.get_tasks()] == ["build model"]
    assert temp_db.get_captured_items() == []


def test_brain_dump_ai_resort_and_failure(temp_db, fake_ollama):
    temp_db.set_setting("ai_enabled", True); temp_db.set_setting("ai_url", fake_ollama.url)
    fake_ollama.reply = '{"items": [{"text": "Buy glue", "category": "Task"}, {"text": "Why?", "category": "Question"}]}'
    at = open_page(new_app(), "Brain Dump")
    at.text_area[0].set_value("glue and some thoughts")
    submit(at, "Organize into groups")
    btn(at, "bdr_ai").click().run()
    assert any("local AI model" in i.value for i in at.info)
    assert [t.value for t in at.text_input if t.key.startswith("bdr_txt_")] == ["Buy glue", "Why?"]
    fake_ollama.reply = "garbage"
    btn(at, "bdr_ai").click().run()
    assert any("offline sorting is still shown" in w.value for w in at.warning)
    assert not at.exception and has_btn(at, "bdr_save")


# ================================================== Adaptive rescheduling UI
def saved_plan(db):
    ids = add_tasks(db, ("A", 30), ("B", 30), ("C", 30))
    db.save_plan(TODAY, [dict(task_id=t, title=n, kind="task", start=540 + 60 * i, end=570 + 60 * i)
                         for i, (t, n) in enumerate(zip(ids, "ABC"))])
    return ids


def test_reschedule_without_plan_points_to_smart_planner(temp_db):
    at = open_page(new_app(), "Reschedule")
    assert any("no saved timetable" in i.value for i in at.info)
    btn(at, "rs_open_planner").click().run()
    assert at.session_state.page == "Smart Planner"


def propose(at, delay=45, now=dtime(9, 0)):
    at.time_input(key="rs_now").set_value(now)
    at.number_input(key="rs_delay").set_value(delay)
    btn(at, "rs_propose").click().run()
    assert not at.exception


def test_reschedule_proposal_needs_approval_and_can_be_kept(temp_db):
    saved_plan(temp_db)
    before = temp_db.get_plan(TODAY)
    at = open_page(new_app(), "Reschedule")
    propose(at)
    assert "normal" in text(at).lower() and "Nothing changes unless you approve" in text(at)
    assert [c for c in at.checkbox if c.key.startswith("rs_ok_")]
    assert temp_db.get_plan(TODAY) == before                  # proposing changes nothing
    btn(at, "rs_keep").click().run()
    assert temp_db.get_plan(TODAY) == before
    assert any("stays exactly as it is" in s.value for s in at.success)
    assert not has_btn(at, "rs_apply")


def test_reschedule_apply_all_changes(temp_db):
    saved_plan(temp_db)
    at = open_page(new_app(), "Reschedule")
    propose(at, delay=45)
    btn(at, "rs_apply").click().run()
    starts = {p["title"]: p["start"] for p in temp_db.get_plan(TODAY)}
    assert starts["A"] == 9 * 60 + 45 and starts["B"] >= 10 * 60 + 15
    plan = temp_db.get_plan(TODAY)
    for x, y in zip(plan, plan[1:]):
        assert x["end"] <= y["start"]
    assert any("Applied" in s.value for s in at.success)


def test_reschedule_unapproved_change_is_not_applied(temp_db):
    saved_plan(temp_db)
    at = open_page(new_app(), "Reschedule")
    propose(at, delay=60)
    boxes = [c for c in at.checkbox if c.key.startswith("rs_ok_")]
    for box in boxes:
        box.uncheck()
    at.run()
    btn(at, "rs_apply").click().run()
    assert {p["title"]: p["start"] for p in temp_db.get_plan(TODAY)} == {"A": 540, "B": 600, "C": 660}


def test_reschedule_partial_approval_that_would_overlap_is_refused(temp_db):
    saved_plan(temp_db)
    at = open_page(new_app(), "Reschedule")
    propose(at, delay=60)                      # A,B,C all shift later
    boxes = [c for c in at.checkbox if c.key.startswith("rs_ok_")]
    boxes[0].set_value(True)
    for box in boxes[1:]:
        box.uncheck()
    at.run()
    btn(at, "rs_apply").click().run()
    assert any("overlap" in w.value for w in at.warning)
    assert {p["title"]: p["start"] for p in temp_db.get_plan(TODAY)} == {"A": 540, "B": 600, "C": 660}


def test_reschedule_skip_marks_status_and_keeps_task(temp_db):
    ids = saved_plan(temp_db)
    at = open_page(new_app(), "Reschedule")
    at.checkbox(key=f"rs_skip_{ids[1]}").check().run()
    propose(at, delay=0)
    btn(at, "rs_apply").click().run()
    assert {p["title"]: p["status"] for p in temp_db.get_plan(TODAY)}["B"] == "skipped"
    t = temp_db.get_task(ids[1])
    assert t["completed"] == 0 and t["scheduled_date"] == ""


def test_reschedule_moves_flexible_task_to_tomorrow_when_day_is_full(temp_db):
    temp_db.set_setting("day_end", "11:00")
    ids = add_tasks(temp_db, ("Deadline work", 60, "", "Important"), ("Tidy up", 60, "", "Flexible"))
    temp_db.update_task_schedule(ids[0], deadline=TODAY)
    temp_db.update_task_schedule(ids[1], is_flexible=True)
    temp_db.save_plan(TODAY, [dict(task_id=ids[0], title="Deadline work", kind="task", start=540, end=600),
                              dict(task_id=ids[1], title="Tidy up", kind="task", start=600, end=660)])
    at = open_page(new_app(), "Reschedule")
    propose(at, delay=30)
    assert "Move to another day" in text(at)
    btn(at, "rs_apply").click().run()
    assert temp_db.get_task(ids[1])["scheduled_date"] == TOMORROW
    statuses = {p["title"]: p["status"] for p in temp_db.get_plan(TODAY)}
    assert statuses["Tidy up"] == "moved" and statuses["Deadline work"] == "planned"


def test_reschedule_nothing_left_message(temp_db):
    (a,) = add_tasks(temp_db, ("A", 30))
    temp_db.save_plan(TODAY, [dict(task_id=a, title="A", kind="task", start=540, end=570, status="done")])
    at = open_page(new_app(), "Reschedule")
    assert any("Nothing is left to adjust" in s.value for s in at.success)


# ======================================================= Dashboard + prefs
TOOL_PAGES = {"smart_planner": "Smart Planner", "breakdown": "Task Breakdown", "reschedule": "Reschedule",
              "insights": "Insights", "backup": "Backup", "ai_settings": "AI Settings"}


@pytest.mark.parametrize("key,page", TOOL_PAGES.items())
def test_dashboard_shortcuts_lead_to_the_right_feature(temp_db, key, page):
    at = new_app()
    btn(at, f"tool_{key}").click().run()
    assert at.session_state.page == page and not at.exception
    btn(at, f"home_{page}").click().run()
    assert at.session_state.page == "Dashboard"


def test_dashboard_cards_can_be_hidden_and_restored(temp_db):
    temp_db.set_setting("hidden_cards", ["insights", "backup", "checkin", "focus_card"])
    at = new_app()
    assert not has_btn(at, "tool_insights") and not has_btn(at, "tool_backup")
    assert has_btn(at, "tool_smart_planner") and not has_btn(at, "checkin_skip")
    assert not any(s.value == "Focus" for s in at.subheader)
    assert has_btn(at, "qa_planner")                         # core quick actions are never hidden
    temp_db.set_setting("hidden_cards", [])
    assert has_btn(new_app(), "tool_insights")


def test_settings_page_saves_new_preferences_and_dashboard_follows(temp_db):
    at = open_page(new_app(), "Settings")
    el(at.selectbox, "Preferred communication style").select("Direct")
    el(at.time_input, "Day starts").set_value(dtime(8, 30))
    el(at.time_input, "Day ends").set_value(dtime(17, 0))
    el(at.number_input, "Minutes between tasks").set_value(10)
    el(at.checkbox, "Include a fixed break in my timetable").check()
    el(at.time_input, "Fixed break starts").set_value(dtime(12, 0))
    el(at.checkbox, "High contrast colours").check()
    el(at.checkbox, "Show seconds on the focus timer").uncheck()
    cards = el(at.multiselect, "Cards to show on Home")
    cards.set_value([k for k in cards.options if k not in ("Weekly Insights", "Backup and Restore")])
    submit(at, "Save settings")
    s = temp_db.get_settings()
    assert (s["comm_tone"], s["day_start"], s["day_end"], s["gap_minutes"], s["fixed_break_start"]) == (
        "Direct", "08:30", "17:00", 10, "12:00")
    assert s["high_contrast"] is True and s["show_seconds"] is False
    assert sorted(s["hidden_cards"]) == ["backup", "insights"]
    home = open_page(new_app(), "Dashboard")
    assert not has_btn(home, "tool_insights") and has_btn(home, "tool_backup") is False
    assert any("#ffffff" in m.value for m in home.markdown)              # high-contrast CSS applied


def test_settings_rejects_day_that_ends_before_it_starts(temp_db):
    at = open_page(new_app(), "Settings")
    el(at.time_input, "Day starts").set_value(dtime(18, 0))
    el(at.time_input, "Day ends").set_value(dtime(9, 0))
    submit(at, "Save settings")
    assert any("must end after it starts" in w.value for w in at.warning)
    assert temp_db.get_settings()["day_start"] == "09:00"


def test_preferences_are_applied_across_pages(temp_db):
    temp_db.set_setting("comm_tone", "Casual"); temp_db.set_setting("show_seconds", False)
    temp_db.set_setting("focus_minutes", 20); temp_db.set_setting("text_size", "Large")
    temp_db.set_setting("day_start", "07:00"); temp_db.set_setting("fixed_break_start", "12:00")
    assert open_page(new_app(), "Social Support").radio(key="social_tone").value == "Casual"
    at = open_page(new_app(), "Focus")
    assert at.number_input(key="focus_minutes_input").value == 20
    btn(at, "start_focus_session").click().run()
    assert any("min" in m.value for m in at.metric) and not any(":" in m.value for m in at.metric)
    assert any("1.15rem" in m.value for m in new_app().markdown)         # text size on every page
    sp = open_page(new_app(), "Smart Planner")
    assert sp.time_input(key="sp_day_start").value == dtime(7, 0)
    assert sp.checkbox(key="sp_use_break").value is True


# ============================================================ AI Settings page
def test_ai_is_off_by_default_and_hidden_everywhere(temp_db):
    temp_db.add_task("x")
    assert not has_btn(open_page(new_app(), "Task Breakdown"), "bd_ai")
    at = open_page(new_app(), "Brain Dump")
    at.text_area[0].set_value("a thought"); submit(at, "Organize into groups")
    assert not has_btn(at, "bdr_ai")
    page = open_page(new_app(), "AI Settings")
    assert page.checkbox[0].value is False and "off" in text(page).lower()


def test_ai_settings_refuse_non_local_address(temp_db):
    at = open_page(new_app(), "AI Settings")
    at.checkbox[0].check()
    el(at.text_input, "Ollama address").set_value("http://example.com:11434")
    submit(at, "Save AI settings")
    assert any("not on this computer" in w.value for w in at.warning)
    assert temp_db.get_settings()["ai_enabled"] is False and temp_db.get_settings()["ai_url"] == ""


def test_ai_settings_save_and_check_connection(temp_db, fake_ollama):
    fake_ollama.models = ["qwen2.5-coder:3b", "other:1b"]
    at = open_page(new_app(), "AI Settings")
    at.checkbox[0].check()
    el(at.text_input, "Ollama address").set_value(fake_ollama.url)
    el(at.text_input, "Model name (optional)").set_value("qwen2.5-coder:3b")
    submit(at, "Save AI settings")
    s = temp_db.get_settings()
    assert s["ai_enabled"] is True and s["ai_url"] == fake_ollama.url and s["ai_model"] == "qwen2.5-coder:3b"
    btn(at, "ai_check").click().run()
    assert any("server is running" in x.value and "other:1b" in x.value for x in at.success)
    assert any("Model that would be used: qwen2.5-coder:3b" in i.value for i in at.info)


def test_ai_settings_server_down_and_missing_model_are_explained(temp_db, fake_ollama):
    temp_db.set_setting("ai_url", "http://127.0.0.1:9")
    at = open_page(new_app(), "AI Settings")
    btn(at, "ai_check").click().run()
    assert any("keeps working without AI" in w.value for w in at.warning) and not at.exception
    temp_db.set_setting("ai_url", fake_ollama.url); temp_db.set_setting("ai_model", "ghost:1b")
    at = open_page(new_app(), "AI Settings")
    btn(at, "ai_check").click().run()
    assert any("not installed" in w.value for w in at.warning)


def test_nothing_is_sent_to_the_ai_server_until_a_button_is_pressed(temp_db, fake_ollama):
    temp_db.set_setting("ai_enabled", True); temp_db.set_setting("ai_url", fake_ollama.url)
    temp_db.add_task("Private task title")
    at = open_page(new_app(), "Task Breakdown")
    for page in ["Brain Dump", "Planner", "Dashboard", "Reflection"]:
        open_page(at, page)
    assert fake_ollama.requests == [] and fake_ollama.headers_seen == []


# ================================================ 1.2 limitations (Part 9)
def test_focus_session_survives_browser_refresh(temp_db):
    at = open_page(new_app(), "Focus")
    btn(at, "start_focus_session").click().run()
    end = at.session_state.focus_end
    refreshed = new_app()                                    # a brand new session = browser refresh
    assert abs(refreshed.session_state.focus_end - end) < 1
    assert refreshed.session_state.focus_mode == "Focus"
    open_page(refreshed, "Focus")
    assert any("session running" in s.value for s in refreshed.subheader)
    btn(refreshed, "stop_focus").click().run()
    assert new_app().session_state.focus_end is None          # stopping also persists


def test_focus_finished_while_away_shows_completion_after_refresh(temp_db):
    temp_db.start_focus_session("Focus", 25, time.time() - 30 * 60)
    at = open_page(new_app(), "Focus")
    assert any("complete" in s.value for s in at.subheader)
    assert "Before you switch" in text(at)
    btn(at, "stop_focus").click().run()                       # Finish
    assert temp_db.get_active_focus_session() is None
    assert len(temp_db.get_focus_completions(TODAY)) == 1       # counted for Insights


def test_starting_a_new_session_replaces_the_stored_one(temp_db):
    at = open_page(new_app(), "Focus")
    btn(at, "start_focus_session").click().run()
    btn(at, "stop_focus").click().run()
    btn(at, "start_break_session").click().run()
    assert temp_db.get_active_focus_session()["mode"] == "Break"
    assert new_app().session_state.focus_mode == "Break"


def test_safety_ticks_persist_across_sessions_and_days(temp_db):
    at = open_page(new_app(), "Safety")
    first = temp_db.get_safety_items()[0]["id"]
    at.checkbox(key=f"safety_{first}").check().run()
    assert temp_db.get_safety_checks() == {first}
    fresh = open_page(new_app(), "Safety")
    assert fresh.checkbox(key=f"safety_{first}").value is True
    assert [c.value for c in fresh.checkbox].count(True) == 1
    fresh.checkbox(key=f"safety_{first}").uncheck().run()
    assert temp_db.get_safety_checks() == set()
    assert "each day" in text(fresh)


def test_reorder_buttons_work_for_steps_routines_and_safety(temp_db):
    tid = temp_db.add_task("T"); temp_db.add_steps(tid, ["s1", "s2"])
    s = [x["id"] for x in temp_db.get_steps(tid)]
    at = open_page(new_app(), "Planner")
    btn(at, f"step_down_{s[0]}").click().run()
    assert [x["title"] for x in temp_db.get_steps(tid)] == ["s2", "s1"]
    r = [t["id"] for t in temp_db.list_routine_templates()]
    at = open_page(new_app(), "Routines")
    btn(at, f"rt_down_{r[0]}").click().run()
    assert [t["id"] for t in temp_db.list_routine_templates()][:2] == [r[1], r[0]]
    sf = [i["id"] for i in temp_db.get_safety_items()]
    at = open_page(new_app(), "Safety")
    btn(at, f"sf_up_{sf[1]}").click().run()
    assert [i["id"] for i in temp_db.get_safety_items()][:2] == [sf[1], sf[0]]
    assert not at.exception


def test_reorder_controls_have_accessible_names(temp_db):
    tid = temp_db.add_task("T"); temp_db.add_steps(tid, ["Write intro", "Write end"])
    at = open_page(new_app(), "Planner")
    helps = [b.help for b in at.button if b.key.startswith("step_down_") or b.key.startswith("step_up_")]
    assert "Move down: Write intro" in helps and "Move up: Write end" in helps


def test_reminder_wording_distinguishes_in_app_from_system_notifications(temp_db):
    page = open_page(new_app(), "Settings")
    body = text(page)
    assert "not** operating-system notifications" in body or "not operating-system notifications" in body
    focus = open_page(new_app(), "Focus")
    assert "no sounds and no system notifications" in text(focus)


# ============================================================ Weekly Insights
def test_insights_page_shows_real_numbers_and_kind_wording(temp_db):
    a = temp_db.add_task("A"); b = temp_db.add_task("B")
    temp_db.set_task_completed(a, True); temp_db.set_task_completed(b, True)
    temp_db.start_focus_session("Focus", 25, time.time() - 3000); temp_db.end_focus_session()
    temp_db.set_routine(temp_db.get_routines()[0]["id"], True)
    c = temp_db.add_task("Carried"); temp_db.update_task_schedule(c, scheduled_date="2020-01-01")
    at = open_page(new_app(), "Insights")
    body = text(at)
    assert "completed 2 task(s)" in body and "1 focus session" in body
    assert "Carried" in body and "normal" in body.lower()
    assert len(at.get("vega_lite_chart")) == 3
    for bad in ["fail", "worst", "behind", "lazy", "missed"]:
        assert bad not in body.lower()
    assert "no ranking" in body and "no comparison with anyone else" in body
    assert "does not measure your health" in body


def test_insights_page_with_no_data_is_calm(temp_db):
    at = open_page(new_app(), "Insights")
    assert "That is fine" in text(at) and not at.exception


# ================================================================== Backup UI
def test_backup_page_export_options(temp_db):
    temp_db.add_reflection("secret words")
    at = open_page(new_app(), "Backup")
    assert len(at.get("download_button")) == 1
    assert at.checkbox(key="bk_reflections").value is False       # private journal excluded by default
    assert "not encrypted" in text(at)
    path_btn = btn(at, "bk_snapshot")
    path_btn.click().run()
    assert any("saved to" in s.value for s in at.success)
    assert list(backup.backup_dir().glob("*manual*"))


def test_backup_restore_requires_explicit_confirmation(temp_db):
    temp_db.add_task("Original")
    payload = backup.export_data(True)
    temp_db.add_task("Added after backup")
    at = open_page(new_app(), "Backup")
    at.session_state["bk_payload"] = payload
    at.run()
    body = text(at)
    assert "replaces" in body and "Tasks: 2 now → 1 from backup" in body
    assert btn(at, "bk_restore").disabled
    assert len(temp_db.get_tasks()) == 2                       # nothing happened yet
    at.checkbox(key="bk_confirm").check().run()
    assert not btn(at, "bk_restore").disabled
    btn(at, "bk_restore").click().run()
    assert [t["title"] for t in temp_db.get_tasks()] == ["Original"]
    assert any("safety copy" in s.value.lower() or "saved first" in s.value for s in at.success)
    assert list(backup.backup_dir().glob("*before_restore*"))
    assert "bk_payload" not in at.session_state


def test_backup_restore_can_be_cancelled(temp_db):
    temp_db.add_task("Keep")
    at = open_page(new_app(), "Backup")
    at.session_state["bk_payload"] = backup.export_data(False)
    at.run()
    btn(at, "bk_cancel").click().run()
    assert not has_btn(at, "bk_restore") and [t["title"] for t in temp_db.get_tasks()] == ["Keep"]


def test_backup_reflections_kept_when_backup_excludes_them(temp_db):
    temp_db.add_reflection("mine")
    at = open_page(new_app(), "Backup")
    at.session_state["bk_payload"] = backup.export_data(False)
    at.run()
    assert "kept as they are" in text(at)
