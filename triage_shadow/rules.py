"""The deterministic triage rules. Pure functions: a view and a context in,
a Proposal or a Skip (with the reason) out."""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from triage_shadow import config, text
from triage_shadow.model import PRView

COMMENT = "comment"
CONVERT_TO_DRAFT = "convert_to_draft"
FLAG_DUPLICATE = "flag_duplicate"
ROUTE = "route_to_maintainer"

# Lower number is shown first in the inbox.
PRIORITY = {"R4": 0, "R5": 1, "R3": 2, "X1": 3}
RULE_NAMES = {
    "R3": "R3 persistent CI failure",
    "R4": "R4 possible duplicate",
    "R5": "R5 objective quality violation",
    "X1": "X1 many open PRs and unanswered notes (not in AIP-124)",
}


@dataclass(frozen=True)
class Proposal:
    rule_id: str
    pr: int
    head_sha: str
    action: str
    template: str | None
    evidence: dict
    created_at: datetime
    target_pr: int = 0


@dataclass(frozen=True)
class Skip:
    reason: str


@dataclass
class Context:
    """Everything open at one moment, indexed for the cross-PR rules."""

    views: dict[int, PRView]
    maintainers: frozenset = frozenset()
    by_issue: dict = field(default_factory=lambda: defaultdict(list))
    by_file: dict = field(default_factory=lambda: defaultdict(list))
    by_author: dict = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def build(cls, views, maintainers=frozenset()) -> "Context":
        ctx = cls({v.number: v for v in views}, frozenset(maintainers))
        for view in ctx.views.values():
            ctx.by_author[view.pr.author].append(view)
            if view.pr.author_is_bot:
                continue
            for issue in view.linked_issues:
                ctx.by_issue[issue].append(view)
            for path in view.pr.files:
                ctx.by_file[path].append(view)
        return ctx

    def is_maintainer(self, view: PRView) -> bool:
        return (
            view.pr.author_association in config.MAINTAINER_ASSOCIATIONS
            or view.pr.author in self.maintainers
        )


def ineligible(view: PRView, ctx: Context) -> str | None:
    """Reason a PR is outside contributor triage (R3, R5, X1)."""
    if view.pr.author_is_bot:
        return "bot author"
    if ctx.is_maintainer(view):
        return "maintainer author"
    if view.is_draft:
        return "draft"
    return None


def _hours(delta: timedelta) -> int:
    return int(delta.total_seconds() // 3600)


def r3_ci_failure(view: PRView, ctx: Context, grace: timedelta = config.R3_GRACE):
    reason = ineligible(view, ctx)
    if reason:
        return Skip(reason)
    if not view.failed_checks:
        return Skip("no failed check on head")
    failing_since = min(c.completed_at for c in view.failed_checks)
    quiet_since = max(failing_since, view.last_author_activity)
    if view.at - quiet_since < grace:
        return Skip("grace period not over")
    head_time = view.head.seen_at
    if any(n.at >= head_time for n in view.notes):
        return Skip("head already has a triage note")
    # Second strike goes to draft, first one gets a comment.
    repeat = bool(view.notes)
    names = sorted({c.name for c in view.failed_checks})
    return Proposal(
        "R3", view.number, view.head_sha,
        CONVERT_TO_DRAFT if repeat else COMMENT,
        "draft" if repeat else "comment",
        {
            "categories": config.ci_categories(names),
            "failed_checks": names[:10],
            "failed_check_count": len(names),
            "failing_since": failing_since.isoformat(),
            "hours_without_response": _hours(view.at - quiet_since),
            "earlier_triage_notes": len(view.notes),
        },
        view.at,
    )


def _duplicate_match(view: PRView, other: PRView, ctx: Context) -> dict | None:
    if other.number >= view.number or other.pr.base_ref != view.pr.base_ref:
        return None
    shared = sorted(
        i for i in view.linked_issues & other.linked_issues
        if len(ctx.by_issue[i]) <= config.R4_MAX_PRS_PER_ISSUE
    )
    files = text.jaccard(view.pr.files, other.pr.files)
    titles = text.jaccard(text.title_words(view.title), text.title_words(other.title))
    similar = (
        view.pr.files_complete and other.pr.files_complete
        and files >= config.R4_FILE_OVERLAP and titles >= config.R4_TITLE_OVERLAP
    )
    if not shared and not similar:
        return None
    return {
        "duplicate_of": other.number,
        "signal": "shared issue" if shared else "same files and similar title",
        "shared_issues": shared,
        "file_overlap": round(files, 2),
        "title_overlap": round(titles, 2),
        "same_author": view.pr.author == other.pr.author,
    }


def _probe_files(view: PRView, ctx: Context) -> list[str]:
    """The few files worth searching on.

    A PR that overlaps enough must share at least one of any
    (n - ceil(overlap * n) + 1) files, so the least busy ones are enough.
    """
    count = len(view.pr.files)
    if not count:
        return []
    needed = count - math.ceil(config.R4_FILE_OVERLAP * count) + 1
    return sorted(view.pr.files, key=lambda p: (len(ctx.by_file.get(p, [])), p))[:needed]


def r4_duplicate(view: PRView, ctx: Context):
    """Flag the newer PR as a possible duplicate of an older open one."""
    if view.pr.author_is_bot:
        return Skip("bot author")
    candidates = {o.number: o for i in view.linked_issues for o in ctx.by_issue.get(i, [])}
    for path in _probe_files(view, ctx):
        for other in ctx.by_file.get(path, []):
            candidates.setdefault(other.number, other)
    matches = [m for n in sorted(candidates) if (m := _duplicate_match(view, candidates[n], ctx))]
    if not matches:
        return Skip("no similar older PR")
    best = next((m for m in matches if m["shared_issues"]), matches[0])
    best["other_matches"] = [m["duplicate_of"] for m in matches if m is not best]
    return Proposal(
        "R4", view.number, view.head_sha, FLAG_DUPLICATE, "duplicate", best, view.at,
        target_pr=best["duplicate_of"],
    )


def quality_violations(view: PRView) -> list[str]:
    """Objective items from the Pull Request quality criteria."""
    found = []
    if text.is_generic_title(view.title):
        found.append("generic title")
    words = [w for w in text.description_words(view.body) if w not in text.title_words(view.title)]
    if len(words) < config.R5_MIN_DESCRIPTION_WORDS:
        found.append("empty description")
    if any(config.ci_category(c.name) in config.STATIC_CHECK_CATEGORIES for c in view.failed_checks):
        found.append("failing static checks")
    return found


def r5_quality(view: PRView, ctx: Context):
    reason = ineligible(view, ctx)
    if reason:
        return Skip(reason)
    violations = quality_violations(view)
    if not violations:
        return Skip("no violation")
    if any(n.at >= view.last_author_activity for n in view.notes):
        return Skip("already has an unanswered triage note")
    flagged = sorted(
        o.number for o in ctx.by_author[view.pr.author]
        if not o.is_draft and (o.notes or quality_violations(o))
    )
    many = len(flagged) > config.R5_MAX_FLAGGED_PRS
    categories = []
    if "generic title" in violations:
        categories.append("PR title")
    if "empty description" in violations:
        categories.append("PR description")
    if "failing static checks" in violations:
        categories += sorted(
            {config.ci_category(c.name) for c in view.failed_checks} & config.STATIC_CHECK_CATEGORIES
        )
    # Closing is never proposed directly. A maintainer decides in HITL.
    return Proposal(
        "R5", view.number, view.head_sha,
        ROUTE if many else COMMENT,
        None if many else "comment",
        {"violations": violations, "categories": categories, "flagged_prs_by_author": flagged},
        view.at,
    )


def x1_unresponsive_author(view: PRView, ctx: Context):
    """Not in AIP-124. Suggested on the dev list: too many or too fast, then silence."""
    reason = ineligible(view, ctx)
    if reason:
        return Skip(reason)
    unanswered = [
        n for n in view.notes
        if n.at >= view.last_author_activity and view.at - n.at >= config.UNANSWERED_NOTE_GRACE
    ]
    if not unanswered:
        return Skip("no unanswered triage note")
    own = ctx.by_author[view.pr.author]
    open_ready = sum(1 for o in own if not o.is_draft)
    created = sorted(o.pr.created_at for o in own)
    burst = max(
        sum(1 for later in created[i:] if later - start <= config.X1_BURST_WINDOW)
        for i, start in enumerate(created)
    )
    if open_ready <= config.MAX_OPEN_PRS and burst < config.X1_BURST_COUNT:
        return Skip("not too many or too fast")
    return Proposal(
        "X1", view.number, view.head_sha, ROUTE, None,
        {
            "open_non_draft_prs": open_ready,
            "most_opened_within_24h": burst,
            "unanswered_note_at": unanswered[0].at.isoformat(),
        },
        view.at,
    )


RULES = {"R3": r3_ci_failure, "R4": r4_duplicate, "R5": r5_quality, "X1": x1_unresponsive_author}


def evaluate(view: PRView, ctx: Context) -> list[Proposal]:
    """Record every matching rule, highest priority first."""
    results = [rule(view, ctx) for rule in RULES.values()]
    return sorted((r for r in results if isinstance(r, Proposal)), key=lambda p: PRIORITY[p.rule_id])
