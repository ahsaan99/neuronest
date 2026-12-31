"""Backup and restore (JSON). Restoring needs explicit confirmation and always saves a
safety copy of the current database first."""
import streamlit as st
import backup
import ui


def _snapshot():
    try:
        path = backup.snapshot_database("manual")
        ui.flash("success", f"A copy of your database was saved to: {path}")
    except (backup.BackupError, OSError) as err:
        ui.flash("warning", str(err))


def _cancel():
    for key in ("bk_payload", "bk_confirm"):
        st.session_state.pop(key, None)


def _do_restore():
    try:
        path = backup.restore(st.session_state["bk_payload"])
    except backup.BackupError as err:
        ui.flash("warning", str(err))
        return
    _cancel()
    ui.flash("success", f"Restore complete. Your previous data was saved first at: {path}")


def _read_upload(uploaded):
    try:
        data = backup.parse_backup(uploaded.getvalue())
    except backup.BackupError as err:
        st.session_state.pop("bk_payload", None)
        st.error(str(err))
        return
    result = backup.validate_backup(data)
    if not result.ok:
        st.session_state.pop("bk_payload", None)
        st.error("This backup cannot be used, and nothing was changed:")
        for e in result.errors[:8]:
            st.write(f"- {e}")
        return
    st.session_state["bk_payload"] = data


def _render_review(data):
    st.subheader("Check before restoring")
    st.warning("Restoring **replaces** the information listed below with the contents of the "
               "backup. Anything you added since the backup was made will be gone from the app, "
               "but a safety copy of your current data is saved first.")
    st.caption(f"Backup made: {data.get('exported_at', 'unknown date')}")
    for label, current, incoming, note in backup.describe_restore(data):
        if incoming is None:
            st.write(f"- {label}: {current} now, {note}")
        else:
            st.write(f"- {label}: {current} now → {incoming} from backup ({note})")
    sure = st.checkbox("I understand this will replace my current data with the backup",
                       key="bk_confirm")
    b1, b2 = st.columns(2)
    b1.button("Restore from this backup", key="bk_restore", type="primary",
              disabled=not sure, on_click=_do_restore)
    b2.button("Cancel", key="bk_cancel", on_click=_cancel)


def render():
    st.title("💾 Backup and Restore")
    st.write("Keep a copy of your NeuroX data on your own computer.")

    st.subheader("Create a backup")
    include = st.checkbox("Include my private reflection entries", value=False, key="bk_reflections",
                          help="Leave unticked to keep your journal out of the file.")
    data = backup.export_data(include_reflections=include)
    st.download_button("Download backup (JSON)", data=backup.to_json_bytes(data),
                       file_name=backup.default_filename(), mime="application/json",
                       key="bk_download")
    st.caption("The file is plain text and is **not encrypted**. Store it somewhere private. "
               "It includes tasks, steps, routines, timetables, settings and brain-dump items"
               + (" and your reflections." if include else "; reflections are left out."))
    st.button("Save a copy of the database file now", key="bk_snapshot", on_click=_snapshot,
              help=f"Saved in {backup.backup_dir()}")

    st.subheader("Restore from a backup")
    uploaded = st.file_uploader("Choose a NeuroX backup file (.json)", type=["json"],
                                key="bk_upload")
    if uploaded is not None:
        _read_upload(uploaded)
    payload = st.session_state.get("bk_payload")
    if payload:
        _render_review(payload)
