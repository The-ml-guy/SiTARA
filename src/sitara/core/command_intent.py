"""Recognize spoken command openings without rewriting search terms or dictation."""
import re


_LEAD = re.compile(
    r"^(?:so|um+|uh+|erm+|well|ok(?:ay)?|alright|hey|hi|hello|(?:si\s*)?tara|"
    r"please|kindly|just|(?:(?:can|could|would|will)[\s,]+){1,3}(?:uh+\s+|um+\s+)?you(?:\s+you)?|"
    r"i(?:'d|’d| would) like you to|i want you to|go ahead and)"
    r"[\s,.:!…-]+", re.I)
_ACTION = re.compile(
    r"^(open|launch|start|visit|go to|bring up|pull up|switch to|focus|press|"
    r"inspect|list|show|play|search|find|look up|check|read|summarize|"
    r"take a screenshot|capture|scroll|tell me|browse|navigate to|add|subtract|multiply|"
    r"divide|calculate|compute|clear|type|append|select|click|undo|redo|zoom|use this window)\b", re.I)
_NEGATED = re.compile(
    r"^(?:(?:can|could|would|will) you )?(?:do not|don['’]?t|never|not|"
    r"no need to|i don['’]?t want you to|please don['’]?t)\s+", re.I)
_EXPLAIN = re.compile(
    r"^(?:how (?:do|can|could|would|should) (?:i|we|you)|how to|"
    r"(?:explain|tell me|show me) how (?:to|i can)|what happens if i)\s+", re.I)


def command_intent(text):
    """Return (request, mode). Only consume fillers before a recognized action."""
    original = rest = text.strip()
    for _ in range(14):
        negative = _NEGATED.match(rest)
        if negative and _ACTION.match(rest[negative.end():]):
            return original, "decline"
        how = _EXPLAIN.match(rest)
        if how and _ACTION.match(rest[how.end():]):
            return original, "explain"
        lead = _LEAD.match(rest)
        if not lead:
            break
        rest = rest[lead.end():]
    action = _ACTION.match(rest)
    if not action:
        return original, "other"
    verb = action[1].lower()
    if verb in {"open", "launch", "visit", "go to", "pull up", "navigate to",
                "start", "switch to", "inspect", "focus", "press", "list"}:
        rest = re.sub(rf"^(?:{re.escape(verb)}[\s,]+)+(?={re.escape(verb)}\b)", "", rest, flags=re.I)
        if "://" not in rest:
            rest = rest.rstrip("?!. ")
            rest = re.sub(r"(?:[,\s]+(?:for me|please)){1,2}$", "", rest, flags=re.I)
    return rest, "action"


_SITES = {
    "amazon": "www.amazon.com", "amazon.com": "www.amazon.com",
    "amazon india": "www.amazon.in", "amazon.in": "www.amazon.in",
    "flipkart": "www.flipkart.com", "gmail": "mail.google.com",
    "github": "github.com", "reddit": "www.reddit.com",
    "google": "www.google.com", "youtube": "www.youtube.com",
    "wikipedia": "www.wikipedia.org",
}


def site_url(request):
    match = re.fullmatch(
        r"(?:open(?: up)?|launch|visit|go to|navigate to|pull up|bring up) "
        r"(?:the )?(.+?)(?: website| homepage| site)?", request, re.I)
    if not match:
        return None
    name = match[1].casefold().replace(" dot ", ".")
    host = _SITES.get(name)
    return f"https://{host}" if host else None
