"""Pure helper functions (no Streamlit, no database) so they are easy to test."""
import re
from datetime import datetime

PRIORITY_RANK = {"Important": 0, "Normal": 1, "Flexible": 2}

PLANNING_STYLE_HELP = {
    "Flexible": "Ordered by priority only. Times are shown but do not decide the order.",
    "Structured": "Ordered by preferred time first (tasks without a time come last), then priority.",
    "A mix of both": "Ordered by priority, then preferred time.",
}


def order_tasks(tasks, style):
    """Return pending tasks in the order that matches the planning style."""
    pending = [t for t in tasks if not t["completed"]]
    rank = lambda t: PRIORITY_RANK.get(t["priority"], 1)
    no_time = lambda t: 1 if not t["due_time"] else 0
    if style == "Structured":
        key = lambda t: (no_time(t), t["due_time"], rank(t), -t["id"])
    elif style == "Flexible":
        key = lambda t: (rank(t), -t["id"])
    else:
        key = lambda t: (rank(t), no_time(t), t["due_time"], -t["id"])
    return sorted(pending, key=key)


_BULLET = re.compile(r"^\s*(?:[-*\u2022]+|\d+[.)])\s*")


def split_steps(text):
    """One step per line; strips bullets/numbers; drops blanks and duplicates."""
    steps, seen = [], set()
    for line in (text or "").splitlines():
        line = _BULLET.sub("", line.strip()).strip()
        if line and line.lower() not in seen:
            seen.add(line.lower())
            steps.append(line)
    return steps


def due_reminders(tasks, style, now=None):
    """In-app reminders only: [(task, minutes_until_due)] for pending timed tasks.

    Off      -> none
    Minimal  -> Important tasks whose time has passed today
    Gentle   -> due within 30 minutes
    Standard -> due within 60 minutes, plus any whose time has passed today
    Negative minutes mean the planned time has passed.
    """
    if style == "Off":
        return []
    now = now or datetime.now()
    found = []
    for t in tasks:
        if t["completed"] or not t["due_time"]:
            continue
        try:
            hh, mm = map(int, t["due_time"].split(":"))
        except ValueError:
            continue
        minutes = (hh * 60 + mm) - (now.hour * 60 + now.minute)
        if style == "Minimal":
            ok = minutes < 0 and t["priority"] == "Important"
        elif style == "Gentle":
            ok = 0 <= minutes <= 30
        else:
            ok = minutes <= 60
        if ok:
            found.append((t, minutes))
    return sorted(found, key=lambda pair: abs(pair[1]))


# ------------------------------------------------------------------ timer
def remaining_seconds(end, now):
    """Seconds left until `end` (epoch), never negative; None if no session."""
    return None if end is None else max(0, int(end - now))


def clock(seconds, show_seconds=True):
    """'02:05'; or whole minutes ('3 min', rounded up) when seconds are hidden."""
    if not show_seconds:
        return f"{-(-seconds // 60)} min"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def timer_state(end, now):
    """'idle' (no session), 'running', or 'complete'."""
    left = remaining_seconds(end, now)
    if left is None:
        return "idle"
    return "running" if left > 0 else "complete"
