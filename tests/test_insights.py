from datetime import date, timedelta

import views.insights as ins

TODAY = date(2026, 3, 15)
D = lambda n: (TODAY - timedelta(days=n)).isoformat()


def compute(**kw):
    args = dict(completed_dates=[], focus=[], routine_history=[], routine_stats=[],
                carried_tasks=[], skipped_count=0)
    args.update(kw)
    return ins.compute_insights(TODAY, **args)


def test_week_dates_are_seven_days_ending_today():
    days = ins.week_dates(TODAY)
    assert len(days) == 7 and days[-1] == TODAY.isoformat() and days[0] == D(6)


def test_completed_counts_by_day_and_previous_week():
    data = compute(completed_dates=[D(0), D(0), D(3), D(6), D(7), D(9), D(13), D(20)])
    assert data["completed_per_day"][D(0)] == 2 and data["completed_per_day"][D(3)] == 1
    assert data["completed_total"] == 4            # D0 x2, D3, D6
    assert data["previous_total"] == 3             # D7, D9, D13; D20 is outside both weeks
    assert "4 task(s)" in data["messages"][0] and "3 in the 7 days before" in data["messages"][0]


def test_focus_counts_and_minutes_only_within_the_week():
    data = compute(focus=[(D(0), 25), (D(0), 25), (D(2), 10), (D(30), 99)])
    assert data["focus_total"] == 3 and data["focus_minutes"] == 60
    assert data["focus_per_day"][D(0)] == 2


def test_routine_percentages_and_recorded_days():
    data = compute(routine_history=[(D(0), 3, 5), (D(1), 0, 5), (D(2), 5, 5), (D(40), 5, 5)],
                   routine_stats=[("Get ready", 2, 3)])
    assert data["routine_percent"][D(0)] == 60 and data["routine_percent"][D(1)] == 0
    assert data["routine_percent"][D(2)] == 100 and data["routine_percent"][D(3)] is None
    assert any("2 of 3 recorded day" in m for m in data["messages"])
    assert data["routine_stats"] == [("Get ready", 2, 3)]


def test_empty_week_is_calm_not_negative():
    data = compute()
    assert data["completed_total"] == 0
    assert "That is fine" in data["messages"][0]


def test_carried_forward_message_is_reassuring():
    data = compute(carried_tasks=[{"title": "x"}], skipped_count=2)
    text = " ".join(data["messages"]).lower()
    assert "normal" in text
    for bad in ["fail", "missed", "behind", "lazy", "worse", "rank", "compared with others"]:
        assert bad not in text


def test_gather_reads_real_database(temp_db):
    a = temp_db.add_task("A"); b = temp_db.add_task("B"); temp_db.add_task("C")
    temp_db.set_task_completed(a, True); temp_db.set_task_completed(b, True)
    temp_db.set_routine(temp_db.get_routines()[0]["id"], True)
    c_id = [t for t in temp_db.get_tasks() if t["title"] == "C"][0]["id"]
    temp_db.update_task_schedule(c_id, scheduled_date="2020-01-01")
    data = ins.gather()
    assert data["completed_total"] == 2
    assert data["routine_percent"][date.today().isoformat()] == 20
    assert len(data["carried"]) == 1
    # a task completed before 1.3 has no date: counted separately, not guessed
    with temp_db.connect() as c:
        c.execute("UPDATE tasks SET completed_at='' WHERE id=?", (a,))
    data = ins.gather()
    assert data["completed_total"] == 1 and data["undated_completed"] == 1
