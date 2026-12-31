"""Adaptive rescheduling: gentle, optional adjustments to the rest of the day.
Every change is a proposal the user approves one by one."""
from datetime import date, datetime, timedelta

import streamlit as st
import database as db
import views.reschedule as rs
import scheduler as sch
import ui

ACTION_LABEL = {"shift": "Move", "move_day": "Move to another day", "skip": "Skip for today",
                "needs_decision": "Needs your decision"}


def _clear():
    st.session_state.pop("rs_proposal", None)


def _keep():
    _clear()
    ui.flash("success", "Okay, your current schedule stays exactly as it is.")


def _propose(day, plan, settings, now_min, delay, skipped, overran):
    meta = {}
    for it in plan:
        if it["task_id"] is not None:
            t = db.get_task(it["task_id"])
            if t:
                meta[it["task_id"]] = {"priority": t["priority"], "is_flexible": t["is_flexible"],
                                       "deadline": t["deadline"]}
    prop = rs.propose_reschedule(
        plan, meta, now_min, sch.to_minutes(settings["day_end"]), settings["gap_minutes"], day,
        delay=delay, skipped_ids=skipped, overran=overran)
    st.session_state["rs_proposal"] = {"date": day, "plan": plan, **prop}


def _apply(day):
    prop = st.session_state["rs_proposal"]
    approved = [c for n, c in enumerate(prop["changes"])
                if st.session_state.get(f"rs_ok_{n}", True) and c["action"] != "needs_decision"]
    if not approved:
        _keep()
        return
    items, conflicts = rs.apply_changes(prop["plan"], approved)
    if conflicts:
        ui.flash("warning", "Those choices overlap, so nothing was changed: " + " ".join(conflicts)
                 + " Try approving a different set of changes.")
        return
    tomorrow = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    ui.safe(db.save_plan, None, day, items)
    for c in approved:
        if c["action"] == "move_day":
            db.update_task_schedule(c["task_id"], scheduled_date=tomorrow)
        elif c["action"] == "skip":
            db.update_task_schedule(c["task_id"], scheduled_date="")
    _clear()
    ui.flash("success", f"Applied {len(approved)} change(s). You can adjust again any time.")


def render():
    settings = db.get_settings()
    st.title("🔁 Adaptive Rescheduling")
    st.write("Running late, skipped something, or something took longer? That happens to "
             "everyone. Tell Neuronest what changed and it will propose a gentler plan for the "
             "rest of the day. You decide what to accept.")
    day = st.date_input("Day to adjust", value=date.today(), key="rs_date").isoformat()
    plan = db.get_plan(day)
    remaining = [i for i in plan if i["kind"] == "task" and i["status"] == "planned"]
    if not plan:
        st.info("There is no saved timetable for this day yet. Save one in the Smart Daily "
                "Planner first.")
        ui.nav_button("Open Smart Daily Planner", "Smart Planner", "rs_open_planner")
        return
    if not remaining:
        st.success("Nothing is left to adjust for this day.")
        return

    now = datetime.now()
    now_t = st.time_input("What time is it now?", value=now.replace(second=0, microsecond=0).time(),
                          key="rs_now")
    delay = st.number_input("Running late by (minutes)", 0, 240, 0, step=5, key="rs_delay")
    st.markdown("**Remaining tasks**")
    skipped, overran = [], {}
    for it in remaining:
        with st.container(border=True):
            st.markdown(f"**{sch.to_hhmm(it['start'])}** · {it['title']} "
                        f"({it['end'] - it['start']} min)")
            c1, c2 = st.columns(2)
            if c1.checkbox("Skip this for today", key=f"rs_skip_{it['task_id']}"):
                skipped.append(it["task_id"])
            extra = c2.number_input("Took longer by (minutes)", 0, 240, 0, step=5,
                                    key=f"rs_extra_{it['task_id']}")
            if extra:
                overran[it["task_id"]] = int(extra)
    if st.button("Show me options", key="rs_propose", type="primary"):
        _propose(day, plan, settings, sch.to_minutes(now_t.strftime("%H:%M")), int(delay),
                 skipped, overran)
        st.rerun()

    prop = st.session_state.get("rs_proposal")
    if prop and prop["date"] == day:
        st.subheader("Proposed changes")
        st.info(prop["message"])
        for note in prop["conflicts"]:
            st.warning(note)
        for n, c in enumerate(prop["changes"]):
            detail = f"**{ACTION_LABEL[c['action']]}:** {c['title']} · {c['note']}"
            if c["action"] == "needs_decision":
                st.write("• " + detail)
            else:
                st.checkbox(detail, value=True, key=f"rs_ok_{n}")
        b1, b2 = st.columns(2)
        if prop["changes"]:
            b1.button("Apply the changes I ticked", key="rs_apply", type="primary",
                      on_click=_apply, args=(day,))
        b2.button("Keep my current schedule", key="rs_keep", on_click=_keep)
