import pytest

import scheduler as s

H = lambda h, m=0: h * 60 + m


def T(id, title, due="", p="Normal", d=30, flex=0, dl=""):
    return dict(id=id, title=title, due_time=due, priority=p, duration_minutes=d,
                is_flexible=flex, deadline=dl, completed=0)


def spans(res):
    return [(s.to_hhmm(i["start"]), s.to_hhmm(i["end"]), i["title"]) for i in res.items]


def test_preferred_times_are_respected_and_others_fill_in():
    tasks = [T(1, "Maths", "10:00", d=60), T(2, "Read", d=30)]
    res = s.generate_schedule(tasks, H(9), H(17), gap=0)
    assert spans(res) == [("09:00", "09:30", "Read"), ("10:00", "11:00", "Maths")]
    assert not res.unscheduled and not res.conflicts


def test_deterministic_same_input_same_output():
    tasks = [T(i, f"t{i}", d=20 + i) for i in range(1, 8)]
    a = s.generate_schedule(tasks, H(9), H(17), 5, [(H(12), 30, "Lunch")])
    b = s.generate_schedule(list(reversed(tasks)), H(9), H(17), 5, [(H(12), 30, "Lunch")])
    assert a.items == b.items


def test_priority_and_deadline_ordering():
    tasks = [T(1, "normal", p="Normal"), T(2, "important", p="Important"),
             T(3, "flexible", p="Flexible"), T(4, "normal deadline", dl="2026-01-01")]
    names = [i["title"] for i in s.generate_schedule(tasks, H(9), H(17), 0).items]
    assert names == ["important", "normal deadline", "normal", "flexible"]


def test_gap_between_tasks_and_no_overlap():
    res = s.generate_schedule([T(1, "a"), T(2, "b")], H(9), H(12), gap=10)
    assert spans(res) == [("09:00", "09:30", "a"), ("09:40", "10:10", "b")]
    assert s.find_conflicts(res.items) == []


def test_fixed_break_is_kept_free():
    tasks = [T(1, "long", d=120), T(2, "short", d=30)]
    res = s.generate_schedule(tasks, H(10), H(14), gap=0, breaks=[(H(11), 30, "Lunch")])
    for i in res.items:
        if i["kind"] == "task":
            assert not s.overlaps(i["start"], i["end"], H(11), H(11, 30))
    assert any(i["kind"] == "break" for i in res.items)


def test_conflicting_preferred_times_explained_not_forced():
    tasks = [T(1, "A", "09:00", p="Important", d=60), T(2, "B", "09:30", d=60)]
    res = s.generate_schedule(tasks, H(9), H(17), gap=0)
    assert any("“B” prefers 09:30" in c and "overlaps" in c for c in res.conflicts)
    by = {i["title"]: i for i in res.items}
    assert by["A"]["start"] == H(9) and by["B"]["start"] == H(10)  # B given another time


def test_preferred_time_outside_day_is_reported():
    res = s.generate_schedule([T(1, "Early", "06:00")], H(9), H(17), 0)
    assert any("outside your day" in c for c in res.conflicts)
    assert res.items and res.items[0]["start"] == H(9)


def test_flexible_task_with_busy_preferred_time_moves_quietly():
    tasks = [T(1, "A", "09:00", d=60), T(2, "B", "09:00", d=30, flex=1)]
    res = s.generate_schedule(tasks, H(9), H(17), 0)
    assert not res.conflicts and len(res.items) == 2


def test_insufficient_time_gives_alternatives_not_an_overfull_day():
    tasks = [T(1, "Essay", d=120), T(2, "Revise", d=120), T(3, "Tidy", p="Flexible", d=60)]
    res = s.generate_schedule(tasks, H(9), H(12), gap=0)
    assert res.unscheduled and "Not everything fits" in res.summary
    assert s.find_conflicts(res.items) == []
    assert max(i["end"] for i in res.items) <= H(12)          # never past the day end
    text = " ".join(res.suggestions)
    assert "another day" in text and "extend your day" in text and "skip" in text
    assert "fail" not in (res.summary + text).lower()


def test_extension_suggestion_is_minimal_and_actually_works():
    tasks = [T(1, "A", d=60), T(2, "B", d=60)]
    res = s.generate_schedule(tasks, H(9), H(10), gap=0)
    ext = [x for x in res.suggestions if "extend your day to 11:00" in x]
    assert ext
    assert not s.generate_schedule(tasks, H(9), H(11), 0).unscheduled


def test_empty_and_invalid_day():
    assert "no tasks" in s.generate_schedule([], H(9), H(17)).summary
    with pytest.raises(ValueError):
        s.generate_schedule([T(1, "x")], H(17), H(9))


def test_available_starts_and_move_item():
    res = s.generate_schedule([T(1, "a"), T(2, "b")], H(9), H(11), gap=0)
    opts = s.available_starts(res.items, 0, H(9), H(11), gap=0)
    assert H(9) in opts and H(10) in opts            # free slots
    assert H(9, 15) not in opts and H(9, 30) not in opts  # b occupies 9:30-10:00
    moved = s.move_item(res.items, 0, H(10))
    assert [i["title"] for i in moved] == ["b", "a"] and s.find_conflicts(moved) == []


def test_find_conflicts_reports_overlap():
    items = [dict(title="a", start=540, end=600), dict(title="b", start=590, end=620)]
    assert len(s.find_conflicts(items)) == 1


def test_time_helpers():
    assert s.to_minutes("09:30") == 570 and s.to_minutes("") is None and s.to_minutes("25:00") is None
    assert s.to_hhmm(570) == "09:30"
    assert s.task_minutes(dict(duration_minutes=0)) == s.DEFAULT_DURATION
