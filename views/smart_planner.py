"""Smart Daily Planner: pick a date, set durations, get a suggested timetable, edit it,
then save it. Scheduling is deterministic (scheduler.py); AI is never involved here."""
from datetime import date, datetime, time as dtime, timedelta

import streamlit as st
import database as db
import scheduler as sch
import ui

STATUS_LABEL = {"planned": "", "done": " · ✓ done", "skipped": " · skipped (still on your list)",
                "moved": " · moved to another day"}


# ------------------------------------------------------------- row editing
def _save_row(task_id):
    ss = st.session_state
    has_time = ss.get(f"sp_hastime_{task_id}", False)
    time_val = ss.get(f"sp_time_{task_id}", dtime(9, 0))
    try:
        db.update_task_schedule(
            task_id, duration_minutes=ss[f"sp_dur_{task_id}"],
            is_flexible=ss[f"sp_flex_{task_id}"], priority=ss[f"sp_prio_{task_id}"],
            due_time=time_val.strftime("%H:%M") if has_time else "")
    except ValueError as err:
        ui.flash("warning", str(err))


def _render_candidate(task, default_include):
    tid = task["id"]
    with st.container(border=True):
        st.checkbox(task["title"], value=default_include, key=f"sp_inc_{tid}")
        c1, c2, c3, c4 = st.columns(4)
        c1.number_input("Minutes", 5, 480, sch.task_minutes(task), step=5, key=f"sp_dur_{tid}",
                        on_change=_save_row, args=(tid,))
        c2.selectbox("Priority", db.PRIORITIES, index=db.PRIORITIES.index(task["priority"])
                     if task["priority"] in db.PRIORITIES else 1, key=f"sp_prio_{tid}",
                     on_change=_save_row, args=(tid,))
        c3.checkbox("Flexible", value=bool(task["is_flexible"]), key=f"sp_flex_{tid}",
                    help="Flexible tasks can be moved to another time or day if the day is full.",
                    on_change=_save_row, args=(tid,))
        with c4:
            st.checkbox("Preferred start", value=bool(task["due_time"]), key=f"sp_hastime_{tid}",
                        on_change=_save_row, args=(tid,))
            st.time_input("Start time", value=ui.parse_time(task["due_time"], dtime(9, 0)),
                          key=f"sp_time_{tid}", label_visibility="collapsed",
                          disabled=not st.session_state.get(f"sp_hastime_{tid}",
                                                            bool(task["due_time"])),
                          on_change=_save_row, args=(tid,))


# --------------------------------------------------------------- drafting
def _generate(day, settings, tasks, day_start, day_end, gap, breaks):
    try:
        res = sch.generate_schedule(tasks, day_start, day_end, gap, breaks)
    except ValueError as err:
        ui.flash("warning", str(err))
        return
    st.session_state["sp_draft"] = {
        "date": day, "items": res.items, "conflicts": res.conflicts,
        "suggestions": res.suggestions, "summary": res.summary,
        "unscheduled": [{"id": t["id"], "title": t["title"], "flexible": sch.is_flexible(t)}
                        for t in res.unscheduled],
        "day_start": day_start, "day_end": day_end, "gap": gap}


def _draft_move(task_id):
    draft = st.session_state["sp_draft"]
    new = st.session_state[f"sp_move_{task_id}"]
    idx = next(i for i, it in enumerate(draft["items"]) if it["task_id"] == task_id)
    draft["items"] = sch.move_item(draft["items"], idx, new)


def _draft_skip(task_id):
    for it in st.session_state["sp_draft"]["items"]:
        if it["task_id"] == task_id:
            it["status"] = "skipped"


def _draft_restore(task_id):
    for it in st.session_state["sp_draft"]["items"]:
        if it["task_id"] == task_id:
            it["status"] = "planned"


def _discard():
    st.session_state.pop("sp_draft", None)


def _save_draft(day):
    draft = st.session_state["sp_draft"]
    active = [i for i in draft["items"] if i["status"] != "skipped"]
    notes = sch.find_conflicts(active)
    if notes:
        ui.flash("warning", "Some items overlap, so the timetable was not saved: " + " ".join(notes))
        return
    ui.safe(db.save_plan, "Timetable saved. Your tasks themselves were not changed.",
            day, draft["items"])
    st.session_state.pop("sp_draft", None)


def _move_to_next_day(task_id, title, day):
    nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    db.update_task_schedule(task_id, scheduled_date=nxt)
    draft = st.session_state.get("sp_draft")
    if draft:
        draft["unscheduled"] = [u for u in draft["unscheduled"] if u["id"] != task_id]
    ui.flash("success", f"“{title}” moved to {nxt}.")


def _render_draft(day, draft):
    st.subheader("Suggested timetable (draft)")
    st.info("This is only a suggestion. Edit it however you like. Nothing is saved until you "
            "press “Save timetable”.")
    st.write(draft["summary"])
    for note in draft["conflicts"]:
        st.warning(note)
    active = [i for i in draft["items"] if i["status"] != "skipped"]
    items = draft["items"]
    for n, it in enumerate(items):
        with st.container(border=True):
            span = f"{sch.to_hhmm(it['start'])}–{sch.to_hhmm(it['end'])}"
            if it["kind"] == "break":
                st.markdown(f"☕ **{span}** · {it['title']}")
                continue
            skipped = it["status"] == "skipped"
            st.markdown(f"**{span}** · {it['title']}" + (" · *skipped for now*" if skipped else ""))
            c1, c2 = st.columns(2)
            if skipped:
                c1.button("Put it back", key=f"sp_back_{it['task_id']}",
                          on_click=_draft_restore, args=(it["task_id"],))
                continue
            options = sch.available_starts(items, n, draft["day_start"], draft["day_end"],
                                           draft["gap"])
            c1.selectbox("Move to another time", options, index=options.index(it["start"]),
                         format_func=sch.to_hhmm, key=f"sp_move_{it['task_id']}",
                         on_change=_draft_move, args=(it["task_id"],))
            c2.button("Skip for today", key=f"sp_skip_{it['task_id']}",
                      on_click=_draft_skip, args=(it["task_id"],),
                      help="Skipping is fine. The task stays on your list.")
    notes = sch.find_conflicts(active)
    for note in notes:
        st.warning("Overlap: " + note)
    if draft["unscheduled"]:
        st.markdown("**Not placed today**")
        for u in draft["unscheduled"]:
            c1, c2 = st.columns([3, 2])
            c1.write(f"• {u['title']}")
            if u["flexible"]:
                c2.button("Move to tomorrow", key=f"sp_next_{u['id']}",
                          on_click=_move_to_next_day, args=(u["id"], u["title"], day))
        if draft["suggestions"]:
            st.markdown("**Options (your choice)**")
            for text in draft["suggestions"]:
                st.write(f"- {text}")
    b1, b2 = st.columns(2)
    b1.button("Save timetable", key="sp_save", type="primary", on_click=_save_draft,
              args=(day,), disabled=not active and not draft["items"])
    b2.button("Discard draft", key="sp_discard", on_click=_discard)


# -------------------------------------------------------- saved timetable
def _mark(item_id, status, title):
    db.set_plan_item_status(item_id, status)
    ui.flash("success", f"“{title}” marked as done. Nice." if status == "done" else
             f"“{title}” skipped. That is completely fine. It stays on your list.")


def _render_saved(day, plan):
    st.subheader("Saved timetable")
    for it in plan:
        with st.container(border=True):
            icon = "☕" if it["kind"] == "break" else "•"
            st.markdown(f"{icon} **{sch.to_hhmm(it['start'])}–{sch.to_hhmm(it['end'])}** · "
                        f"{it['title']}{STATUS_LABEL.get(it['status'], '')}")
            if it["kind"] == "task" and it["status"] == "planned":
                b1, b2 = st.columns(2)
                b1.button("✓ Done", key=f"sp_done_{it['id']}", on_click=_mark,
                          args=(it["id"], "done", it["title"]))
                b2.button("Skip for today", key=f"sp_sskip_{it['id']}", on_click=_mark,
                          args=(it["id"], "skipped", it["title"]))
    ui.nav_button("🔁 My day changed: adjust the rest of today", "Reschedule", "sp_to_reschedule")


# ------------------------------------------------------------------- page
def render():
    settings = db.get_settings()
    st.title("📅 Smart Daily Planner")
    st.write("Choose a day, check your tasks, and get a suggested timetable you can change. "
             "It never overwrites your tasks, and anything that does not fit is explained "
             "instead of squeezed in.")
    chosen = st.date_input("Date", value=date.today(), key="sp_date")
    day = chosen.isoformat()

    st.subheader("Your day")
    c1, c2, c3 = st.columns(3)
    start_t = c1.time_input("Day starts", value=ui.parse_time(settings["day_start"], dtime(9, 0)),
                            key="sp_day_start")
    end_t = c2.time_input("Day ends", value=ui.parse_time(settings["day_end"], dtime(18, 0)),
                          key="sp_day_end")
    gap = c3.number_input("Minutes between tasks", 0, 30, settings["gap_minutes"], key="sp_gap")
    b1, b2 = st.columns(2)
    use_break = b1.checkbox("Include a fixed break", value=bool(settings["fixed_break_start"]),
                            key="sp_use_break")
    break_t = b1.time_input("Break starts", value=ui.parse_time(settings["fixed_break_start"],
                                                               dtime(12, 30)), key="sp_break_start")
    break_len = b2.number_input("Break length (minutes)", 5, 120, settings["fixed_break_minutes"],
                                key="sp_break_len")

    cands = db.get_planning_candidates(day)
    st.subheader("Tasks for this day")
    groups = [("scheduled", "Scheduled for this day", True),
              ("carried", "Carried forward from earlier days", True),
              ("unassigned", "Not assigned to a day yet", False)]
    if not any(cands[k] for k, _, _ in groups):
        st.info("You have no pending tasks. Add some in the Planner and they will appear here.")
    for key, label, default in groups:
        if cands[key]:
            st.markdown(f"**{label}**")
            for task in cands[key]:
                _render_candidate(task, default)
    defaults = {k: d for k, _, d in groups}
    chosen_ids = [t["id"] for k, _, _ in groups for t in cands[k]
                  if st.session_state.get(f"sp_inc_{t['id']}", defaults[k])]
    if st.button("Suggest a timetable", key="sp_generate", type="primary"):
        fresh = {t["id"]: t for t in db.get_tasks()}
        tasks = [fresh[i] for i in chosen_ids if i in fresh]
        breaks = [(sch.to_minutes(break_t.strftime("%H:%M")), int(break_len), "Break")] \
            if use_break else []
        _generate(day, settings, tasks, sch.to_minutes(start_t.strftime("%H:%M")),
                  sch.to_minutes(end_t.strftime("%H:%M")), int(gap), breaks)
        st.rerun()

    draft = st.session_state.get("sp_draft")
    if draft and draft["date"] == day:
        _render_draft(day, draft)
    plan = db.get_plan(day)
    if plan:
        _render_saved(day, plan)

