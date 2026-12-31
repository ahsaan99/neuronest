"""Everyday safety: customisable checklist and general guidance."""
import streamlit as st
import database as db
import ui


def _remove(item_id):
    db.delete_safety_item(item_id)
    ui.flash("success", "Item removed.")


def _tick(item_id, key):
    db.set_safety_check(item_id, st.session_state[key])


def _move(direction):
    def run(item_id):
        db.move_safety_item(item_id, direction)
    return run


def _restore():
    n = db.restore_default_safety_items()
    ui.flash("success", f"Restored {n} default item(s)." if n
             else "All default items are already on your list.")


def _manage(items):
    with st.expander("Customise my checklist"):
        with st.form("add_safety", clear_on_submit=True):
            new = st.text_input("New checklist item")
            add = st.form_submit_button("Add item")
        if add:
            if not new.strip():
                st.warning("Enter an item first.")
            else:
                ui.safe(db.add_safety_item, "Item added.", new)
                st.rerun()
        for item in items:
            with st.form(f"rename_safety_{item['id']}"):
                c1, c2 = st.columns([4, 1])
                name = c1.text_input("Item", value=item["title"], key=f"sf_name_{item['id']}",
                                     label_visibility="collapsed")
                save = c2.form_submit_button("Save")
            if save:
                ui.safe(db.rename_safety_item, "Item updated.", item["id"], name)
                st.rerun()
            ui.move_buttons("sf", item["id"], _move(-1), _move(1), item["title"])
            st.button(f"Remove “{item['title']}”", key=f"sf_remove_{item['id']}",
                      on_click=_remove, args=(item["id"],))
        st.button("Restore default items", key="sf_restore", on_click=_restore)


def render():
    settings = db.get_settings()
    st.title("🛡️ Everyday Safety")
    st.write("Use this checklist to prepare for your day. You can change the items.")
    items = db.get_safety_items()
    if not items:
        st.info("Your checklist is empty. Add items under “Customise my checklist”.")
    ticked = db.get_safety_checks()
    for item in items:
        key = f"safety_{item['id']}"
        st.session_state[key] = item["id"] in ticked
        st.checkbox(item["title"], key=key, on_change=_tick, args=(item["id"], key))
    st.caption("Ticks are saved for today and start fresh each day. The list itself is saved too.")
    _manage(items)

    st.subheader("If you feel unsafe")
    number = settings["emergency_number"]
    contact = settings["trusted_contact"]
    st.write(f"Your saved emergency number: **{number}**" if number else
             "Emergency numbers depend on where you are. You can save your local number "
             "in Settings so it is easy to find.")
    if contact:
        st.write(f"Your trusted contact: **{contact}**")
    st.warning("If you are in immediate danger, move to a safer place and contact your local "
               "emergency services or a trusted adult. **Neuronest cannot call or alert "
               "anyone for you.**")
