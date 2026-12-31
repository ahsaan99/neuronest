"""Offline helpers: sort a brain dump and suggest task steps without any AI."""
import re

CATEGORIES = ["Task", "Reminder", "Idea", "Question", "Discuss with someone"]
_BULLET = re.compile(r"^\s*(?:[-*\u2022]+|\d+[.)])\s*")
_QUESTION_START = re.compile(r"^(who|what|when|where|why|how|which|is|are|do|does|can|could|"
                             r"should|would|will)\b", re.I)
_DISCUSS = re.compile(r"\b(ask|tell|talk to|talk with|speak (to|with)|discuss|check with|"
                      r"email|message|call|text) (my |the )?(teacher|tutor|mum|mom|dad|friend|"
                      r"parent|parents|counsellor|counselor|coach|[A-Z][a-z]+|about)", re.I)
_DISCUSS_SIMPLE = re.compile(r"\b(talk to|talk with|speak to|speak with|discuss|ask my|tell my|"
                             r"check with)\b", re.I)
_REMINDER = re.compile(r"\b(remember|don'?t forget|remind me|reminder|by tomorrow|tonight|"
                       r"on (monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
                       r"at \d{1,2}(:\d{2})?\s?(am|pm)?)\b", re.I)
_IDEA = re.compile(r"^(idea[:\s]|maybe\b|what if\b|i could\b|it would be (nice|cool)|"
                   r"someday\b|would be fun)", re.I)
_TASK = re.compile(r"^(buy|finish|write|submit|hand in|send|do|make|clean|tidy|read|study|"
                   r"revise|prepare|plan|book|pack|charge|print|fix|call|practise|practice|"
                   r"complete|start|organi[sz]e|pay|return|collect|pick up)\b|"
                   r"\b(i need to|i have to|i must|need to|have to)\b", re.I)


def split_thoughts(text, max_items=40):
    """One thought per line (bullets/numbers removed); long lines split at sentence ends."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        line = _BULLET.sub("", line).strip()
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line):
            part = part.strip()
            if part and part.lower() not in seen:
                seen.add(part.lower())
                out.append(part[:200])
    return out[:max_items]


def classify(thought):
    """Best-guess category. Unclear thoughts become Ideas, never automatic tasks."""
    t = thought.strip()
    if t.endswith("?") or _QUESTION_START.match(t):
        return "Question"
    if _DISCUSS_SIMPLE.search(t) or _DISCUSS.search(t) and not _TASK.match(t):
        return "Discuss with someone"
    if _IDEA.match(t):
        return "Idea"
    if _REMINDER.search(t):
        return "Reminder"
    if _TASK.search(t):
        return "Task"
    return "Idea"


def organize_offline(text):
    return [{"text": t, "category": classify(t)} for t in split_thoughts(text)]


# ----------------------------------------------------------- task steps
_TEMPLATES = [
    (re.compile(r"essay|report|write|writing|article", re.I), [
        "Check exactly what the assignment asks for",
        "Jot down the main points you want to make",
        "Write a rough outline",
        "Write a first draft without editing",
        "Take a short break, then read it through",
        "Fix the biggest problems and check the requirements"]),
    (re.compile(r"study|revise|revision|exam|test|quiz", re.I), [
        "List the topics that will be covered",
        "Pick the topic you feel least sure about",
        "Study one topic for one short session",
        "Test yourself without looking at notes",
        "Mark what still needs work",
        "Plan the next session"]),
    (re.compile(r"clean|tidy|room|organi[sz]e|pack", re.I), [
        "Set a timer for a short session",
        "Clear the obvious rubbish or clutter",
        "Put things back where they belong",
        "Do one surface or one area fully",
        "Check that nothing is left out"]),
]
_GENERIC = [
    "Decide what “done” looks like for this task",
    "List what you need before you start",
    "Do the smallest first piece",
    "Take a short break",
    "Do the next piece",
    "Review the result and finish up"]


def offline_steps(title):
    """Generic, deterministic starter steps. They are a template, not tailored advice."""
    for pattern, steps in _TEMPLATES:
        if pattern.search(title or ""):
            return list(steps)
    return list(_GENERIC)
