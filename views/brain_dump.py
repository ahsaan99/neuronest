"""Brain Dump: capture thoughts, optionally sort them into groups you review and approve."""
import itertools

import streamlit as st
import ai_service as ai
import database as db
import organize
import ui

_uid = itertools.count(1)
GROUP_HELP = {"Task": "Things to do (these become planner tasks)",
              "Reminder": "Things to remember", "Idea": "Ideas to keep",
              "Question": "Questions to answer", "Discuss with someone": "Things to talk about with someone"}


def _delete(thought_id):
    db.delete_thought(thought_id)
    ui.flash("success", "Thought deleted.")


def _to_task(thought_id):
    if db.thought_to_task(thought_id):
        ui.flash("success", "Added to your planner as a task.")


def _cap_delete(item_id):
    db.delete_captured_item(item_id)
    ui.flash("success", "Item deleted.")


def _cap_to_task(item_id):
    if db.captured_to_task(item_id):
        ui.flash("success", "Added to your planner as a task.")


# ------------------------------------------------------------- review draft
def _set_review(items, source, original):
    st.session_state["bd_review"] = {
        "source": source, "original": original,
        "items": [{"uid": next(_uid), **i} for i in items]}


def _remove(uid):
    rev = st.session_state["bd_review"]
    rev["items"] = [i for i in rev["items"] if i["uid"] != uid]


def _cancel():
    st.session_state.pop("bd_review", None)


def _approve():
    rev = st.session_state["bd_review"]
    entries = []
    for i in rev["items"]:
        if st.session_state.get(f"bdr_inc_{i['uid']}", True):
            entries.append((st.session_state.get(f"bdr_cat_{i['uid']}", i["category"]),
                            st.session_state.get(f"bdr_txt_{i['uid']}", i["text"])))
    entries = [(c, t.strip()) for c, t in entries if t.strip()]
    n_tasks = sum(1 for c, _ in entries if c == "Task")
    if ui.safe(db.add_captured_items, f"Saved {len(entries)} item(s); {n_tasks} added as tasks.",
               entries):
        st.session_state.pop("bd_review", None)


def _ai_sort():
    rev = st.session_state["bd_review"]
    try:
        items = ai.organize_thoughts(ai.resolve_config(db.get_settings()), rev["original"])
    except ai.AIError as err:
        ui.flash("warning", f"{err} The offline sorting is still shown below.")
        return
    _set_review(items, "ai", rev["original"])


def _render_review(settings):
    rev = st.session_state.get("bd_review")
    if not rev:
        return
    st.subheader("Review before saving")
    st.info(("Sorted by your local AI model. " if rev["source"] == "ai" else
             "Sorted with simple word rules, so it can be wrong. ")
            + "Untick anything you do not want, edit the text, or change the group. "
              "Nothing is saved until you press “Save approved items”. Only items in the "
              "Task group become tasks.")
    if not rev["items"]:
        st.write("Nothing left to review.")
    for i in rev["items"]:
        c1, c2, c3, c4 = st.columns([1, 5, 3, 1])
        c1.checkbox("Keep", value=True, key=f"bdr_inc_{i['uid']}")
        c2.text_input("Text", value=i["text"], key=f"bdr_txt_{i['uid']}",
                      label_visibility="collapsed")
        c3.selectbox("Group", db.CAPTURE_CATEGORIES, index=db.CAPTURE_CATEGORIES.index(i["category"]),
                     key=f"bdr_cat_{i['uid']}", label_visibility="collapsed")
        c4.button("✕", key=f"bdr_rm_{i['uid']}", on_click=_remove, args=(i["uid"],),
                  help="Remove this item")
    b1, b2, b3 = st.columns(3)
    b1.button("Save approved items", key="bdr_save", type="primary", on_click=_approve,
              disabled=not rev["items"])
    b2.button("Cancel", key="bdr_cancel", on_click=_cancel)
    if settings["ai_enabled"]:
        b3.button("Re-sort with local AI", key="bdr_ai", on_click=_ai_sort)


def render():
    settings = db.get_settings()
    st.title("💭 Brain Dump")
    st.write("Get thoughts out of your head. Write one or many, one per line. Save them as they "
             "are, or ask NeuroX to sort them into groups you can review.")
    with st.form("brain_dump_form", clear_on_submit=True):
        text = st.text_area("What's on your mind?", height=140)
        c1, c2 = st.columns(2)
        submitted = c1.form_submit_button("Save thought", type="primary")
        organise = c2.form_submit_button("Organize into groups")
    if submitted:
        if text.strip():
            ui.safe(db.add_thought, "Thought saved.", text)
            st.rerun()
        else:
            st.warning("Write something first.")
    elif organise:
        items = organize.organize_offline(text)
        if not items:
            st.warning("Write something first.")
        else:
            _set_review(items, "template", text)
            st.rerun()
    _render_review(settings)

    captured = db.get_captured_items()
    if captured:
        st.subheader("Sorted items")
        for cat in db.CAPTURE_CATEGORIES:
            group = [c for c in captured if c["category"] == cat]
            if not group:
                continue
            with st.expander(f"{cat} ({len(group)}) · {GROUP_HELP[cat]}"):
                for c in group:
                    st.write(c["content"])
                    b1, b2 = st.columns(2)
                    b1.button("Turn into task", key=f"cap_task_{c['id']}", on_click=_cap_to_task,
                              args=(c["id"],))
                    b2.button("Delete", key=f"cap_del_{c['id']}", on_click=_cap_delete,
                              args=(c["id"],))

    thoughts = db.get_thoughts()
    st.subheader(f"Saved thoughts ({len(thoughts)})")
    if not thoughts:
        st.info("Nothing here yet. Anything you save will appear in this list.")
    for t in thoughts:
        with st.container(border=True):
            st.write(t["content"])
            st.caption(f"Saved {t['created_at'].replace('T', ' ')}")
            c1, c2 = st.columns(2)
            c1.button("Turn into task", key=f"thought_task_{t['id']}", on_click=_to_task,
                      args=(t["id"],), use_container_width=True)
            c2.button("Delete", key=f"thought_del_{t['id']}", on_click=_delete,
                      args=(t["id"],), use_container_width=True)
    st.caption("Everything here is stored only in your local database file.")
