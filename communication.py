"""Template-based communication helper. Offline: nothing is sent anywhere.

Each scenario has several wordings. They are suggestions, not rules; people are
expected to edit them or ignore them.
"""

TONES = ["Gentle", "Direct", "Casual"]

# topic_label: what the optional "detail" box means for this scenario.
SCENARIOS = {
    "Starting a conversation": {
        "topic_label": "Something you'd like to talk about (optional)",
        "default_topic": "what you've been enjoying lately",
        "Gentle": "Hi! If you have a moment, I'd love to hear about {topic}.",
        "Direct": "Hi. I'd like to talk about {topic}.",
        "Casual": "Hey! What's up? Tell me about {topic}.",
    },
    "Joining a group activity": {
        "topic_label": "The activity (optional)",
        "default_topic": "this",
        "Gentle": "That looks interesting. Would it be okay if I joined {topic}?",
        "Direct": "I'd like to join {topic}. Is there room?",
        "Casual": "Can I jump in on {topic}?",
    },
    "Asking for clarification": {
        "topic_label": "What you'd like explained again (optional)",
        "default_topic": "that",
        "Gentle": "Could you please explain {topic} one more time? I want to be sure I understand.",
        "Direct": "I didn't follow {topic}. Please explain it again or show me an example.",
        "Casual": "Sorry, can you go over {topic} again?",
    },
    "Requesting a break": {
        "topic_label": "How long you need (optional)",
        "default_topic": "a few minutes",
        "Gentle": "I'm finding this a lot right now. Could we take {topic} and then carry on?",
        "Direct": "I need a break. I'll take {topic} and come back.",
        "Casual": "Can we pause for {topic}? Then I'm good to keep going.",
    },
    "Communicating a preference": {
        "topic_label": "Your preference (optional)",
        "default_topic": "written instructions where possible",
        "Gentle": "It helps me a lot if I can have {topic}. Would that be possible?",
        "Direct": "My preference is {topic}. Please do that if you can.",
        "Casual": "I work best with {topic}, if that's okay.",
    },
    "Handling a change in plans": {
        "topic_label": "What changed (optional)",
        "default_topic": "the new plan",
        "Gentle": "Thanks for letting me know about {topic}. I need a little time to adjust. Could you tell me what happens next?",
        "Direct": "I need more detail about {topic}: what is changing, and when?",
        "Casual": "Okay, {topic}, got it. Can you tell me what that means for the rest of the day?",
    },
    "Handling an interruption": {
        "topic_label": "Where you were (optional)",
        "default_topic": "what I was saying",
        "Gentle": "Sorry, may I finish {topic}? Then I'd be glad to hear from you.",
        "Direct": "Please let me finish {topic}, then it's your turn.",
        "Casual": "One sec, I was in the middle of {topic}.",
    },
    "Expressing how I feel": {
        "topic_label": "How you feel (optional)",
        "default_topic": "overwhelmed",
        "Gentle": "I'm feeling {topic} at the moment. Could we slow down a little?",
        "Direct": "I feel {topic}. I need some space before we continue.",
        "Casual": "Honestly I'm feeling {topic} right now.",
    },
}


def _lower_first(text):
    """Lower-case the first letter unless it starts a word like I / I'm / I'd."""
    first = text.split(" ", 1)[0]
    if first == "I" or first.startswith("I'"):
        return text
    return text[:1].lower() + text[1:]


def build_message(scenario, tone="Gentle", topic="", recipient_name=""):
    """Return one suggested message. Raises ValueError for unknown inputs."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")
    if tone not in TONES:
        raise ValueError(f"Unknown tone: {tone}")
    spec = SCENARIOS[scenario]
    body = spec[tone].format(topic=(topic or "").strip() or spec["default_topic"])
    name = (recipient_name or "").strip()
    if name:
        greeting = {"Gentle": f"Hi {name}, ", "Direct": f"{name}, ", "Casual": f"Hey {name}, "}[tone]
        body = greeting + _lower_first(body)
    return body
