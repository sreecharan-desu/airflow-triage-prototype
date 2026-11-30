from datetime import timedelta

import pytest

from factories import at, comment, commit, event, note, pr, run_rule
from triage_shadow import rules

FAILING = "CI image checks / Static checks"
TESTS = "Postgres tests: core / DB-core:Postgres"


def is_proposal(result):
    return isinstance(result, rules.Proposal)


# --- R3 ---


def failing_pr(**overrides):
    overrides.setdefault("commits", [commit(failed=[TESTS], failed_at=1)])
    return pr(**overrides)


def test_r3_fires_after_grace():
    result = run_rule(rules.r3_ci_failure, failing_pr(), 50)
    assert (result.action, result.template) == (rules.COMMENT, "comment")
    assert result.evidence["categories"] == ["Other failing CI checks"]
    assert result.evidence["hours_without_response"] == 49
    assert result.head_sha == "aaa"


def test_r3_summary_job_adds_no_category_of_its_own():
    both = failing_pr(commits=[commit(failed=["CI passed", FAILING])])
    assert run_rule(rules.r3_ci_failure, both, 60).evidence["categories"] == ["Pre-commit / static checks"]
    alone = failing_pr(commits=[commit(failed=["CI passed"])])
    assert run_rule(rules.r3_ci_failure, alone, 60).evidence["categories"] == ["Other failing CI checks"]


def test_r3_second_note_proposes_draft():
    target = failing_pr(commits=[commit("old"), commit("new", 20, [TESTS], 21)], events=[note(2)])
    result = run_rule(rules.r3_ci_failure, target, 80)
    assert (result.action, result.template) == (rules.CONVERT_TO_DRAFT, "draft")


@pytest.mark.parametrize(
    "overrides, hours, reason",
    [
        ({}, 48, "grace period not over"),
        ({"commits": [commit()]}, 200, "no failed check on head"),
        ({"commits": [commit(failed=["Mergeable"])]}, 200, "no failed check on head"),
        ({"commits": [commit(failed=[TESTS], failed_at=300)]}, 200, "no failed check on head"),
        ({"is_draft": True}, 200, "draft"),
        ({"author_is_bot": True}, 200, "bot author"),
        ({"author_association": "MEMBER"}, 200, "maintainer author"),
        ({"author": "maint"}, 200, "maintainer author"),
        ({"events": [comment(40, "contributor", "looking into it")]}, 60, "grace period not over"),
        ({"events": [note(3)]}, 200, "head already has a triage note"),
    ],
)
def test_r3_negative(overrides, hours, reason):
    assert run_rule(rules.r3_ci_failure, failing_pr(**overrides), hours) == rules.Skip(reason)


def test_r3_new_push_resets_the_clock():
    target = pr(commits=[commit("old", 0, [TESTS]), commit("new", 60, [TESTS], 61)])
    assert not is_proposal(run_rule(rules.r3_ci_failure, target, 70))
    assert is_proposal(run_rule(rules.r3_ci_failure, target, 110))


def test_r3_reply_from_someone_else_is_not_a_response():
    target = failing_pr(events=[comment(40, "passerby", "same here")])
    assert is_proposal(run_rule(rules.r3_ci_failure, target, 60))


def test_r3_custom_grace():
    ctx_hours = 30
    short = lambda view, ctx: rules.r3_ci_failure(view, ctx, timedelta(hours=24))
    assert is_proposal(run_rule(short, failing_pr(), ctx_hours))


# --- R4 ---


def test_r4_shared_issue_flags_the_newer_pr():
    old = pr(1, body="Fix the retry path. closes: #100", author="a")
    new = pr(2, body="Another approach. Fixes #100", author="b", files=frozenset({"x.py"}))
    result = run_rule(rules.r4_duplicate, new, 5, [old])
    assert (result.action, result.target_pr) == (rules.FLAG_DUPLICATE, 1)
    assert result.evidence["shared_issues"] == [100]
    assert result.evidence["same_author"] is False
    assert not is_proposal(run_rule(rules.r4_duplicate, old, 5, [new]))


def test_r4_same_files_and_title():
    result = run_rule(rules.r4_duplicate, pr(2, author="b"), 5, [pr(1)])
    assert result.evidence["signal"] == "same files and similar title"


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": "Document the Helm chart values"},
        {"files": frozenset({"docs/index.rst"})},
        {"base_ref": "v3-3-test"},
        {"files_complete": False},
        {"author_is_bot": True},
    ],
)
def test_r4_negative(overrides):
    new = pr(2, **overrides)
    assert not is_proposal(run_rule(rules.r4_duplicate, new, 5, [pr(1)]))


def test_r4_ignores_tracking_issues_and_mentions():
    body = "Part of the cleanup. closes: #7"
    group = [pr(n, body=body, title=f"Clean module number{n} now", files=frozenset({f"{n}.py"})) for n in range(1, 7)]
    assert not is_proposal(run_rule(rules.r4_duplicate, group[-1], 5, group[:-1]))
    related = [pr(n, body="related: #7", title=f"Thing {n}x", files=frozenset({f"{n}.py"})) for n in (1, 2)]
    assert not is_proposal(run_rule(rules.r4_duplicate, related[1], 5, related[:1]))


def test_r4_overlap_found_among_many_files():
    shared = {f"src/{i}.py" for i in range(9)}
    old = pr(1, files=frozenset(shared | {"old.py"}))
    new = pr(2, files=frozenset(shared | {"aaa_new.py"}))
    assert run_rule(rules.r4_duplicate, new, 5, [old]).target_pr == 1


def test_r4_closed_pr_is_not_a_duplicate_target():
    old = pr(1, events=[event("ClosedEvent", 2, "a")], state="CLOSED", closed_at=at(2))
    assert not is_proposal(run_rule(rules.r4_duplicate, pr(2), 5, [old]))


# --- R5 ---

TEMPLATE_ONLY = """<!--
Thank you for contributing! Please describe your change here.
-->

---

##### Checklist
- [ ] Yes
- [x] No

closes: #12
"""


@pytest.mark.parametrize(
    "overrides, violation",
    [
        ({"title": "Fix bug"}, "generic title"),
        ({"title": "Fixes #12345"}, "generic title"),
        ({"title": "Changes"}, "generic title"),
        ({"body": ""}, "empty description"),
        ({"body": TEMPLATE_ONLY}, "empty description"),
        ({"body": "Retry connection check in scheduler"}, "empty description"),
        ({"commits": [commit(failed=[FAILING])]}, "failing static checks"),
    ],
)
def test_r5_violations(overrides, violation):
    result = run_rule(rules.r5_quality, pr(**overrides), 5)
    assert result.evidence["violations"] == [violation]
    assert result.action == rules.COMMENT
    assert result.evidence["categories"]


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"commits": [commit(failed=[TESTS])]},
        {"body": "", "is_draft": True},
        {"body": "", "author_association": "COLLABORATOR"},
        {"body": "", "events": [note(2, "PR description")]},
    ],
)
def test_r5_negative(overrides):
    assert not is_proposal(run_rule(rules.r5_quality, pr(**overrides), 5))


def test_r5_uses_the_description_of_that_time():
    target = pr(body_versions=[(at(0), "contributor", ""), (at(10), "contributor", "A real long description of this change.")])
    assert is_proposal(run_rule(rules.r5_quality, target, 5))
    assert not is_proposal(run_rule(rules.r5_quality, target, 11))


def test_r5_many_flagged_prs_go_to_a_maintainer():
    flagged = [pr(n, body="", title=f"Change number {n}") for n in range(1, 5)]
    result = run_rule(rules.r5_quality, flagged[0], 5, flagged[1:])
    assert (result.action, result.template) == (rules.ROUTE, None)
    assert result.evidence["flagged_prs_by_author"] == [1, 2, 3, 4]


# --- X1 ---


def busy_author(count=6, spacing=48):
    first = pr(1, events=[note(2)])
    rest = [pr(n, created_at=at(n * spacing), commits=[commit(f"c{n}", n * spacing)]) for n in range(2, count + 1)]
    return first, rest


def test_x1_too_many_open_and_unanswered():
    first, rest = busy_author()
    result = run_rule(rules.x1_unresponsive_author, first, 400, rest)
    assert result.action == rules.ROUTE
    assert result.evidence["open_non_draft_prs"] == 6


def test_x1_burst_counts_even_under_the_limit():
    first, rest = busy_author(count=5, spacing=1)
    assert is_proposal(run_rule(rules.x1_unresponsive_author, first, 400, rest))


def test_x1_negative():
    first, rest = busy_author()
    assert run_rule(rules.x1_unresponsive_author, first, 100, rest) == rules.Skip("no unanswered triage note")
    few_first, few = busy_author(count=3)
    assert run_rule(rules.x1_unresponsive_author, few_first, 400, few) == rules.Skip("not too many or too fast")
    answered = pr(1, events=[note(2), comment(3, "contributor", "done")])
    assert not is_proposal(run_rule(rules.x1_unresponsive_author, answered, 400, rest))


def test_evaluate_records_every_match_in_priority_order():
    old = pr(1, body="closes: #5", author="other")
    new = pr(2, body="closes: #5", commits=[commit(failed=[FAILING])])
    from factories import context

    ctx = context([old, new], 60)
    assert [p.rule_id for p in rules.evaluate(ctx.views[2], ctx)] == ["R4", "R5", "R3"]
