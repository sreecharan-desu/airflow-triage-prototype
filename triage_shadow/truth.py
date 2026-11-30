"""Ground truth: what maintainers actually did on a PR."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from triage_shadow import config, text
from triage_shadow.model import PR

NOTE = "triage_note"
DRAFT = "converted_to_draft"
CLOSE = "closed_unmerged"
QUALITY_LABEL = "quality_label"
DUPLICATE = "closed_as_duplicate"

DUPLICATE_WORDS = re.compile(
    r"\bduplicat\w*|\bsupersed\w*|\bin favou?r of\b|\bcovered (?:by|in)\b|"
    r"\balready (?:been )?(?:fixed|addressed|merged|handled|done)\b|\breplaced (?:by|with)\b",
    re.I,
)
DUPLICATE_COMMENT_BEFORE = timedelta(days=3)  # [prototype] how close to the close event
DUPLICATE_COMMENT_AFTER = timedelta(days=1)  # [prototype]


@dataclass(frozen=True)
class Action:
    pr: int
    at: datetime
    kind: str
    actor: str
    categories: frozenset = frozenset()
    refs: frozenset = frozenset()  # other PRs named in a duplicate comment
    by_maintainer: bool = True
    ci_failing: bool = False  # head had a failed check when the action happened


def _head_failing(pr: PR, at: datetime) -> bool:
    head = None
    for commit in pr.commits:
        if commit.seen_at > at:
            break
        head = commit
    return bool(head) and any(c.completed_at <= at for c in head.failed)


def duplicate_closure(pr: PR, maintainers: frozenset) -> Action | None:
    """A PR closed without merge where a maintainer or the author says it is a duplicate."""
    if pr.state != "CLOSED" or pr.merged_at:
        return None
    closes = [e for e in pr.events if e.kind == "ClosedEvent"]
    if not closes:
        return None
    close = closes[-1]
    refs, found = set(), False
    for event in pr.events:
        if event.kind == "MarkedAsDuplicateEvent":
            found = True
        if event.kind not in ("IssueComment", "PullRequestReview") or event.actor_is_bot:
            continue
        if event.actor != pr.author and event.actor not in maintainers:
            continue
        if not close.at - DUPLICATE_COMMENT_BEFORE <= event.at <= close.at + DUPLICATE_COMMENT_AFTER:
            continue
        body = text.prose(event.data.get("body", ""))
        # Long triage notes mention these words in passing.
        if text.is_triage_note(body) or not DUPLICATE_WORDS.search(body):
            continue
        found = True
        refs.update(int(n) for n in text.PR_REF.findall(body) if int(n) != pr.number)
    if not found:
        return None
    return Action(
        pr.number, close.at, DUPLICATE, close.actor or "", refs=frozenset(refs),
        by_maintainer=close.actor in maintainers and close.actor != pr.author,
    )


def maintainer_actions(pr: PR, maintainers: frozenset) -> list[Action]:
    """Triage actions on a PR by a maintainer who is not its author."""

    def counts(actor):
        return actor in maintainers and actor != pr.author

    actions = []
    for note in pr.all_notes:
        if counts(note.actor):
            actions.append(
                Action(pr.number, note.at, NOTE, note.actor, note.categories,
                       ci_failing=_head_failing(pr, note.at))
            )
    for event in pr.events:
        if event.actor_is_bot or not counts(event.actor):
            continue
        kind = None
        if event.kind == "ConvertToDraftEvent":
            kind = DRAFT
        elif event.kind == "ClosedEvent" and not pr.merged_at:
            kind = CLOSE
        elif event.kind == "LabeledEvent" and event.data["label"] == config.LABEL_QUALITY_CLOSE:
            kind = QUALITY_LABEL
        if kind:
            actions.append(
                Action(pr.number, event.at, kind, event.actor, ci_failing=_head_failing(pr, event.at))
            )
    duplicate = duplicate_closure(pr, maintainers)
    if duplicate:
        actions.append(duplicate)
    return sorted(actions, key=lambda a: (a.at, a.kind))


def matches(rule_id: str, action: Action) -> bool:
    """Strict test: does this action show the same concern as the rule?"""
    if not action.by_maintainer and rule_id != "R4":
        return False
    if rule_id == "R3":
        return (action.kind == NOTE and "ci" in action.categories) or (
            action.kind == DRAFT and action.ci_failing
        )
    if rule_id == "R4":
        return action.kind == DUPLICATE
    if rule_id == "R5":
        # Static checks are part of the quality criteria, so CI notes count too.
        return action.kind == QUALITY_LABEL or (
            action.kind == NOTE and bool(action.categories & {"text", "ci"})
        )
    if rule_id == "X1":
        return action.kind == QUALITY_LABEL or (
            action.kind == NOTE and bool(action.categories & {"flagged", "stale"})
        )
    raise ValueError(rule_id)


def is_triage_action(action: Action) -> bool:
    """Lenient test: any maintainer triage step at all."""
    return action.by_maintainer and action.kind in (NOTE, DRAFT, CLOSE, QUALITY_LABEL)
