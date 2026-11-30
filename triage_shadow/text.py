"""Parsing of PR titles, descriptions and triage notes."""

import re
from functools import lru_cache

from triage_shadow import config

FOLD = re.compile(r"<!--\s*pr-triage-fold:([^>]*?)-->(.*?)<!--\s*/pr-triage-fold\s*-->", re.S)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
CLOSING_REF = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+"
    r"(?:#|(?:https://github\.com/)?apache/airflow(?:/issues/|#))(\d+)",
    re.I,
)
PR_REF = re.compile(r"(?:(?<![\w/])#|github\.com/apache/airflow/pull/)(\d+)")
WORD = re.compile(r"[A-Za-z0-9_]+")
_STOP_WORDS = {"a", "an", "the", "to", "in", "of", "for", "and", "or", "on", "with", "is", "be", "when"}


def strip_fold(body: str) -> str:
    """Remove the triage note that maintainers fold into a PR description."""
    return FOLD.sub("", body or "")


@lru_cache(maxsize=65536)
def description_words(body: str) -> tuple[str, ...]:
    """Words the author actually wrote, without the PR template around them."""
    cleaned = HTML_COMMENT.sub(" ", strip_fold(body))
    kept = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith(("#", ">"))
            or re.match(r"^[-*]\s*\[[ xX]?\]", stripped)  # checkbox
            or re.match(r"^[-*_]{3,}$", stripped)  # horizontal rule
            or re.match(r"^[`*\s]*[\w-]+-by\s*:", stripped, re.I)  # trailer lines
            or re.match(r"^[-*\s]*(closes|fixes|resolves|related)\b\s*:?\s*\S+$", stripped, re.I)
        ):
            continue
        kept.extend(WORD.findall(stripped.lower()))
    return tuple(kept)


@lru_cache(maxsize=65536)
def linked_issues(body: str) -> frozenset[int]:
    cleaned = HTML_COMMENT.sub(" ", strip_fold(body))
    return frozenset(int(n) for n in CLOSING_REF.findall(cleaned))


@lru_cache(maxsize=65536)
def title_words(title: str) -> frozenset[str]:
    return frozenset(w for w in WORD.findall(title.lower()) if w not in _STOP_WORDS)


def jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_generic_title(title: str) -> bool:
    """Title rules from the quality criteria: generic, one word, or only an issue number."""
    plain = re.sub(r"[^\w#\s]", " ", title.lower())
    plain = " ".join(plain.split())
    if plain in config.R5_GENERIC_TITLES:
        return True
    if re.fullmatch(r"(?:(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?|issue|bug)\s*)?#\s*\d+", plain):
        return True
    return len(plain.split()) < 2


def unquoted(text: str) -> str:
    return "\n".join(l for l in (text or "").splitlines() if not l.lstrip().startswith(">"))


def prose(text: str) -> str:
    """The writer's own words: no quoted lines, no code blocks or inline code."""
    without_blocks = re.sub(r"```.*?(```|\Z)", " ", unquoted(text), flags=re.S)
    return re.sub(r"`[^`\n]*`", " ", without_blocks)


def is_triage_note(text: str) -> bool:
    """True if the text (not counting quoted lines) carries a maintainer triage marker."""
    own = unquoted(text).lower()
    return (
        config.TRIAGE_MARKER.lower() in own
        or "pr quality criteria" in own
        or "#pull-request-quality-criteria" in own
        or config.CONFIRMATION_MARKER in own
    )


_BULLET = re.compile(r"^\s*(?:[-*]\s*)?(?::x:|:warning:|❌|⚠️)\s*\*\*(.+?)\*\*|^\s*[-*]\s*\*\*(.+?)\*\*", re.M)


def note_categories(note: str) -> frozenset[str]:
    """Violation groups named by a triage note: ci, conflicts, reviews, text, flagged, stale."""
    names = [a or b for a, b in _BULLET.findall(note)]
    groups = set()
    ci_names = {c[1].lower() for c in config.CI_CATEGORIES} | {
        config.CI_CATCH_ALL[0].lower(), "failing ci checks",
    }
    for name in names:
        low = name.lower().strip(" :.")
        if low in ci_names or re.search(r"\b(ci|tests?|static checks?|mypy|ruff|docs build)\b", low):
            groups.add("ci")
        elif "conflict" in low:
            groups.add("conflicts")
        elif "review" in low and ("unresolved" in low or "comment" in low or "thread" in low):
            groups.add("reviews")
        elif "description" in low or "title" in low:
            groups.add("text")
        elif "flagged" in low or "open pr" in low:
            groups.add("flagged")
    lower = note.lower()
    if "no activity from the author" in lower or "no response from the author" in lower:
        groups.add("stale")
    if not names:  # free form notes without the bullet format
        if re.search(r"(static checks?|ci|tests?|pre-commit|mypy)[^.\n]{0,80}\b(fail|red)", lower) or re.search(
            r"\bfail(?:ing|ed|ure)s?\b[^.\n]{0,60}\b(checks?|ci|tests?)\b", lower
        ):
            groups.add("ci")
        if "merge conflict" in lower:
            groups.add("conflicts")
    return frozenset(groups)
