"""Planner: add, edit, complete, delete tasks; descriptions; break into steps."""
from datetime import time as datetime_time

import streamlit as st
import database as db
import logic
import ui
from views import steps_widget


def _ask_delete(task_id):
    st.session_state.confirm_delete_task = task_id


def _cancel_delete():
    st.session_state.confirm_delete_task = None


def _confirm_delete(task_id, title):
    db.delete_task(task_id)
    st.session_state.confirm_delete_task = None
    st.session_state.edit_task_id = None
    ui.flash("success", f"Task “{title}” deleted.")


def _render_add_form():
    with st.form("add_task", clear_on_submit=True):
        title = st.text_input("Task")
        description = st.text_area("Details (optional)", height=80,
                                   help="Notes, links, or what 'done' looks like.")
        c1, c2 = st.columns(2)
        use_time = c1.checkbox("Add a preferred time")
        due = c1.time_input("Preferred time", value=datetime_time(16, 0))
        priority = c2.selectbox("Priority", db.PRIORITIES, index=1)
        steps_text = st.text_area("Smaller steps (optional, one per line)", height=80,
                                  help="Break a big task into steps you can tick off.")
        submitted = st.form_submit_button("Add task", type="primary")
    if not submitted:
        return
    if not title.strip():
        st.warning("Enter a task name first.")
        return
    task_id = ui.safe(db.add_task, None, title, due.strftime("%H:%M") if use_time else "",
                      priority, description)
    if task_id:
        steps = logic.split_steps(steps_text)
        if steps:
            ui.safe(db.add_steps, None, task_id, steps)
        ui.flash("success", "Task saved to your planner."
                 + (f" {len(steps)} steps added." if steps else ""))
    st.rerun()


def _render_steps(task):
    st.markdown("**Smaller steps**")
    steps = steps_widget.render_steps(task)
    if steps and all(s["completed"] for s in steps) and not task["completed"]:
        st.success("All steps are done. You can mark the whole task complete.")
    with st.form(f"add_steps_{task['id']}", clear_on_submit=True):
        text = st.text_area("Add steps (one per line)", key=f"steps_text_{task['id']}",
                            height=80)
        add = st.form_submit_button("Add steps")
    if add:
        parsed = logic.split_steps(text)
        if not parsed:
            st.warning("Enter at least one step.")
        else:
            ui.safe(db.add_steps, f"{len(parsed)} step(s) added.", task["id"], parsed)
            st.session_state.edit_task_id = task["id"]
            st.rerun()


def _render_task(task, step_counts):
    status = "✓ " if task["completed"] else ""
    expanded = task["id"] == st.session_state.edit_task_id
    with st.expander(f"{status}{task['title']} · {task['priority']}", expanded=expanded):
        with st.form(f"edit_task_{task['id']}"):
            new_title = st.text_input("Task name", value=task["title"])
            new_desc = st.text_area("Details", value=task.get("description", ""), height=80)
            c1, c2 = st.columns(2)
            has_time = c1.checkbox("Has a preferred time", value=bool(task["due_time"]))
            new_time = c1.time_input("Preferred time", value=ui.parse_time(task["due_time"]))
            current = task["priority"] if task["priority"] in db.PRIORITIES else "Normal"
            new_priority = c2.selectbox("Priority", db.PRIORITIES,
                                        index=db.PRIORITIES.index(current))
            new_completed = st.checkbox("Completed", value=bool(task["completed"]))
            save = st.form_submit_button("Save changes")
        if save:
            if not new_title.strip():
                st.warning("Task name cannot be empty.")
            else:
                ok = ui.safe(db.update_task, "Task updated.", task["id"], new_title,
                             new_time.strftime("%H:%M") if has_time else "",
                             new_priority, new_completed, new_desc)
                if ok:
                    st.session_state.edit_task_id = None
                st.rerun()

        _render_steps(task)

        if st.session_state.confirm_delete_task == task["id"]:
            st.warning("Delete this task and its steps? This cannot be undone.")
            d1, d2 = st.columns(2)
            d1.button("Yes, delete", key=f"confirm_delete_{task['id']}", type="primary",
                      on_click=_confirm_delete, args=(task["id"], task["title"]))
            d2.button("Cancel", key=f"cancel_delete_{task['id']}", on_click=_cancel_delete)
        else:
            st.button("Delete task", key=f"delete_{task['id']}", on_click=_ask_delete,
                      args=(task["id"],))


def render():
    settings = db.get_settings()
    st.title("📋 My Planner")
    st.write("Add tasks, edit details, break big tasks into steps, or reschedule your day.")
    _render_add_form()

    tasks = db.get_tasks()
    ui.render_reminders(tasks, settings)
    st.subheader(f"My tasks ({len(tasks)})")
    if not tasks:
        st.info("Your planner is empty. Add one manageable task to begin.")
        return
    view = st.radio("Show", ["All", "To do", "Done"], horizontal=True, key="planner_filter")
    if view == "To do":
        shown = logic.order_tasks(tasks, settings["planning_style"])
    elif view == "Done":
        shown = [t for t in tasks if t["completed"]]
    else:
        shown = tasks
    if not shown:
        st.info("No tasks in this view.")
    counts = db.get_step_counts()
    for task in shown:
        _render_task(task, counts)
