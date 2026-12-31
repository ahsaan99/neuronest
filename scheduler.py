"""Deterministic daily scheduling. Pure functions: no AI, no database, no Streamlit.

Times are minutes since midnight. A schedule item is a dict:
    {"task_id", "title", "kind": "task"|"break", "start", "end", "status"}
"""
from dataclasses import dataclass, field

DEFAULT_DURATION = 30
PRIORITY_RANK = {"Important": 0, "Normal": 1, "Flexible": 2}
NO_DEADLINE = "9999-12-31"


def to_minutes(hhmm):
    """'09:30' -> 570; returns None for empty/invalid values."""
    try:
        hh, mm = str(hhmm).split(":")
        hh, mm = int(hh), int(mm)
    except (ValueError, AttributeError):
        return None
    return hh * 60 + mm if 0 <= hh < 24 and 0 <= mm < 60 else None


def to_hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def task_minutes(task):
    return int(task.get("duration_minutes") or 0) or DEFAULT_DURATION


def is_flexible(task):
    return bool(task.get("is_flexible")) or task.get("priority") == "Flexible"


def overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end


def find_slot(blocks, duration, earliest, day_end, gap=0):
    """First start >= earliest where [start, start+duration+gap) avoids every block.

    blocks: iterable of (start, end). The trailing gap is not required at day end.
    """
    blocks = sorted(blocks)
    candidates = sorted({earliest} | {end + gap for _, end in blocks if end + gap >= earliest})
    for s in candidates:
        e = s + duration
        if e > day_end:
            continue
        padded_end = min(e + gap, day_end) if e < day_end else e
        if not any(overlaps(s, padded_end, bs, be) for bs, be in blocks):
            return s
    return None


@dataclass
class ScheduleResult:
    items: list = field(default_factory=list)
    unscheduled: list = field(default_factory=list)   # tasks that did not fit
    conflicts: list = field(default_factory=list)     # plain-language notes
    suggestions: list = field(default_factory=list)   # alternatives to forcing it
    summary: str = ""


def _rank(task):
    return PRIORITY_RANK.get(task.get("priority"), 1)


def _item(task, start):
    return {"task_id": task["id"], "title": task["title"], "kind": "task",
            "start": start, "end": start + task_minutes(task), "status": "planned"}


def _try_place(tasks, day_start, day_end, gap, breaks):
    """One scheduling pass. Returns (items, unscheduled, conflicts)."""
    blocks, items, conflicts = [], [], []
    for start, length, title in breaks:
        if start >= day_start and start + length <= day_end:
            items.append({"task_id": None, "title": title, "kind": "break", "start": start,
                          "end": start + length, "status": "planned"})
            blocks.append((start, start + length))
        else:
            conflicts.append(f"Your break “{title}” ({to_hhmm(start)}) is outside your day "
                             f"({to_hhmm(day_start)}–{to_hhmm(day_end)}), so it was left out.")

    placed, flow = set(), []
    with_time = sorted((t for t in tasks if to_minutes(t.get("due_time"))),
                       key=lambda t: (is_flexible(t), _rank(t), to_minutes(t["due_time"]), t["id"]))
    for t in with_time:
        s, soft = to_minutes(t["due_time"]), is_flexible(t)
        e = s + task_minutes(t)
        if s < day_start or e > day_end:
            if not soft:
                conflicts.append(f"“{t['title']}” prefers {to_hhmm(s)}, which is outside your day "
                                 f"({to_hhmm(day_start)}–{to_hhmm(day_end)}). It was given another time.")
            continue
        clash = next((i for i in items if overlaps(s, e, i["start"], i["end"])), None)
        if clash:
            if not soft:
                conflicts.append(f"“{t['title']}” prefers {to_hhmm(s)}, but that overlaps "
                                 f"“{clash['title']}”. It was given another time.")
            continue
        items.append(_item(t, s)); blocks.append((s, e)); placed.add(t["id"])

    flow = sorted((t for t in tasks if t["id"] not in placed),
                  key=lambda t: (is_flexible(t), _rank(t),
                                 t.get("deadline") or NO_DEADLINE, t["id"]))
    unscheduled = []
    for t in flow:
        s = find_slot(blocks, task_minutes(t), day_start, day_end, gap)
        if s is None:
            unscheduled.append(t)
        else:
            items.append(_item(t, s)); blocks.append((s, s + task_minutes(t)))
    items.sort(key=lambda i: (i["start"], i["end"]))
    return items, unscheduled, conflicts


def generate_schedule(tasks, day_start, day_end, gap=5, breaks=()):
    """Suggest a timetable. Never forces tasks in: what does not fit is explained.

    breaks: [(start_minute, length_minutes, title)].
    """
    if day_end <= day_start:
        raise ValueError("Your day must end after it starts.")
    items, unscheduled, conflicts = _try_place(tasks, day_start, day_end, gap, list(breaks))
    res = ScheduleResult(items=items, unscheduled=unscheduled, conflicts=conflicts)
    task_total = sum(task_minutes(t) for t in tasks)
    free = (day_end - day_start) - sum(b[1] for b in breaks
                                       if day_start <= b[0] and b[0] + b[1] <= day_end)
    if not tasks:
        res.summary = "There are no tasks to schedule yet."
    elif not unscheduled:
        res.summary = (f"All {len(tasks)} task(s) fit: about {task_total} minutes of tasks "
                       f"in {free} available minutes.")
    else:
        names = ", ".join(f"“{t['title']}”" for t in unscheduled)
        res.summary = (f"Not everything fits today: about {task_total} minutes of tasks but "
                       f"{free} available minutes. Not placed: {names}. That is okay; today is "
                       "simply full.")
        res.suggestions = _suggest(tasks, unscheduled, day_start, day_end, gap, breaks)
    return res


def _suggest(tasks, unscheduled, day_start, day_end, gap, breaks):
    out = []
    for t in unscheduled:
        if is_flexible(t):
            out.append(f"Move “{t['title']}” to another day (it is marked flexible).")
        else:
            out.append(f"For “{t['title']}”: shorten it, mark it flexible, or choose another day.")
    for end in range(day_end + 15, 24 * 60 + 1, 15):  # smallest extension that works
        _, left, _ = _try_place(tasks, day_start, end, gap, list(breaks))
        if not left:
            out.append(f"Or extend your day to {to_hhmm(end)} (about {end - day_end} more minutes) "
                       "if that suits you.")
            break
    else:
        out.append("Even a full evening would not fit everything, so spreading tasks "
                   "across more than one day is likely the kindest option.")
    out.append("You can also skip a task for today. It stays on your list.")
    return out


# ------------------------------------------------------ editing a timetable
def find_conflicts(items):
    """Plain-language notes for overlapping items in an (edited) timetable."""
    notes = []
    ordered = sorted(items, key=lambda i: i["start"])
    for a, b in zip(ordered, ordered[1:]):
        if overlaps(a["start"], a["end"], b["start"], b["end"]):
            notes.append(f"“{a['title']}” ({to_hhmm(a['start'])}–{to_hhmm(a['end'])}) overlaps "
                         f"“{b['title']}” ({to_hhmm(b['start'])}–{to_hhmm(b['end'])}).")
    return notes


def available_starts(items, index, day_start, day_end, gap=0, step=5):
    """Start times where items[index] could move without overlapping anything else."""
    me = items[index]
    length = me["end"] - me["start"]
    others = [(i["start"], i["end"]) for k, i in enumerate(items)
              if k != index and i.get("status") != "skipped"]
    options = []
    for s in range(day_start, day_end - length + 1, step):
        e = s + length
        pad = e if e >= day_end else e + gap
        if not any(overlaps(s, pad, bs, be) for bs, be in others):
            options.append(s)
    if me["start"] not in options:
        options.append(me["start"])
    return sorted(options)


def move_item(items, index, new_start):
    """Return a new list with one item moved (keeps its length)."""
    moved = [dict(i) for i in items]
    length = moved[index]["end"] - moved[index]["start"]
    moved[index]["start"], moved[index]["end"] = new_start, new_start + length
    return sorted(moved, key=lambda i: (i["start"], i["end"]))
