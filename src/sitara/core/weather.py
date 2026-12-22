"""Recognize a city in a weather request or an immediate correction."""

import re


_TOPIC = re.compile(r"\b(?:weather|temperature|forecast|climate|rain(?:ing)?)\b")
_OTHER_TASK = re.compile(r"\b(?:code|script|file|function|class|app|write|create|open|play|send|delete)\b")
_WHEN = r"(?:right now|as of now|now|currently|today|at the moment|please)"
_FOLLOW_UP = re.compile(
    r"(?:no[ ,]+)?(?:i (?:asked for|meant|said)|(?:what|how) about|instead try|"
    r"i mean|change (?:it|the city) to|and in|no,?)\s+(?:in\s+)?(.+)"
)
_WEATHER_REPLY = ("Currently in ", "Weather report for ", "Unable to fetch weather",
                  "Which city should I check", "I couldn't verify the weather")
NEEDS_CITY = object()


def _place(value):
    value = re.sub(rf"(?:[ ,]+{_WHEN})+$", "", value).strip(" ,")
    value = re.split(r",?\s+not\s+", value, maxsplit=1)[0]
    if value in {"here", "my location", "current location", "local", "me"}:
        return ""
    if (len(value) <= 85 and re.fullmatch(r"[\w'’.-]+(?:,? [\w'’.-]+){0,7}", value)
            and not re.search(r"\b(?:and|or|then|instead|about|weather|tomorrow)\b", value)):
        return value
    return None


def weather_location(query, memory):
    """Return a city, '' for local, NEEDS_CITY for ambiguity, or None for another intent."""
    text = " ".join(query.lower().replace("’", "'").split()).strip(" .?!")
    if _OTHER_TASK.search(text):
        return None
    topic = _TOPIC.search(text)
    if not topic:
        correction = _FOLLOW_UP.fullmatch(text)
        if not correction or memory is None:
            return None
        history = memory.get_messages()
        # A stream with no visible output previously left an unanswered correction
        # at the end of the history. Allow a retry of just that correction.
        if history and history[-1].get("role") == "user" and (
            history[-1].get("content", "").lower().strip(" .?!") == text
        ):
            history = history[:-1]
        if not history or history[-1].get("role") != "assistant":
            return None
        if not history[-1].get("content", "").startswith(_WEATHER_REPLY):
            return None
        place = correction[1]
        if re.search(r"\b(?:my|your|why|what|which|when|how|time|price|news|email|password)\b", place):
            return None
        return _place(place)

    before = text[:topic.start()].strip()
    after = text[topic.end():].strip(" ,:")
    # Search for the preposition independently of intervening words such as
    # "now", "like today" and "right now".
    match = re.search(r"\b(?:in|near)\s+(.+)$", after) or re.search(r"\b(?:for|at|of)\s+(.+)$", after)
    if match:
        value = _place(match[1])
        return NEEDS_CITY if value is None else value

    after = re.sub(rf"^(?:(?:like|{_WHEN})\b[ ,]*)+", "", after)
    if after:
        if after in {"in", "for", "of", "at", "near"}:
            return NEEDS_CITY
        value = _place(after)
        return NEEDS_CITY if value is None else value

    before = re.sub(
        r"^(?:(?:what(?: is|'s)?|how(?: is|'s)?|is it|will it|can you|could you|"
        r"please|show me|give me|tell me|check|the|current|today(?:'s)?|local|"
        r"latest|in|for|my|now)\b[ ,]*)+", "", before
    ).removesuffix("'s").strip()
    if not before:
        return ""
    value = _place(before)
    return NEEDS_CITY if value is None else value
