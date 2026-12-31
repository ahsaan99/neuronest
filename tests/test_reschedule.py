import views.reschedule as r
import scheduler as s

H = lambda h, m=0: h * 60 + m


def item(tid, title, start, length=30, status="planned", kind="task"):
    return dict(task_id=tid, title=title, kind=kind, start=start, end=start + length, status=status)


def meta(**kw):
    base = {"priority": "Normal", "is_flexible": 0, "deadline": ""}
    base.update(kw)
    return base


PLAN = [item(1, "A", H(9)), item(2, "B", H(10)), item(3, "C", H(11))]
META = {1: meta(), 2: meta(), 3: meta()}


def propose(plan=PLAN, m=META, now=H(9), end=H(17), **kw):
    return r.propose_reschedule(plan, m, now, end, gap=0, today="2026-01-01", **kw)


def test_nothing_to_change_when_everything_still_fits():
    p = propose()
    assert p["changes"] == [] and "keep your plan" in p["message"]


def test_delay_shifts_remaining_tasks_forward():
    p = propose(now=H(9), delay=45)
    shifts = {c["title"]: c["new_start"] for c in p["changes"] if c["action"] == "shift"}
    assert shifts["A"] == H(9, 45)
    assert shifts["B"] == H(10, 15)
    assert "C" not in shifts  # still fits at 11:00; later tasks are never pulled earlier


def test_overran_task_pushes_next_ones_only_as_needed():
    p = propose(overran={1: 45})
    shifts = {c["title"]: c["new_start"] for c in p["changes"] if c["action"] == "shift"}
    assert shifts["B"] == H(10, 15)
    assert "A" in shifts and shifts["A"] == H(9)  # same start, longer length noted
    assert any("extra minutes" in c["note"] for c in p["changes"])


def test_skipped_task_is_recorded_not_failed():
    p = propose(skipped_ids=[2])
    skip = [c for c in p["changes"] if c["action"] == "skip"][0]
    assert skip["title"] == "B" and "stays on your list" in skip["note"]


def test_flexible_task_is_moved_to_another_day_when_day_is_full():
    plan = [item(1, "Exam prep", H(13), 120), item(2, "Tidy", H(15), 60)]
    m = {1: meta(priority="Important", deadline="2026-01-01"), 2: meta(priority="Flexible", is_flexible=1)}
    p = r.propose_reschedule(plan, m, H(14, 30), H(17), gap=0, today="2026-01-01")
    actions = {c["title"]: c["action"] for c in p["changes"]}
    assert actions["Tidy"] == "move_day"          # flexible one moves
    assert actions.get("Exam prep") != "move_day"  # deadline task is protected


def test_protected_tasks_are_never_suggested_for_moving():
    plan = [item(1, "Deadline A", H(15), 90), item(2, "Deadline B", H(16), 90)]
    m = {1: meta(deadline="2026-01-01"), 2: meta(deadline="2026-01-01")}
    p = r.propose_reschedule(plan, m, H(15), H(17), gap=0, today="2026-01-01")
    assert all(c["action"] != "move_day" for c in p["changes"])
    assert any(c["action"] == "needs_decision" for c in p["changes"])
    assert p["conflicts"] and "your call" in p["conflicts"][0]


def test_user_can_approve_a_subset_and_unapproved_changes_are_ignored():
    p = propose(now=H(9), delay=60)
    only_first = [c for c in p["changes"] if c["title"] == "A"]
    items, conflicts = r.apply_changes(PLAN, only_first)
    by = {i["title"]: i for i in items}
    assert by["A"]["start"] == H(10)
    assert by["B"]["start"] == H(10)                # B untouched (not approved)
    assert conflicts                                 # and the overlap is reported, not saved silently


def test_applying_everything_has_no_conflicts_and_marks_skips():
    p = propose(now=H(9), delay=30, skipped_ids=[3])
    items, conflicts = r.apply_changes(PLAN, p["changes"])
    assert conflicts == []
    assert [i["status"] for i in items if i["title"] == "C"] == ["skipped"]


def test_done_items_and_breaks_stay_fixed():
    plan = [item(1, "Done", H(9), 60, status="done"), item(None, "Lunch", H(12), 30, kind="break"),
            item(2, "Later", H(11, 30), 60)]
    p = r.propose_reschedule(plan, {2: meta()}, H(10), H(17), gap=0, today="d")
    new = [c for c in p["changes"] if c["action"] == "shift"][0]["new_start"]
    assert not s.overlaps(new, new + 60, H(12), H(12, 30))


def test_wording_is_never_guilt_based():
    p = propose(now=H(9), delay=60, skipped_ids=[2])
    text = (p["message"] + " ".join(c["note"] for c in p["changes"]) + " ".join(p["conflicts"])).lower()
    for bad in ["fail", "lazy", "behind schedule", "should have", "your fault", "wasted", "guilt"]:
        assert bad not in text
    assert "normal" in p["message"].lower()
