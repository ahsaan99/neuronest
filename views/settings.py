"""Settings: preferences saved locally in SQLite."""
import streamlit as st
import database as db
import logic
import ui
import communication as comm
from datetime import time as dtime
from scheduler import to_minutes, to_hhmm


def render():
    s = db.get_settings()
    st.title("⚙️ Settings")
    st.write("Preferences are saved on this computer in your local database.")
    with st.form("settings_form"):
        st.subheader("Planning")
        style = st.selectbox("Planning style", db.SETTINGS_SCHEMA["planning_style"][1],
                             index=db.SETTINGS_SCHEMA["planning_style"][1].index(s["planning_style"]))
        st.caption(logic.PLANNING_STYLE_HELP[s["planning_style"]] + " (shown for the saved choice)")
        st.subheader("Reminders")
        reminders = db.SETTINGS_SCHEMA["reminder_style"][1]
        reminder = st.selectbox("In-app reminders", reminders, index=reminders.index(s["reminder_style"]))
        st.caption("Reminders are banners inside NeuroX, shown on Home and the Planner "
                   "when a task's time is near. They appear only while the app is open. "
                   "They are **not** operating-system notifications and cannot alert you "
                   "when the app is closed.")
        st.subheader("Accessibility")
        sizes = db.SETTINGS_SCHEMA["text_size"][1]
        text_size = st.selectbox("Text size", sizes, index=sizes.index(s["text_size"]))
        motion = st.checkbox("Reduce motion and animations", value=s["reduce_motion"])
        contrast = st.checkbox("High contrast colours", value=s["high_contrast"])
        seconds = st.checkbox("Show seconds on the focus timer", value=s["show_seconds"],
                              help="Turn off to see whole minutes only.")
        st.caption("Text size is a best-effort setting. Your browser's zoom (Ctrl and +) "
                   "also works everywhere.")
        st.subheader("Communication")
        tone = st.selectbox("Preferred communication style", comm.TONES,
                            index=comm.TONES.index(s["comm_tone"]),
                            help="Used as the starting style in Social Support.")
        st.subheader("Day planning (Smart Planner)")
        d1, d2 = st.columns(2)
        day_start = d1.time_input("Day starts", value=ui.parse_time(s["day_start"], dtime(9, 0)))
        day_end = d2.time_input("Day ends", value=ui.parse_time(s["day_end"], dtime(18, 0)))
        gap = st.number_input("Minutes between tasks", 0, 30, s["gap_minutes"])
        has_break = st.checkbox("Include a fixed break in my timetable",
                                value=bool(s["fixed_break_start"]))
        b1, b2 = st.columns(2)
        break_start = b1.time_input("Fixed break starts",
                                    value=ui.parse_time(s["fixed_break_start"], dtime(12, 30)))
        break_len = b2.number_input("Fixed break length (minutes)", 5, 120, s["fixed_break_minutes"])
        st.subheader("Home dashboard")
        labels = db.DASHBOARD_CARDS
        shown = st.multiselect("Cards to show on Home",
                               list(labels), default=[k for k in labels if k not in s["hidden_cards"]],
                               format_func=lambda k: labels[k])
        st.subheader("Focus defaults")
        f1, f2 = st.columns(2)
        focus_min = f1.number_input("Focus minutes", 1, 180, s["focus_minutes"])
        break_min = f2.number_input("Break minutes", 1, 60, s["break_minutes"])
        st.subheader("Safety information")
        number = st.text_input("My local emergency number (optional)", value=s["emergency_number"])
        contact = st.text_input("My trusted contact, name only (optional)",
                                value=s["trusted_contact"])
        st.caption("Shown on the Safety page for your own reference. NeuroX never "
                   "calls or messages anyone.")
        saved = st.form_submit_button("Save settings", type="primary")
    if saved:
        if to_minutes(day_end.strftime("%H:%M")) <= to_minutes(day_start.strftime("%H:%M")):
            ui.flash("warning", "Your day must end after it starts. Nothing was saved.")
            st.rerun()
        try:
            for name, value in [("planning_style", style), ("reminder_style", reminder),
                                ("text_size", text_size), ("reduce_motion", motion),
                                ("focus_minutes", focus_min), ("break_minutes", break_min),
                                ("emergency_number", number), ("trusted_contact", contact),
                                ("comm_tone", tone), ("high_contrast", contrast),
                                ("show_seconds", seconds), ("gap_minutes", gap),
                                ("day_start", day_start.strftime("%H:%M")),
                                ("day_end", day_end.strftime("%H:%M")),
                                ("fixed_break_start", break_start.strftime("%H:%M") if has_break else ""),
                                ("fixed_break_minutes", break_len),
                                ("hidden_cards", [k for k in labels if k not in shown])]:
                db.set_setting(name, value)
            ui.flash("success", "Settings saved.")
        except ValueError as err:
            ui.flash("warning", str(err))
        st.rerun()
    ui.nav_button("🤖 Optional local AI settings", "AI Settings", "settings_open_ai")
    ui.nav_button("💾 Backup and restore", "Backup", "settings_open_backup")
    st.subheader("Local data")
    st.write("Tasks, routines, thoughts, reflections and settings are stored in:")
    st.code("data/NeuroX.db")
    st.caption("Back it up before deleting or replacing it. Do not share it if it contains "
               "personal information.")
