"""UI tests using Streamlit's AppTest harness against a temporary database."""
import time
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

MAIN = str(Path(__file__).resolve().parent.parent / "main.py")

PAGES = ["Dashboard", "Planner", "Focus", "Routines", "Brain Dump",
         "Reflection", "Social Support", "Safety", "Settings"]
EXPECTED_ACTIONS = {
    "qa_start_focus": "Focus", "qa_planner": "Planner", "qa_routines": "Routines",
    "qa_brain_dump": "Brain Dump", "qa_reflection": "Reflection",
    "qa_communication": "Social Support", "qa_safety": "Safety",
    "qa_settings": "Settings",
}


def new_app():
    at = AppTest.from_file(MAIN, default_timeout=15)
    at.run()
    assert not at.exception, at.exception
    return at


def metric_values(at):
    return {m.label: m.value for m in at.metric}


def btn(at, key):
    return [b for b in at.button if b.key == key][0]


def test_app_starts_on_dashboard(temp_db):
    at = new_app()
    assert at.session_state.page == "Dashboard"


def test_all_destinations_available_and_render(temp_db):
    at = new_app()
    sidebar_keys = {b.key for b in at.sidebar.button}
    assert sidebar_keys == {f"nav_{p}" for p in PAGES}
    for page in PAGES:
        at.sidebar.button(key=f"nav_{page}").click().run()
        assert not at.exception, (page, at.exception)
        assert at.session_state.page == page
        if page != "Dashboard":  # every other page offers a way home
            assert btn(at, f"home_{page}")
    btn(at, "home_Settings").click().run()
    assert at.session_state.page == "Dashboard"


def test_empty_state(temp_db):
    at = new_app()
    assert any("haven't added any tasks" in i.value for i in at.info)
    assert any("Nothing planned yet" in i.value for i in at.info)
    assert metric_values(at)["Pending tasks"] == "0"
    assert metric_values(at)["Routines today"] == "0/5"


def test_metrics_reflect_database(temp_db):
    temp_db.add_task("One"); temp_db.add_task("Two"); temp_db.add_task("Three")
    temp_db.set_task_completed(temp_db.get_tasks()[0]["id"], True)
    r = temp_db.get_routines()
    temp_db.set_routine(r[0]["id"], True); temp_db.set_routine(r[1]["id"], True)
    m = metric_values(new_app())
    assert m["Pending tasks"] == "2"
    assert m["Completed tasks"] == "1"
    assert m["Routines today"] == "2/5"


@pytest.mark.parametrize("key,target", EXPECTED_ACTIONS.items())
def test_quick_actions_navigate(temp_db, key, target):
    at = new_app()
    btn(at, key).click().run()
    assert not at.exception
    assert at.session_state.page == target


def test_quick_add_creates_exactly_one_task(temp_db):
    at = new_app()
    btn(at, "qa_add_task").click().run()
    at.text_input(key="qa_title").set_value("Hand in essay")
    [b for b in at.get("form_submit_button") if b.proto.label == "Add task"][0].click().run()
    tasks = temp_db.get_tasks()
    assert [t["title"] for t in tasks] == ["Hand in essay"]
    assert tasks[0]["due_time"] == ""  # no time unless requested
    assert any("Hand in essay" in s.value for s in at.success)
    at.run()  # a plain rerun must not add another
    assert len(temp_db.get_tasks()) == 1


def test_quick_add_rejects_blank_title(temp_db):
    at = new_app()
    btn(at, "qa_add_task").click().run()
    at.text_input(key="qa_title").set_value("   ")
    [b for b in at.get("form_submit_button") if b.proto.label == "Add task"][0].click().run()
    assert temp_db.get_tasks() == []
    assert any("Enter a task name" in w.value for w in at.warning)


def test_complete_from_dashboard_updates_planner_and_counts(temp_db):
    temp_db.add_task("Write report", "10:00", "Important")
    tid = temp_db.get_tasks()[0]["id"]
    at = new_app()
    btn(at, f"dash_done_{tid}").click().run()
    assert temp_db.get_tasks()[0]["completed"] == 1
    m = metric_values(at)
    assert m["Pending tasks"] == "0" and m["Completed tasks"] == "1"
    at.sidebar.button(key="nav_Planner").click().run()
    assert any(e.label.startswith("✓ Write report") for e in at.expander)
    # undo from the dashboard
    at.sidebar.button(key="nav_Dashboard").click().run()
    btn(at, f"dash_undo_{tid}").click().run()
    assert temp_db.get_tasks()[0]["completed"] == 0


def test_edit_shortcut_opens_planner_with_task_expanded(temp_db):
    temp_db.add_task("Edit me")
    tid = temp_db.get_tasks()[0]["id"]
    at = new_app()
    btn(at, f"dash_edit_{tid}").click().run()
    assert at.session_state.page == "Planner"
    assert at.session_state.edit_task_id == tid


def test_plan_shows_only_next_few_tasks(temp_db):
    for i in range(8):
        temp_db.add_task(f"Task {i}")
    at = new_app()
    assert len([b for b in at.button if b.key.startswith("dash_done_")]) == 5
    assert any("3 more waiting" in c.value for c in at.caption)


def test_routine_progress_persists_across_reruns_and_restart(temp_db):
    at = new_app()
    rid = temp_db.get_routines()[0]["id"]
    key = f"dash_routine_{rid}_{date.today().isoformat()}"
    at.checkbox(key=key).check().run()
    assert temp_db.get_routines()[0]["completed"] == 1
    at.run()  # rerun must not reset
    assert metric_values(at)["Routines today"] == "1/5"
    # Routines page shows the same state; then a brand-new session (restart)
    at.sidebar.button(key="nav_Routines").click().run()
    assert at.checkbox(key=f"routines_routine_{rid}_{date.today().isoformat()}").value is True
    assert metric_values(new_app())["Routines today"] == "1/5"


def test_reset_routines_actually_resets(temp_db):
    at = new_app()
    at.sidebar.button(key="nav_Routines").click().run()
    rid = temp_db.get_routines()[0]["id"]
    at.checkbox(key=f"routines_routine_{rid}_{date.today().isoformat()}").check().run()
    btn(at, "reset_routines").click().run()
    assert sum(r["completed"] for r in temp_db.get_routines()) == 0
    assert at.checkbox(key=f"routines_routine_{rid}_{date.today().isoformat()}").value is False


def test_focus_shortcut_uses_single_existing_timer(temp_db):
    at = new_app()
    assert any("No focus session" in m.value for m in at.markdown)
    btn(at, "qa_start_focus").click().run()
    assert at.session_state.page == "Focus"
    assert at.session_state.focus_end is None  # shortcut doesn't auto-start
    assert len([b for b in at.button if b.key == "start_focus_session"]) == 1
    btn(at, "start_focus_session").click().run()
    end = at.session_state.focus_end
    assert end is not None
    # Dashboard displays the same session; it does not create another one.
    at.sidebar.button(key="nav_Dashboard").click().run()
    assert at.session_state.focus_end == end
    assert any("session running" in m.label for m in at.metric)


def test_focus_state_survives_navigation_and_can_stop(temp_db):
    at = new_app()
    at.session_state.focus_end = time.time() + 600
    at.run()
    assert any("session running" in m.label for m in at.metric)
    at.sidebar.button(key="nav_Focus").click().run()
    btn(at, "stop_focus").click().run()
    assert at.session_state.focus_end is None


def test_brain_dump_save_convert_delete(temp_db):
    at = new_app()
    at.sidebar.button(key="nav_Brain Dump").click().run()
    assert any("Nothing here yet" in i.value for i in at.info)
    at.text_area[0].set_value("Buy art supplies")
    [b for b in at.get("form_submit_button")][0].click().run()
    assert [t["content"] for t in temp_db.get_thoughts()] == ["Buy art supplies"]
    tid = temp_db.get_thoughts()[0]["id"]
    btn(at, f"thought_task_{tid}").click().run()
    assert temp_db.get_thoughts() == []
    assert [t["title"] for t in temp_db.get_tasks()] == ["Buy art supplies"]


def test_checkin_is_optional_and_skippable(temp_db):
    at = new_app()
    btn(at, "checkin_skip").click().run()
    assert at.session_state.checkin_skipped is True
    assert not at.exception
