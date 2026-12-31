"""Workflow tests for the connected app (temporary database, Streamlit AppTest)."""
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

MAIN = str(Path(__file__).resolve().parent.parent / "main.py")
TODAY = date.today().isoformat()


def new_app():
    at = AppTest.from_file(MAIN, default_timeout=20)
    at.run()
    assert not at.exception, at.exception
    return at


def open_page(at, page):
    at.sidebar.button(key=f"nav_{page}").click().run()
    assert not at.exception, at.exception
    assert at.session_state.page == page
    return at


def el(collection, label):
    return [e for e in collection if e.label == label][0]


def submit(at, label, index=0):
    [b for b in at.get("form_submit_button") if b.proto.label == label][index].click().run()
    assert not at.exception, at.exception


def btn(at, key):
    return [b for b in at.button if b.key == key][0]


def metrics(at):
    return {m.label: m.value for m in at.metric}


# ------------------------------------------------------------- planner
def test_planner_add_with_details_time_and_steps(temp_db):
    at = open_page(new_app(), "Planner")
    el(at.text_input, "Task").set_value("Science project")
    el(at.text_area, "Details (optional)").set_value("Poster + 2 minute talk")
    el(at.checkbox, "Add a preferred time").check()
    el(at.selectbox, "Priority").select("Important")
    el(at.text_area, "Smaller steps (optional, one per line)").set_value("- Pick topic\n- Make poster\n\n- Practise")
    submit(at, "Add task")
    task = temp_db.get_tasks()[0]
    assert (task["title"], task["priority"], task["description"]) == (
        "Science project", "Important", "Poster + 2 minute talk")
    assert task["due_time"] == "16:00"
    assert [s["title"] for s in temp_db.get_steps(task["id"])] == ["Pick topic", "Make poster", "Practise"]
    assert any("3 steps added" in s.value for s in at.success)


def test_planner_without_time_checkbox_has_no_time(temp_db):
    at = open_page(new_app(), "Planner")
    el(at.text_input, "Task").set_value("No time task")
    submit(at, "Add task")
    assert temp_db.get_tasks()[0]["due_time"] == ""


def test_planner_rejects_blank_and_duplicate_submissions(temp_db):
    at = open_page(new_app(), "Planner")
    el(at.text_input, "Task").set_value("   ")
    submit(at, "Add task")
    assert temp_db.get_tasks() == [] and any("Enter a task name" in w.value for w in at.warning)
    el(at.text_input, "Task").set_value("Read")
    submit(at, "Add task")
    el(at.text_input, "Task").set_value("Read")  # accidental second submit
    submit(at, "Add task")
    assert len(temp_db.get_tasks()) == 1
    assert any("just added" in w.value for w in at.warning)


def test_planner_edit_saves_all_fields(temp_db):
    tid = temp_db.add_task("Old", "", "Normal")
    at = open_page(new_app(), "Planner")
    el(at.text_input, "Task name").set_value("New name")
    el(at.text_area, "Details").set_value("Some notes")
    el(at.checkbox, "Has a preferred time").check()
    el(at.checkbox, "Completed").check()
    submit(at, "Save changes")
    t = temp_db.get_task(tid)
    assert (t["title"], t["description"], t["completed"], t["due_time"]) == (
        "New name", "Some notes", 1, "16:00")
    assert any(e.label.startswith("✓ New name") for e in at.expander)


def test_planner_delete_needs_confirmation(temp_db):
    tid = temp_db.add_task("Delete me")
    temp_db.add_steps(tid, ["s1"])
    at = open_page(new_app(), "Planner")
    btn(at, f"delete_{tid}").click().run()
    assert temp_db.get_task(tid) is not None  # first click only asks
    btn(at, f"cancel_delete_{tid}").click().run()
    assert temp_db.get_task(tid) is not None
    btn(at, f"delete_{tid}").click().run()
    btn(at, f"confirm_delete_{tid}").click().run()
    assert temp_db.get_task(tid) is None and temp_db.get_steps(tid) == []


def test_steps_toggle_persist_and_show_on_dashboard(temp_db):
    tid = temp_db.add_task("Project")
    temp_db.add_steps(tid, ["a", "b"])
    at = open_page(new_app(), "Planner")
    sid = temp_db.get_steps(tid)[0]["id"]
    at.checkbox(key=f"step_{sid}").check().run()
    assert temp_db.get_step_counts()[tid] == (1, 2)
    open_page(at, "Dashboard")
    assert any("1/2 steps" in m.value for m in at.markdown)


def test_add_steps_from_existing_task(temp_db):
    tid = temp_db.add_task("Big task")
    at = open_page(new_app(), "Planner")
    at.text_area(key=f"steps_text_{tid}").set_value("one\ntwo")
    submit(at, "Add steps")
    assert [s["title"] for s in temp_db.get_steps(tid)] == ["one", "two"]


def test_dashboard_and_planner_show_same_tasks_without_restart(temp_db):
    at = new_app()
    temp_db.add_task("Added elsewhere", "09:00", "Important", "details here")
    at.run()
    assert any("Added elsewhere" in m.value for m in at.markdown)
    open_page(at, "Planner")
    assert any("Added elsewhere" in e.label for e in at.expander)
    assert any("(1)" in s.value for s in at.subheader)


# --------------------------------------------------------------- focus
def test_focus_custom_durations_start_stop(temp_db):
    at = open_page(new_app(), "Focus")
    at.number_input(key="focus_minutes_input").set_value(40)
    at.number_input(key="break_minutes_input").set_value(10)
    before = time.time()
    btn(at, "start_focus_session").click().run()
    assert at.session_state.focus_mode == "Focus"
    assert 40 * 60 - 5 <= at.session_state.focus_end - before <= 40 * 60 + 5
    assert temp_db.get_settings()["focus_minutes"] == 40  # remembered
    assert any("Focus session running" in s.value for s in at.subheader)
    btn(at, "stop_focus").click().run()
    assert at.session_state.focus_end is None
    assert any("Session stopped" in i.value for i in at.info)
    at.number_input(key="break_minutes_input").set_value(10)
    btn(at, "start_break_session").click().run()
    assert at.session_state.focus_mode == "Break"
    assert 10 * 60 - 5 <= at.session_state.focus_end - time.time() <= 10 * 60 + 5


def test_focus_completion_shows_transition_and_next_step(temp_db):
    temp_db.add_task("Next thing")
    temp_db.set_setting("break_minutes", 7)
    at = open_page(new_app(), "Focus")
    at.session_state.focus_mode = "Focus"
    at.session_state.focus_end = time.time() - 1
    at.run()
    assert any("complete" in s.value for s in at.subheader)
    assert any("Before you switch" in m.value for m in at.markdown)
    assert any("Next thing" in c.value for c in at.caption)
    assert btn(at, "next_break").label == "Start 7-minute break"
    btn(at, "next_break").click().run()
    assert at.session_state.focus_mode == "Break"
    assert 7 * 60 - 5 <= at.session_state.focus_end - time.time() <= 7 * 60 + 5


def test_focus_state_consistent_across_pages(temp_db):
    at = new_app()
    end = time.time() + 900
    at.session_state.focus_end = end
    for page in ["Planner", "Routines", "Settings", "Dashboard", "Focus"]:
        open_page(at, page)
        assert at.session_state.focus_end == end
    assert any("running" in m.label for m in at.metric) is False  # Focus page uses subheader
    assert any("running" in s.value for s in at.subheader)


def test_focus_page_states_the_limitations(temp_db):
    at = open_page(new_app(), "Focus")
    text = " ".join(m.value for m in at.markdown)
    assert "no sounds and no system notifications" in text
    assert "only runs while this app is open" in text


# ------------------------------------------------------------ routines
def test_routine_create_rename_remove_and_home_progress(temp_db):
    at = open_page(new_app(), "Routines")
    el(at.text_input, "New routine item").set_value("Stretch")
    submit(at, "Add routine")
    assert len(temp_db.get_routines()) == 6
    tid = [t for t in temp_db.list_routine_templates() if t["title"] == "Stretch"][0]["id"]
    at.text_input(key=f"rt_name_{tid}").set_value("Short walk")
    submit(at, "Save", index=-1)  # Stretch is the last routine
    assert "Short walk" in [r["title"] for r in temp_db.get_routines()]
    rid = [r for r in temp_db.get_routines() if r["title"] == "Short walk"][0]["id"]
    at.checkbox(key=f"routines_routine_{rid}_{TODAY}").check().run()
    open_page(at, "Dashboard")
    assert metrics(at)["Routines today"] == "1/6"
    open_page(at, "Routines")
    btn(at, f"rt_remove_{tid}").click().run()
    assert len(temp_db.get_routines()) == 5
    open_page(at, "Dashboard")
    assert metrics(at)["Routines today"] == "0/5"  # removed item no longer counts


def test_routine_duplicate_rejected(temp_db):
    at = open_page(new_app(), "Routines")
    el(at.text_input, "New routine item").set_value("check my timetable")
    submit(at, "Add routine")
    assert len(temp_db.get_routines()) == 5
    assert any("already have" in w.value for w in at.warning)


# ---------------------------------------------------------- reflection
def test_reflection_save_hide_show_delete(temp_db):
    at = open_page(new_app(), "Reflection")
    assert any("No entries yet" in i.value for i in at.info)
    at.selectbox[0].select("What went well today?")
    at.text_area[0].set_value("Finished my homework")
    submit(at, "Save entry")
    entries = temp_db.get_reflections()
    assert entries[0]["content"] == "Finished my homework"
    assert entries[0]["prompt"] == "What went well today?"
    assert "Finished my homework" not in " ".join(m.value for m in at.markdown)  # hidden
    at.toggle(key="reflection_show").set_value(True).run()
    assert any("Finished my homework" in m.value for m in at.markdown)
    btn(at, f"refl_del_{entries[0]['id']}").click().run()
    assert temp_db.get_reflections() == []


def test_reflection_delete_all_needs_confirmation(temp_db):
    temp_db.add_reflection("a"); temp_db.add_reflection("b")
    at = open_page(new_app(), "Reflection")
    at.toggle(key="reflection_show").set_value(True).run()
    assert btn(at, "refl_delete_all").disabled
    at.checkbox(key="confirm_clear_reflections").check().run()
    assert not btn(at, "refl_delete_all").disabled
    btn(at, "refl_delete_all").click().run()
    assert temp_db.get_reflections() == []


def test_reflection_page_makes_no_ai_claims_and_blank_rejected(temp_db):
    at = open_page(new_app(), "Reflection")
    assert any("not sent to any AI" in c.value for c in at.caption)
    at.text_area[0].set_value("  ")
    submit(at, "Save entry")
    assert temp_db.get_reflections() == []


# ------------------------------------------------------ social support
def test_social_helper_output_and_editing(temp_db):
    at = open_page(new_app(), "Social Support")
    at.selectbox(key="social_scenario").select("Requesting a break").run()
    at.radio(key="social_tone").set_value("Direct").run()
    box = at.text_area[0]
    assert box.value.startswith("I need a break")
    at.text_input(key="social_topic_Requesting a break").set_value("ten minutes").run()
    assert "ten minutes" in at.text_area[0].value
    at.text_area[0].set_value("My own wording").run()
    assert at.text_area[0].value == "My own wording" and not at.exception


def test_social_has_required_scenarios(temp_db):
    at = open_page(new_app(), "Social Support")
    options = at.selectbox(key="social_scenario").options
    for needed in ["Asking for clarification", "Requesting a break",
                   "Communicating a preference", "Handling a change in plans"]:
        assert needed in options


# -------------------------------------------------------------- safety
def test_safety_custom_items_and_contacts(temp_db):
    temp_db.set_setting("emergency_number", "112")
    temp_db.set_setting("trusted_contact", "Alex")
    at = open_page(new_app(), "Safety")
    assert len(at.checkbox) == 5
    el(at.text_input, "New checklist item").set_value("Charge my phone")
    submit(at, "Add item")
    assert len(at.checkbox) == 6
    assert any("112" in m.value for m in at.markdown) and any("Alex" in m.value for m in at.markdown)
    assert any("cannot call or alert" in w.value for w in at.warning)
    sid = temp_db.get_safety_items()[0]["id"]
    btn(at, f"sf_remove_{sid}").click().run()
    assert len(at.checkbox) == 5


# ------------------------------------------------------------ settings
def test_settings_persist_across_restart(temp_db):
    at = open_page(new_app(), "Settings")
    el(at.selectbox, "Planning style").select("Structured")
    el(at.selectbox, "In-app reminders").select("Standard")
    el(at.selectbox, "Text size").select("Large")
    el(at.checkbox, "Reduce motion and animations").check()
    el(at.number_input, "Focus minutes").set_value(30)
    el(at.text_input, "My local emergency number (optional)").set_value("999")
    submit(at, "Save settings")
    s = temp_db.get_settings()
    assert (s["planning_style"], s["reminder_style"], s["text_size"], s["reduce_motion"],
            s["focus_minutes"], s["emergency_number"]) == ("Structured", "Standard", "Large", True, 30, "999")
    fresh = open_page(new_app(), "Settings")  # simulated restart
    assert el(fresh.selectbox, "Planning style").value == "Structured"
    assert el(fresh.number_input, "Focus minutes").value == 30
    assert any("1.15rem" in m.value and "animation: none" in m.value for m in fresh.markdown)


def test_settings_explain_reminders_are_not_system_notifications(temp_db):
    at = open_page(new_app(), "Settings")
    assert any("not** operating-system notifications" in c.value for c in at.caption)


def test_planning_style_changes_dashboard_order(temp_db):
    temp_db.add_task("Important no time", "", "Important")
    temp_db.add_task("Normal early", "08:00", "Normal")
    def first_done_key(at):
        return [b.key for b in at.button if b.key.startswith("dash_done_")][0]
    ids = {t["title"]: t["id"] for t in temp_db.get_tasks()}
    assert first_done_key(new_app()) == f"dash_done_{ids['Important no time']}"
    temp_db.set_setting("planning_style", "Structured")
    assert first_done_key(new_app()) == f"dash_done_{ids['Normal early']}"


def test_in_app_reminder_appears_for_near_task_and_can_be_off(temp_db):
    now = datetime.now()
    if now.hour * 60 + now.minute > 23 * 60 + 30:
        pytest.skip("too close to midnight")
    soon = (now + timedelta(minutes=10)).strftime("%H:%M")
    temp_db.add_task("Soon task", soon)
    at = new_app()
    assert any("Soon task" in i.value for i in at.info)
    assert any("does not send a system notification" in c.value for c in at.caption)
    temp_db.set_setting("reminder_style", "Off")
    at = new_app()
    assert not any("Soon task" in i.value for i in at.info)


# --------------------------------------------------------- integration
def test_every_page_has_home_route_and_renders_with_data(temp_db):
    tid = temp_db.add_task("T", "10:00", "Important", "d")
    temp_db.add_steps(tid, ["s"])
    temp_db.add_thought("idea"); temp_db.add_reflection("r")
    at = new_app()
    for page in ["Planner", "Focus", "Routines", "Brain Dump", "Reflection",
                 "Social Support", "Safety", "Settings"]:
        open_page(at, page)
        btn(at, f"home_{page}").click().run()
        assert at.session_state.page == "Dashboard" and not at.exception
