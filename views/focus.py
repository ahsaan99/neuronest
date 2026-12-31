"""Focus space: configurable focus/break timer with clear idle/running/complete states.

State lives in st.session_state (focus_end, focus_mode) so navigation and reruns
never change the remaining time: it is always computed from the end timestamp.
"""
import time

import streamlit as st
import database as db
import logic
import ui


def _begin(mode, minutes):
    ui.start_focus(mode, minutes)


def _start_from_inputs(mode):
    key = "focus_minutes_input" if mode == "Focus" else "break_minutes_input"
    minutes = st.session_state[key]
    setting = "focus_minutes" if mode == "Focus" else "break_minutes"
    try:
        db.set_setting(setting, minutes)  # remember the chosen length
    except ValueError as err:
        ui.flash("warning", str(err))
        return
    _begin(mode, minutes)


def _finish():
    ui.finish_focus()


def _transition_card(settings, finished_mode):
    st.markdown("**Before you switch activities**")
    st.markdown("- Jot down where you stopped, so it is easy to pick up later.\n"
                "- Stand, stretch, or have some water if you like.\n"
                "- Choose one small next step.")
    nxt = logic.order_tasks(db.get_tasks(), settings["planning_style"])
    if nxt:
        st.caption(f"A possible next task from your planner: “{nxt[0]['title']}”. "
                   "Ignore this if something else suits you better.")


def _render_idle(settings):
    st.write("Choose how long to focus and how long to rest. A common pattern is "
             "25 minutes of focus then a 5-minute break, but use what works for you.")
    c1, c2 = st.columns(2)
    c1.number_input("Focus length (minutes)", min_value=1, max_value=180,
                    value=settings["focus_minutes"], key="focus_minutes_input")
    c2.number_input("Break length (minutes)", min_value=1, max_value=60,
                    value=settings["break_minutes"], key="break_minutes_input")
    b1, b2 = st.columns(2)
    b1.button("Start focus session", key="start_focus_session", type="primary",
              on_click=_start_from_inputs, args=("Focus",), use_container_width=True)
    b2.button("Start break", key="start_break_session",
              on_click=_start_from_inputs, args=("Break",), use_container_width=True)


def _render_running(show_seconds):
    @st.fragment(run_every="1s" if show_seconds else "10s")
    def countdown():
        left = logic.remaining_seconds(st.session_state.focus_end, time.time())
        if left == 0:
            st.rerun()  # switch to the completion screen, which does not poll
        st.subheader(f"{st.session_state.focus_mode} session running")
        st.metric("Time remaining", logic.clock(left or 0, show_seconds))
        if st.button("Stop session", key="stop_focus"):
            ui.finish_focus()
            ui.flash("info", "Session stopped. That's fine: you can start again whenever "
                             "you're ready.")
            st.rerun()

    countdown()


def _render_complete(settings):
    mode = st.session_state.focus_mode
    st.subheader(f"{mode} session complete")
    st.success("Time is up." + (" Well done. A break can help." if mode == "Focus"
                                else " Ready when you are."))
    _transition_card(settings, mode)
    c1, c2 = st.columns(2)
    if mode == "Focus":
        c1.button(f"Start {settings['break_minutes']}-minute break", key="next_break",
                  type="primary", on_click=_begin, args=("Break", settings["break_minutes"]),
                  use_container_width=True)
    else:
        c1.button(f"Start {settings['focus_minutes']}-minute focus", key="next_focus",
                  type="primary", on_click=_begin, args=("Focus", settings["focus_minutes"]),
                  use_container_width=True)
    c2.button("Finish", key="stop_focus", on_click=_finish, use_container_width=True)


def render():
    settings = db.get_settings()
    st.title("⏱️ Focus Space")
    state = logic.timer_state(st.session_state.focus_end, time.time())
    if state == "idle":
        _render_idle(settings)
    elif state == "running":
        _render_running(settings["show_seconds"])
    else:
        _render_complete(settings)
    with st.expander("How this timer works"):
        st.markdown(
            "- The countdown is based on the clock, so it stays accurate when you move to "
            "other pages in NeuroX and come back.\n"
            "- A running session is saved on this computer, so it survives a browser refresh "
            "and coming back later: the clock keeps counting while the app is closed, as long as "
            "NeuroX is started again.\n"
            "- It only counts down on screen while this app is open in your browser.\n"
            "- **There are no sounds and no system notifications.** When time is up you will "
            "see a message here and on Home, but only if the app is open and visible.")
