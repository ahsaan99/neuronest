"""NeuroX AI 1.3 - 1.3: intelligent personalisation and adaptive planning.

main.py only sets up the app, draws the sidebar and routes to a view module.
"""
import streamlit as st

st.set_page_config(page_title="NeuroX AI 1.3", page_icon="🧠", layout="wide")

import database as db  # noqa: E402
import ui  # noqa: E402
from views import (
    ai_settings,
    backup_view,
    brain_dump,
    breakdown,
    dashboard,
    focus,
    insights,
    planner,
    reflection,
    reschedule,
    routines,
    safety,
    settings,
    smart_planner,
    social,
    food_safety_view,
    
)



db.init_db()
ui.init_state()

PAGE_RENDERERS = {
    "Dashboard": dashboard.render,
    "Planner": planner.render,
    "Focus": focus.render,
    "Routines": routines.render,
    "Brain Dump": brain_dump.render,
    "Reflection": reflection.render,
    "Social Support": social.render,
    "Safety": safety.render,
    "Food Safety": food_safety_view.render,
    
    "Settings": settings.render,
    "Smart Planner": smart_planner.render,
    "Task Breakdown": breakdown.render,
    "Reschedule": reschedule.render,
    "Insights": insights.render,
    "Backup": backup_view.render,
    "AI Settings": ai_settings.render,
}
assert set(PAGE_RENDERERS) == set(ui.PAGES), "Navigation and renderers are out of sync"

ui.render_sidebar()
ui.apply_accessibility(db.get_settings())
page = st.session_state.page
if page != ui.HOME:
    ui.home_button(page)
ui.show_flash()
PAGE_RENDERERS[page]()

st.divider()
st.caption("NeuroX AI 1.3 · Student-centred support · Prototype")