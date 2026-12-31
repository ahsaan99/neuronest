"""Daily routines: checklist for today, user-editable routine list, history."""
from datetime import date

import streamlit as st
import database as db
import ui


def _reset(day):
    db.reset_routines(day)
    ui.flash("success", "Today's checklist has been reset. Other days are unchanged.")


def _remove(template_id, title):
    db.remove_routine_template(template_id)
    ui.flash("success", f"“{title}” removed. Your saved history is kept.")


def _move(direction):
    def run(template_id):
        db.move_routine_template(template_id, direction)
    return run


def _restore():
    n = db.restore_default_routines()
    ui.flash("success", f"Restored {n} default routine(s)." if n
             else "All default routines are already on your list.")


def _manage():
    with st.expander("Add, rename, reorder or remove routine items"):
        with st.form("add_routine", clear_on_submit=True):
            new = st.text_input("New routine item")
            add = st.form_submit_button("Add routine")
        if add:
            if not new.strip():
                st.warning("Enter a name first.")
            else:
                ui.safe(db.add_routine_template, f"Added “{new.strip()}”.", new)
                st.rerun()
        for t in db.list_routine_templates():
            with st.form(f"rename_routine_{t['id']}"):
                c1, c2 = st.columns([4, 1])
                name = c1.text_input("Name", value=t["title"], key=f"rt_name_{t['id']}",
                                     label_visibility="collapsed")
                save = c2.form_submit_button("Save")
            if save:
                ui.safe(db.rename_routine_template, "Routine renamed.", t["id"], name)
                st.rerun()
            ui.move_buttons("rt", t["id"], _move(-1), _move(1), t["title"])
            st.button(f"Remove “{t['title']}”", key=f"rt_remove_{t['id']}",
                      on_click=_remove, args=(t["id"], t["title"]))
        st.button("Restore default routines", key="rt_restore", on_click=_restore)
        st.caption("Removing a routine hides it from today onward. Past completion "
                   "records are never deleted.")


def render():
    st.title("🔄 Everyday Routines")
    st.write("Your daily checklist is saved locally. Each date keeps its own record.")
    day = date.today().isoformat()
    routines = db.get_routines(day)
    done = sum(r["completed"] for r in routines)
    st.progress(done / len(routines) if routines else 0)
    st.caption(f"{done} of {len(routines)} complete")
    if not routines:
        st.info("You have no routine items yet. Add one below.")
    ui.routine_checklist(routines, day, "routines")
    st.button("Reset today's checklist", key="reset_routines", on_click=_reset, args=(day,))
    _manage()
    history = db.get_routine_history(7)
    if history:
        with st.expander("Last 7 days"):
            for d, n_done, total in history:
                st.write(f"{d}: {n_done} of {total} complete")
