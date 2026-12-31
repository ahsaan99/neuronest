"""Reflection: optional private journal stored only in the local SQLite file."""
import streamlit as st
import database as db
import ui

PROMPTS = [
    "No prompt (free writing)",
    "What went well today?",
    "What was hard, and what helped?",
    "What do I want to remember?",
    "What would make tomorrow easier?",
]


def _delete_one(reflection_id):
    db.delete_reflection(reflection_id)
    ui.flash("success", "Entry deleted.")


def _delete_all():
    n = db.delete_all_reflections()
    st.session_state.confirm_clear_reflections = False
    ui.flash("success", f"Deleted {n} reflection entr{'y' if n == 1 else 'ies'}.")


def render():
    st.title("✍️ My Reflection")
    st.write("A private space to write if you want to. Everything here is optional.")
    st.caption("Entries are saved only in your local database file. They are not sent "
               "to any AI service or anywhere else.")
    with st.form("reflection_form", clear_on_submit=True):
        prompt = st.selectbox("Prompt (optional)", PROMPTS)
        text = st.text_area("Your entry", height=160)
        submitted = st.form_submit_button("Save entry", type="primary")
    if submitted:
        if not text.strip():
            st.warning("Write something first, or leave this page without saving.")
        else:
            ui.safe(db.add_reflection, "Entry saved.", text,
                    "" if prompt == PROMPTS[0] else prompt)
            st.rerun()

    entries = db.get_reflections()
    st.subheader(f"Previous entries ({len(entries)})")
    if not entries:
        st.info("No entries yet.")
        return
    if not st.toggle("Show my entries on screen", key="reflection_show", value=False):
        st.caption("Entries are hidden until you choose to show them.")
        return
    for e in entries:
        with st.container(border=True):
            st.caption(e["created_at"].replace("T", " ")
                       + (f" · {e['prompt']}" if e["prompt"] else ""))
            st.write(e["content"])
            st.button("Delete this entry", key=f"refl_del_{e['id']}",
                      on_click=_delete_one, args=(e["id"],))
    st.divider()
    st.markdown("**Delete everything**")
    sure = st.checkbox("I understand this permanently deletes all my reflection entries",
                       key="confirm_clear_reflections")
    st.button("Delete all entries", key="refl_delete_all", disabled=not sure,
              on_click=_delete_all)
