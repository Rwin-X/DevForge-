"""Text parsing: quick capture syntax, wiki links, tags and date words."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_PRIORITY_WORDS = {"high": 3, "h": 3, "med": 2, "medium": 2, "m": 2, "low": 1, "l": 1, "none": 0}

_WIKILINK_RE = re.compile(r"\[\[([^\[\]|#\n]+?)(?:\|[^\[\]\n]*)?\]\]")
WIKILINK_RE = _WIKILINK_RE
_TAG_RE = re.compile(r"(?<![\w#&/])#([A-Za-z][\w-]*)")
_EST_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m?)?$")


@dataclass
class ParsedTask:
    title: str = ""
    priority: int = 0
    due: date | None = None
    tags: list[str] = field(default_factory=list)
    project: str = ""
    estimate_min: int = 0


def parse_date_word(word: str, today: date) -> date | None:
    """Understand 'today', 'tomorrow', 'mon'..'sun', '+3d', '+2w', or ISO dates."""
    w = word.strip().lower()
    if not w:
        return None
    if w in ("today", "tod"):
        return today
    if w in ("tomorrow", "tom", "tmr"):
        return today + timedelta(days=1)
    if w in ("nextweek", "nw"):
        return today + timedelta(days=7 - today.weekday())
    m = re.fullmatch(r"\+(\d+)([dw])", w)
    if m:
        n = int(m.group(1)) * (7 if m.group(2) == "w" else 1)
        return today + timedelta(days=n)
    if w[:3] in WEEKDAYS and (len(w) == 3 or "day" in w):
        target = WEEKDAYS.index(w[:3])
        delta = (target - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    try:
        return date.fromisoformat(w)
    except ValueError:
        return None


def parse_estimate(word: str) -> int:
    """'30m' -> 30, '1h' -> 60, '1h30m' -> 90, '45' -> 45. Returns 0 when invalid."""
    m = _EST_RE.match(word.strip().lower())
    if not m or not any(m.groups()):
        return 0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    return hours * 60 + minutes


def parse_quick_capture(text: str, today: date) -> ParsedTask:
    """Parse 'Write report !high #work @Atlas ^fri ~1h30m'.

    !priority  (1-3, low/med/high)   #tag   @project   ^date   ~estimate
    Tokens that fail to parse are kept in the title so nothing is silently lost.
    """
    out = ParsedTask()
    kept: list[str] = []
    for token in text.split():
        head, rest = token[:1], token[1:]
        if head == "!" and rest:
            val = _PRIORITY_WORDS.get(rest.lower())
            if val is None and rest.isdigit() and 0 <= int(rest) <= 3:
                val = int(rest)
            if val is not None:
                out.priority = val
                continue
        elif head == "#" and rest and re.fullmatch(r"[A-Za-z][\w-]*", rest):
            if rest.lower() not in (t.lower() for t in out.tags):
                out.tags.append(rest)
            continue
        elif head == "@" and rest:
            out.project = rest.replace("_", " ")
            continue
        elif head == "^" and rest:
            d = parse_date_word(rest, today)
            if d is not None:
                out.due = d
                continue
        elif head == "~" and rest:
            est = parse_estimate(rest)
            if est:
                out.estimate_min = est
                continue
        kept.append(token)
    out.title = " ".join(kept).strip()
    return out


def extract_wikilinks(body: str) -> list[str]:
    """Unique link targets in order of appearance, original casing kept."""
    seen: set[str] = set()
    result: list[str] = []
    for m in _WIKILINK_RE.finditer(body):
        title = m.group(1).strip()
        key = title.lower()
        if title and key not in seen:
            seen.add(key)
            result.append(title)
    return result


def extract_tags(body: str) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for m in _TAG_RE.finditer(body):
        tag = m.group(1)
        if tag.lower() not in seen:
            seen.add(tag.lower())
            result.append(tag)
    return result


def rename_links(body: str, old_title: str, new_title: str) -> str:
    """Rewrite [[old]] and [[old|alias]] to point at new_title (case-insensitive)."""
    old_key = old_title.strip().lower()

    def repl(m: re.Match) -> str:
        if m.group(1).strip().lower() != old_key:
            return m.group(0)
        alias = m.group(0)[m.group(0).find("|"):-2] if "|" in m.group(0) else ""
        return f"[[{new_title}{alias}]]"

    return _WIKILINK_RE.sub(repl, body)


def format_estimate(minutes: int) -> str:
    if minutes <= 0:
        return ""
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h}h {m}m"
    return f"{h}h" if h else f"{m}m"


def format_due(due: date | None, today: date) -> str:
    if due is None:
        return ""
    delta = (due - today).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    if delta == -1:
        return "Yesterday"
    if -7 < delta < 0:
        return f"{-delta}d overdue"
    if 1 < delta < 7:
        return due.strftime("%a")
    return due.strftime("%b %d") if due.year == today.year else due.isoformat()
