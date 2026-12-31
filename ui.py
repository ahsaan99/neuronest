"""Shared navigation, session state and small UI helpers used by every view."""
from datetime import datetime, time as datetime_time

import streamlit as st
import database as db
import logic

HOME = "Dashboard"

# Single source of truth for navigation: (group, [(page, icon, sidebar label)]).
NAV_GROUPS = [
    ("Home", [("Dashboard", "🏠", "Home")]),
    ("Plan", [("Planner", "📋", "Planner"), ("Smart Planner", "📅", "Smart Planner"),
              ("Task Breakdown", "🧩", "Task Breakdown"), ("Reschedule", "🔁", "Reschedule"),
              ("Focus", "⏱️", "Focus"), ("Routines", "🔄", "Routines")]),
    ("Daily Support", [
                        ("Brain Dump", "💭", "Brain Dump"),
                        ("Reflection", "✍️", "Reflection"),
                        ("Social Support", "💬", "Social Support"),
                        ("Safety", "🛡️", "Safety"),
                        ("Food Safety", "🍎", "Food Safety"),
                        ]),
    ("Insights and Data", [("Insights", "📊", "Weekly Insights"), ("Backup", "💾", "Backup")]),
    ("Personalize", [("Settings", "⚙️", "Settings"), ("AI Settings", "🤖", "AI Settings")]),
]
PAGES = [page for _, items in NAV_GROUPS for page, _, _ in items]

# (key, label, target page or None = open the quick-add form)
QUICK_ACTIONS = [
    ("add_task", "➕ Add Task", None),
    ("start_focus", "⏱️ Start Focus", "Focus"),
    ("planner", "📋 My Planner", "Planner"),
    ("routines", "🔄 Daily Routines", "Routines"),
    ("brain_dump", "💭 Brain Dump", "Brain Dump"),
    ("reflection", "✍️ Reflection", "Reflection"),
    ("communication", "💬 Communication Help", "Social Support"),
    ("safety", "🛡️ Everyday Safety", "Safety"),
    ("settings", "⚙️ Settings", "Settings"),
]

# Optional dashboard cards: (key, label, target page). The user can hide any of them.
TOOL_CARDS = [
    ("smart_planner", "📅 Smart Daily Planner", "Smart Planner"),
    ("breakdown", "🧩 Task Breakdown", "Task Breakdown"),
    ("reschedule", "🔁 Adaptive Rescheduling", "Reschedule"),
    ("insights", "📊 Weekly Insights", "Insights"),
    ("backup", "💾 Backup and Restore", "Backup"),
    ("ai_settings", "🤖 AI Settings", "AI Settings"),
]

STATE_DEFAULTS = {
    "page": HOME,
    "focus_end": None,        # epoch seconds when the running session ends
    "focus_mode": "Focus",    # "Focus" or "Break"
    "show_quick_add": False,
    "edit_task_id": None,
    "checkin_skipped": False,
    "confirm_delete_task": None,
    "confirm_clear_reflections": False,
}


def init_state():
    for key, value in STATE_DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if st.session_state.page not in PAGES:
        st.session_state.page = HOME
    # After a browser refresh the session is new, but a running focus session is stored
    # in SQLite, so pick it up again.
    if st.session_state.focus_end is None:
        active = db.get_active_focus_session()
        if active:
            st.session_state.focus_end = active["end_at"]
            st.session_state.focus_mode = active["mode"]


def start_focus(mode, minutes):
    """Start a session: remembered in SQLite (survives refresh) and in session state."""
    import time
    db.start_focus_session(mode, minutes)
    st.session_state.focus_mode = mode
    st.session_state.focus_end = time.time() + int(minutes) * 60


def finish_focus():
    db.end_focus_session()
    st.session_state.focus_end = None


def go(page, edit_task_id=None):
    """Navigation callback: the only place the current page is changed."""
    st.session_state.page = page if page in PAGES else HOME
    st.session_state.edit_task_id = edit_task_id
    st.session_state.confirm_delete_task = None


def nav_button(label, page, key, **kwargs):
    return st.button(label, key=key, on_click=go, args=(page,),
                     use_container_width=True, **kwargs)


def home_button(page):
    st.button("← Back to Home", key=f"home_{page}", on_click=go, args=(HOME,))


def flash(kind, message):
    st.session_state["flash"] = (kind, message)


def show_flash():
    item = st.session_state.pop("flash", None)
    if item:
        kind, message = item
        getattr(st, kind)(message)


def safe(action, success=None, *args, **kwargs):
    """Run a database action; show validation problems as a warning, not a crash."""
    try:
        result = action(*args, **kwargs)
    except db.DuplicateError as err:
        flash("warning", str(err))
        return None
    except ValueError as err:
        flash("warning", str(err))
        return None
    if success:
        flash("success", success)
    return True if result is None else result


def render_sidebar():
    st.sidebar.title("🧠 NeuroX AI")
    st.sidebar.caption("Version 1.3 · Your day, your pace")
    current = st.session_state.page
    for group, items in NAV_GROUPS:
        if group != "Home":
            st.sidebar.markdown(f"**{group}**")
        for page, icon, label in items:
            active = page == current
            st.sidebar.button(
                f"{'▸ ' if active else ''}{icon} {label}",
                key=f"nav_{page}", on_click=go, args=(page,),
                type="primary" if active else "secondary",
                use_container_width=True,
                help="You are here" if active else None)
    st.sidebar.caption("You stay in control. Adjust your plan whenever you need.")


def apply_accessibility(settings):
    """Best-effort text size and reduced-motion CSS from saved preferences."""
    css = ""
    size = {"Large": "1.15rem", "Extra large": "1.3rem"}.get(settings["text_size"])
    if size:
        css += (f".stApp p, .stApp li, .stApp label, .stApp span, "
                f".stApp button, .stApp input, .stApp textarea {{ font-size: {size}; }}")
    if settings.get("high_contrast"):
        css += (".stApp { background: #ffffff; } .stApp, .stApp p, .stApp li, .stApp label, "
                ".stApp span, .stApp h1, .stApp h2, .stApp h3, .stApp div { color: #000000; } "
                "[data-testid='stSidebar'] { background: #eeeeee; } "
                ".stApp button { border: 2px solid #000000 !important; } "
                "[data-testid='stVerticalBlockBorderWrapper'] { border: 2px solid #000000 !important; }")
    if settings["reduce_motion"]:
        css += ("*, *::before, *::after { animation: none !important; "
                "transition: none !important; scroll-behavior: auto !important; }")
    if css:
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def render_reminders(tasks, settings):
    """In-app banners. They only appear while the app is open and being used."""
    items = logic.due_reminders(tasks, settings["reminder_style"])
    for task, minutes in items:
        if minutes < 0:
            msg = (f"“{task['title']}” was planned for {task['due_time']}. "
                   "Still want to do it? You can reschedule it in the Planner.")
        elif minutes == 0:
            msg = f"“{task['title']}” is planned for now ({task['due_time']})."
        else:
            msg = f"“{task['title']}” is planned for {task['due_time']} (in {minutes} min)."
        if settings["reminder_style"] == "Standard":
            st.warning("Reminder: " + msg)
        else:
            st.info("Heads up: " + msg)
    if items:
        st.caption("In-app reminder only. It shows while NeuroX is open and does not "
                   "send a system notification.")


def routine_checklist(routines, day, prefix):
    """Checkboxes whose state always comes from SQLite (never reset by reruns)."""
    def toggle(routine_id, key):
        db.set_routine(routine_id, st.session_state[key])

    for item in routines:
        key = f"{prefix}_routine_{item['id']}_{day}"
        st.session_state[key] = bool(item["completed"])
        st.checkbox(item["title"], key=key, on_change=toggle, args=(item["id"], key))


def task_line(task, step_counts=None):
    timing = f"{task['due_time']} · " if task["due_time"] else ""
    line = f"{timing}{task['priority']} priority"
    if step_counts and task["id"] in step_counts:
        done, total = step_counts[task["id"]]
        line += f" · {done}/{total} steps"
    return line


def parse_time(value, fallback=datetime_time(16, 0)):
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        return fallback


def card_visible(settings, key):
    return key not in settings.get("hidden_cards", [])


def move_buttons(prefix, item_id, on_up, on_down, label):
    """Accessible alternative to drag-and-drop: named up/down buttons."""
    c1, c2 = st.columns(2)
    c1.button("↑", key=f"{prefix}_up_{item_id}", on_click=on_up, args=(item_id,),
              help=f"Move up: {label}", use_container_width=True)
    c2.button("↓", key=f"{prefix}_down_{item_id}", on_click=on_down, args=(item_id,),
              help=f"Move down: {label}", use_container_width=True)
