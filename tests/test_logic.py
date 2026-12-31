from datetime import datetime

import communication as comm
import logic


def T(id, title, time="", prio="Normal", done=0):
    return dict(id=id, title=title, due_time=time, priority=prio, completed=done)


TASKS = [T(1, "late important", "15:00", "Important"), T(2, "early flex", "08:00", "Flexible"),
         T(3, "no time important", "", "Important"), T(4, "done", "07:00", "Important", 1),
         T(5, "normal 09", "09:00", "Normal")]


def titles(style):
    return [t["title"] for t in logic.order_tasks(TASKS, style)]


def test_order_styles():
    assert titles("A mix of both") == ["late important", "no time important", "normal 09", "early flex"]
    assert titles("Structured") == ["early flex", "normal 09", "late important", "no time important"]
    assert titles("Flexible") == ["no time important", "late important", "normal 09", "early flex"]


def test_split_steps():
    assert logic.split_steps("- Plan\n2. Draft\n\n* plan\n3) Review ") == ["Plan", "Draft", "Review"]
    assert logic.split_steps("") == [] and logic.split_steps(None) == []


def test_reminders_by_style():
    now = datetime(2026, 1, 1, 14, 30)
    tasks = [T(1, "soon", "14:50"), T(2, "past important", "14:00", "Important"),
             T(3, "past normal", "13:00"), T(4, "later", "16:00"), T(5, "no time"),
             T(6, "done", "14:40", done=1)]
    names = lambda style: sorted(t["title"] for t, _ in logic.due_reminders(tasks, style, now))
    assert names("Off") == []
    assert names("Minimal") == ["past important"]
    assert names("Gentle") == ["soon"]
    assert names("Standard") == ["past important", "past normal", "soon"]


def test_timer_helpers():
    assert logic.timer_state(None, 100) == "idle"
    assert logic.timer_state(160, 100) == "running"
    assert logic.timer_state(100, 100) == "complete" and logic.timer_state(50, 100) == "complete"
    assert logic.remaining_seconds(160, 100) == 60 and logic.remaining_seconds(50, 100) == 0
    assert logic.clock(125) == "02:05"


def test_communication_all_scenarios_and_tones():
    assert len(comm.SCENARIOS) >= 8
    for scenario in comm.SCENARIOS:
        outputs = {comm.build_message(scenario, t) for t in comm.TONES}
        assert len(outputs) == 3  # genuinely different wordings
        for t in comm.TONES:
            assert "{" not in comm.build_message(scenario, t, "x", "Sam")


def test_communication_topic_and_name():
    msg = comm.build_message("Asking for clarification", "Direct", "the homework", "Sam")
    assert msg.startswith("Sam, I ") and "the homework" in msg
    assert "that" in comm.build_message("Asking for clarification", "Gentle")
    import pytest
    with pytest.raises(ValueError):
        comm.build_message("Nope")
