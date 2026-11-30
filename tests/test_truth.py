import pytest

from factories import MARKER, at, comment, commit, event, note, pr
from triage_shadow import config, text, truth

PEOPLE = frozenset({"maint"})


def kinds(target):
    return [a.kind for a in truth.maintainer_actions(target, PEOPLE)]


def closed(**overrides):
    overrides.setdefault("state", "CLOSED")
    overrides.setdefault("closed_at", at(10))
    return pr(**overrides)


def test_maintainer_actions():
    target = closed(
        commits=[commit(failed=["Static checks"], failed_at=1)],
        events=[
            note(2),
            event("ConvertToDraftEvent", 3, "maint"),
            event("LabeledEvent", 4, "maint", label=config.LABEL_QUALITY_CLOSE),
            event("ClosedEvent", 10, "maint"),
        ],
    )
    assert kinds(target) == [truth.NOTE, truth.DRAFT, truth.QUALITY_LABEL, truth.CLOSE]
    assert all(a.ci_failing for a in truth.maintainer_actions(target, PEOPLE))


@pytest.mark.parametrize("actor", ["contributor", "stranger"])
def test_actions_by_non_maintainers_do_not_count(actor):
    target = closed(events=[note(2, actor=actor), event("ConvertToDraftEvent", 3, actor), event("ClosedEvent", 10, actor)])
    assert kinds(target) == []


def test_merged_pr_has_no_close_action():
    target = pr(state="MERGED", merged_at=at(10), events=[event("ClosedEvent", 10, "maint")])
    assert kinds(target) == []


@pytest.mark.parametrize(
    "category, expected",
    [
        ("Pre-commit / static checks", {"ci"}),
        ("mypy (type checking)", {"ci"}),
        ("Kubernetes tests", {"ci"}),
        ("Merge conflicts", {"conflicts"}),
        ("Unresolved review comments", {"reviews"}),
        ("PR description", {"text"}),
        ("Multiple flagged PRs", {"flagged"}),
    ],
)
def test_note_categories(category, expected):
    assert text.note_categories(f"- :x: **{category}**. See docs.") == expected


def test_free_form_note_categories():
    body = "The **Static checks** job is failing here, please fix. See the PR quality criteria."
    assert "ci" in text.note_categories(body)
    assert text.note_categories("Thanks, looks good.") == frozenset()


def test_stale_close_note():
    body = f"There has been no activity from the author for over 3 weeks.\n<!-- {config.TRIAGE_MARKER} -->"
    assert "stale" in text.note_categories(body)
    assert text.is_triage_note(body)


def test_strict_matching():
    ci, desc = [truth.maintainer_actions(pr(events=[note(1, c)]), PEOPLE)[0] for c in ("Unit tests", "PR description")]
    assert truth.matches("R3", ci) and not truth.matches("R3", desc)
    assert truth.matches("R5", ci) and truth.matches("R5", desc)
    assert not truth.matches("R4", ci) and not truth.matches("X1", ci)
    assert truth.is_triage_action(ci)


def test_draft_without_failing_ci_is_not_r3():
    (draft,) = truth.maintainer_actions(pr(events=[event("ConvertToDraftEvent", 3, "maint")]), PEOPLE)
    assert not truth.matches("R3", draft) and truth.is_triage_action(draft)


@pytest.mark.parametrize("actor", ["maint", "contributor"])
def test_duplicate_closure(actor):
    target = closed(events=[comment(9, actor, "Closing in favor of #42."), event("ClosedEvent", 10, actor)])
    found = truth.duplicate_closure(target, PEOPLE)
    assert found.refs == {42}
    assert found.by_maintainer == (actor == "maint")
    assert truth.matches("R4", found)


@pytest.mark.parametrize(
    "events",
    [
        [comment(9, "maint", "Closing, not a good fit."), event("ClosedEvent", 10, "maint")],
        [comment(9, "stranger", "Looks like a duplicate."), event("ClosedEvent", 10, "maint")],
        [comment(9, "maint", "> is this a duplicate?\nNo."), event("ClosedEvent", 10, "maint")],
        [comment(9, "maint", f"Avoid duplicated code. {MARKER}"), event("ClosedEvent", 10, "maint")],
        [comment(9, "contributor", "CI log:\n```\nFound duplicate package x\n```"), event("ClosedEvent", 10, "contributor")],
    ],
)
def test_not_a_duplicate_closure(events):
    assert truth.duplicate_closure(closed(events=events), PEOPLE) is None
