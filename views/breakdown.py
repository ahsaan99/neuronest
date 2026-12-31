"""Task Breakdown: turn a big task into small steps. Suggestions (template or optional
local AI) are drafts: you edit, reorder and approve them, and the original task is never
replaced."""
import itertools

import streamlit as st
import ai_service as ai
import database as db
import logic
import organize
import ui
from views import steps_widget

_uid = itertools.count(1)


# ------------------------------------------------------------- draft list
def _set_draft(task_id, steps, source):
    st.session_state["bd_draft"] = {
        "task_id": task_id, "source": source,
        "steps": [{"uid": next(_uid), "text": t} for t in steps]}


def _swap(uid, direction):
    steps = st.session_state["bd_draft"]["steps"]
    i = next(n for n, s in enumerate(steps) if s["uid"] == uid)
    j = i + direction
    if 0 <= j < len(steps):
        steps[i], steps[j] = steps[j], steps[i]


def _drop(uid):
    draft = st.session_state["bd_draft"]
    draft["steps"] = [s for s in draft["steps"] if s["uid"] != uid]


def _add_blank():
    st.session_state["bd_draft"]["steps"].append({"uid": next(_uid), "text": ""})


def _discard():
    st.session_state.pop("bd_draft", None)


def _draft_texts(draft):
    return [st.session_state.get(f"bd_draft_{s['uid']}", s["text"]).strip()
            for s in draft["steps"]]


def _save_draft():
    draft = st.session_state["bd_draft"]
    texts = [t for t in _draft_texts(draft) if t]
    if ui.safe(db.add_steps, f"{len(texts)} step(s) added to your task.", draft["task_id"], texts):
        st.session_state.pop("bd_draft", None)


def _suggest_template(task):
    _set_draft(task["id"], organize.offline_steps(task["title"]), "template")


def _suggest_ai(task, settings):
    cfg = ai.resolve_config(settings)
    try:
        steps = ai.suggest_steps(cfg, task["title"], task.get("description", ""))
    except ai.AIError as err:
        ui.flash("warning", f"{err} You can use the template or write steps yourself below.")
        return
    _set_draft(task["id"], steps, "ai")


def _render_draft(task):
    draft = st.session_state.get("bd_draft")
    if not draft or draft["task_id"] != task["id"]:
        return
    st.subheader("Suggested steps (draft)")
    st.info(("Written by your local AI model. " if draft["source"] == "ai" else
             "A generic starting template, not tailored to your task. ")
            + "Edit, reorder or remove anything. Nothing is saved until you press "
              "“Save these steps”. Your original task stays exactly as it is.")
    for n, s in enumerate(draft["steps"]):
        c1, c2, c3, c4 = st.columns([8, 1, 1, 1])
        c1.text_input(f"Step {n + 1}", value=s["text"], key=f"bd_draft_{s['uid']}")
        c2.button("↑", key=f"bd_up_{s['uid']}", on_click=_swap, args=(s["uid"], -1),
                  help=f"Move step {n + 1} up")
        c3.button("↓", key=f"bd_down_{s['uid']}", on_click=_swap, args=(s["uid"], 1),
                  help=f"Move step {n + 1} down")
        c4.button("✕", key=f"bd_drop_{s['uid']}", on_click=_drop, args=(s["uid"],),
                  help=f"Remove step {n + 1}")
    st.button("+ Add another step", key="bd_add_blank", on_click=_add_blank)
    b1, b2 = st.columns(2)
    b1.button("Save these steps", key="bd_save", type="primary", on_click=_save_draft)
    b2.button("Discard", key="bd_discard", on_click=_discard)


def render():
    settings = db.get_settings()
    st.title("🧩 Task Breakdown")
    st.write("Pick a task and split it into smaller steps. Suggestions are optional drafts "
             "that you can change.")
    pending = [t for t in db.get_tasks() if not t["completed"]]
    if not pending:
        st.info("You have no pending tasks. Add one in the Planner first.")
        ui.nav_button("Open Planner", "Planner", "bd_open_planner")
        return
    by_id = {t["id"]: t for t in pending}
    task_id = st.selectbox("Task", list(by_id), format_func=lambda i: by_id[i]["title"],
                           key="bd_task")
    task = by_id[task_id]
    if task.get("description"):
        st.caption(task["description"])

    st.subheader("Steps for this task")
    steps_widget.render_steps(task, editable=True)

    st.subheader("Get suggestions")
    c1, c2 = st.columns(2)
    c1.button("Suggest steps (offline template)", key="bd_template", on_click=_suggest_template,
              args=(task,), use_container_width=True)
    if settings["ai_enabled"]:
        if c2.button("Suggest steps with local AI", key="bd_ai", use_container_width=True):
            with st.spinner("Asking your local model..."):
                _suggest_ai(task, settings)
            st.rerun()
    else:
        c2.caption("Local AI is off. You can turn it on in AI Settings (optional).")
    _render_draft(task)

    with st.form("bd_manual", clear_on_submit=True):
        text = st.text_area("Or write your own steps (one per line)", height=100)
        add = st.form_submit_button("Add steps")
    if add:
        parsed = logic.split_steps(text)
        if not parsed:
            st.warning("Enter at least one step.")
        else:
            ui.safe(db.add_steps, f"{len(parsed)} step(s) added.", task["id"], parsed)
            st.rerun()
