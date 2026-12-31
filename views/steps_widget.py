"""Task steps: tick, reorder (up/down), rename and remove. Shared by Planner and Breakdown."""
import streamlit as st
import database as db


def _toggle(step_id, key):
    db.set_step_completed(step_id, st.session_state[key])


def _delete(step_id):
    db.delete_step(step_id)


def _up(step_id):
    db.move_step(step_id, -1)


def _down(step_id):
    db.move_step(step_id, 1)


def _rename(step_id, key):
    text = st.session_state[key].strip()
    if text:
        db.update_step_title(step_id, text)


def render_steps(task, editable=False):
    """Draw a task's saved steps. Returns the list of steps."""
    steps = db.get_steps(task["id"])
    if not steps:
        st.caption("No steps yet.")
    for step in steps:
        key = f"step_{step['id']}"
        st.session_state[key] = bool(step["completed"])
        c1, c2, c3, c4 = st.columns([8, 1, 1, 1])
        if editable:
            tkey = f"step_title_{step['id']}"
            c1.text_input("Step", value=step["title"], key=tkey, label_visibility="collapsed",
                          on_change=_rename, args=(step["id"], tkey))
            c1.checkbox("Done", key=key, on_change=_toggle, args=(step["id"], key))
        else:
            c1.checkbox(step["title"], key=key, on_change=_toggle, args=(step["id"], key))
        c2.button("↑", key=f"step_up_{step['id']}", on_click=_up, args=(step["id"],),
                  help=f"Move up: {step['title']}")
        c3.button("↓", key=f"step_down_{step['id']}", on_click=_down, args=(step["id"],),
                  help=f"Move down: {step['title']}")
        c4.button("✕", key=f"step_del_{step['id']}", on_click=_delete, args=(step["id"],),
                  help=f"Remove: {step['title']}")
    return steps
