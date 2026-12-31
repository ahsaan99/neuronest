"""Weekly insights: your own recent activity, shown kindly and simply."""
import pandas as pd
import streamlit as st
import views.insights as ins


def _chart(title, series, caption=None):
    st.markdown(f"**{title}**")
    frame = pd.DataFrame({"count": list(series.values())},
                         index=[d[5:] for d in series])  # MM-DD labels
    st.bar_chart(frame, height=200)
    if caption:
        st.caption(caption)


def render():
    st.title("📊 Weekly Insights")
    st.write("A look at your own last seven days. These numbers are only for you: there is no "
             "score, no ranking and no comparison with anyone else.")
    data = ins.gather()
    for line in data["messages"]:
        st.write("• " + line)

    _chart("Tasks completed each day", data["completed_per_day"],
           "Tasks completed before version 1.3 have no completion date, so "
           f"{data['undated_completed']} earlier task(s) are not shown here."
           if data["undated_completed"] else None)
    _chart("Focus sessions finished each day", data["focus_per_day"])
    pct = {d: (p if p is not None else 0) for d, p in data["routine_percent"].items()}
    _chart("Routine items ticked each day (percent)", pct,
           "Days with no routine record show as 0.")

    if data["routine_stats"]:
        st.markdown("**Routine patterns (days ticked in the last 7)**")
        for title, done, total in data["routine_stats"]:
            st.write(f"- {title}: {done} of {total} recorded day(s)")

    st.markdown("**Carried forward**")
    if data["carried"]:
        st.write("These tasks were planned for an earlier day and are still on your list. "
                 "Moving things is a normal part of planning.")
        for t in data["carried"]:
            st.write(f"- {t['title']} (planned for {t['scheduled_date']})")
    else:
        st.write("No tasks are waiting from earlier days.")
    if data["skipped_count"]:
        st.caption(f"{data['skipped_count']} timetable item(s) were skipped or moved this week. "
                   "That is okay.")
    st.caption("This page only counts what you record in Neuronest. It does not measure "
               "your health and it cannot tell you anything medical.")
