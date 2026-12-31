"""Home dashboard: overview, quick actions, plan, routines, focus, check-in."""
import time
from datetime import date, datetime, time as datetime_time

import streamlit as st
import database as db
import logic
import ui


def _toggle_quick_add():
    st.session_state.show_quick_add = not st.session_state.show_quick_add


def _mark_task(task_id, completed, title):
    db.set_task_completed(task_id, completed)
    ui.flash("success", f"“{title}” marked as done." if completed
             else f"“{title}” moved back to your to-do list.")


def _greeting():
    hour = datetime.now().hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def render_overview(tasks, routines):
    pending = [t for t in tasks if not t["completed"]]
    routine_done = sum(r["completed"] for r in routines)
    st.title(f"{_greeting()}, welcome to NeuroX")
    st.write(f"**{datetime.now().strftime('%A, %d %B %Y')}** · Your day, your pace.")
    a, b, c = st.columns(3)
    with a.container(border=True):
        st.metric("Pending tasks", len(pending))
    with b.container(border=True):
        st.metric("Completed tasks", len(tasks) - len(pending))
    with c.container(border=True):
        st.metric("Routines today", f"{routine_done}/{len(routines)}")
    if not tasks:
        st.info("You haven't added any tasks yet. Choose “Add Task” below to "
                "start with one small, manageable step.")


def render_quick_actions():
    st.subheader("Quick actions")
    for start in range(0, len(ui.QUICK_ACTIONS), 3):
        cols = st.columns(3)
        for col, (key, label, target) in zip(cols, ui.QUICK_ACTIONS[start:start + 3]):
            with col:
                if target is None:
                    st.button(label, key=f"qa_{key}", on_click=_toggle_quick_add,
                              use_container_width=True, type="primary")
                else:
                    st.button(label, key=f"qa_{key}", on_click=ui.go, args=(target,),
                              use_container_width=True)


def render_tool_cards(settings):
    visible = [c for c in ui.TOOL_CARDS if ui.card_visible(settings, c[0])]
    if not visible:
        return
    st.subheader("Planning and tools")
    for start in range(0, len(visible), 3):
        cols = st.columns(3)
        for col, (key, label, target) in zip(cols, visible[start:start + 3]):
            with col:
                st.button(label, key=f"tool_{key}", on_click=ui.go, args=(target,),
                          use_container_width=True)
    st.caption("You can hide any of these cards in Settings.")


def render_quick_add():
    with st.container(border=True):
        st.subheader("Add a task")
        with st.form("quick_add_task", clear_on_submit=True):
            title = st.text_input("Task", key="qa_title")
            c1, c2 = st.columns(2)
            use_time = c1.checkbox("Add a preferred time", key="qa_use_time")
            due = c1.time_input("Preferred time", value=datetime_time(16, 0), key="qa_time")
            priority = c2.selectbox("Priority", db.PRIORITIES, index=1, key="qa_priority")
            s1, s2 = st.columns(2)
            submitted = s1.form_submit_button("Add task", type="primary")
            closed = s2.form_submit_button("Close")
    if submitted:
        if not title.strip():
            st.warning("Enter a task name first.")
            return
        ok = ui.safe(db.add_task, f"Task “{title.strip()}” saved to your planner.",
                     title, due.strftime("%H:%M") if use_time else "", priority)
        if ok:
            st.session_state.show_quick_add = False
        st.rerun()
    elif closed:
        st.session_state.show_quick_add = False
        st.rerun()


def render_todays_plan(tasks, settings):
    st.subheader("Today's plan")
    ordered = logic.order_tasks(tasks, settings["planning_style"])
    done = [t for t in tasks if t["completed"]]
    steps = db.get_step_counts()
    if not tasks:
        st.info("Nothing planned yet. Add a task and it will appear here.")
    elif not ordered:
        st.success("Everything on your list is done. Nice work.")
    else:
        st.caption(f"Order: {settings['planning_style']}. "
                   f"{logic.PLANNING_STYLE_HELP[settings['planning_style']]}")
    for task in ordered[:5]:
        with st.container(border=True):
            st.markdown(f"**{task['title']}**  \n{ui.task_line(task, steps)}")
            if task.get("description"):
                st.caption(task["description"][:140] + ("…" if len(task["description"]) > 140 else ""))
            b1, b2 = st.columns(2)
            b1.button("✓ Mark done", key=f"dash_done_{task['id']}", on_click=_mark_task,
                      args=(task["id"], True, task["title"]), use_container_width=True)
            b2.button("✏️ Edit", key=f"dash_edit_{task['id']}", on_click=ui.go,
                      args=("Planner", task["id"]), use_container_width=True)
    if len(ordered) > 5:
        st.caption(f"{len(ordered) - 5} more waiting in your planner.")
    if done:
        with st.expander(f"Completed ({len(done)})"):
            for task in done:
                c1, c2 = st.columns([3, 1])
                c1.write(f"✓ **Done:** {task['title']}")
                c2.button("Undo", key=f"dash_undo_{task['id']}", on_click=_mark_task,
                          args=(task["id"], False, task["title"]))
    ui.nav_button("Open full Planner", "Planner", "dash_open_planner")


def render_routine_progress(routines, day):
    st.subheader("Routine progress")
    done = sum(r["completed"] for r in routines)
    st.progress(done / len(routines) if routines else 0)
    if routines:
        st.caption(f"{done} of {len(routines)} complete today")
        ui.routine_checklist(routines, day, "dash")
    else:
        st.info("You have no routine items. Add some on the Routines page.")
    ui.nav_button("View or edit routines", "Routines", "dash_open_routines")


def render_focus_status():
    st.subheader("Focus")
    live = logic.timer_state(st.session_state.focus_end, time.time()) == "running"

    def body():
        left = logic.remaining_seconds(st.session_state.focus_end, time.time())
        if live and left == 0:
            st.rerun()  # one full refresh when the session ends; polling then stops
        if left is None:
            st.write("No focus session is running.")
        elif left == 0:
            st.success("Your session is complete. Open Focus to continue.")
        else:
            st.metric(f"{st.session_state.focus_mode} session running",
                      logic.clock(left, db.get_settings()["show_seconds"]))

    # Display only: reads the same session state as the Focus page, no new timer.
    st.fragment(run_every="1s" if live else None)(body)()
    ui.nav_button("Open Focus", "Focus", "dash_open_focus")


def render_checkin():
    st.subheader("Optional check-in")
    if st.session_state.checkin_skipped:
        st.caption("Check-in skipped for now.")
        return
    with st.expander("How is your energy today?"):
        choice = st.radio("Energy right now", ["Low", "Steady", "High"], index=None,
                          horizontal=True, key="checkin_energy",
                          help="Optional. Nothing is saved.")
        tips = {"Low": "Consider one small task, or a short break first.",
                "Steady": "A focus session could work well.",
                "High": "Good time for something that needs more effort."}
        if choice:
            st.info(tips[choice])
        st.button("Skip check-in", key="checkin_skip",
                  on_click=lambda: st.session_state.update(checkin_skipped=True))
        st.caption("Your answer is not stored and clears when you close the app. "
                   "This is not a diagnostic tool.")


def render():
    settings = db.get_settings()
    day = date.today().isoformat()
    tasks = db.get_tasks()
    routines = db.get_routines(day)
    render_overview(tasks, routines)
    ui.render_reminders(tasks, settings)
    st.divider()
    render_quick_actions()
    if st.session_state.show_quick_add:
        render_quick_add()
    render_tool_cards(settings)
    st.divider()
    left, right = st.columns([3, 2], gap="large")
    with left:
        render_todays_plan(tasks, settings)
    with right:
        render_routine_progress(routines, day)
        if ui.card_visible(settings, "focus_card"):
            render_focus_status()
        if ui.card_visible(settings, "checkin"):
            render_checkin()
    st.info("NeuroX AI supports daily activities. It does not diagnose or treat ADHD.")
