from factories import at, comment, commit, event, note, pr
from triage_shadow import model, text


def test_view_replays_state():
    target = pr(
        state="CLOSED", closed_at=at(30), title="New title here", labels=frozenset({"late"}),
        events=[
            event("ConvertToDraftEvent", 5, "maint"),
            event("RenamedTitleEvent", 6, "contributor", previous="Old title here", current="New title here"),
            event("ReadyForReviewEvent", 10, "contributor"),
            event("LabeledEvent", 20, "maint", label="late"),
            event("ClosedEvent", 30, "maint"),
        ],
    )
    early = model.view_at(target, at(1))
    assert (early.is_draft, early.title) == (False, "Old title here")
    assert model.view_at(target, at(7)).is_draft
    assert target.labels_at(at(1)) == frozenset()
    assert model.view_at(target, at(31)) is None
    assert model.view_at(target, at(-1)) is None


def test_view_never_sees_the_future():
    target = pr(
        commits=[commit("a", 0, ["Static checks"], 4), commit("b", 10)],
        events=[comment(8, "contributor", "hi"), note(9)],
    )
    before = model.view_at(target, at(2))
    assert before.failed_checks == [] and before.events == [] and before.notes == []
    assert before.head_sha == "a"
    assert [c.name for c in model.view_at(target, at(5)).failed_checks] == ["Static checks"]
    assert model.view_at(target, at(11)).head_sha == "b"


def test_force_push_time_decides_when_a_commit_appears():
    target = pr(
        commits=[commit("a", 0), commit("b", 1)],
        events=[event("HeadRefForcePushedEvent", 20, "contributor", afterCommit="b", beforeCommit="a")],
    )
    assert model.view_at(target, at(10)).head_sha == "a"
    assert model.view_at(target, at(21)).head_sha == "b"


def test_fold_in_description_is_a_note_and_not_the_description():
    fold = (
        "<!-- pr-triage-fold: triaged=2026-10-01T05:00:00Z head=abc action=comment -->\n"
        "> **Maintainer triage note**\n> - :x: **Pre-commit / static checks**. See [docs](u).\n"
        "<!-- /pr-triage-fold -->"
    )
    target = pr(
        body=fold,
        body_versions=[(at(0), "contributor", ""), (at(5), "maint", fold)],
    )
    (found,) = target.all_notes
    assert (found.at, found.actor, found.categories) == (at(5), "maint", frozenset({"ci"}))
    assert text.description_words(model.view_at(target, at(6)).body) == ()


def test_quoted_marker_is_not_a_note():
    quoted = comment(3, "someone", "> see our Pull Request quality criteria\n\nDone!")
    assert pr(events=[quoted]).all_notes == []


def test_linked_issues_ignore_template_comments():
    body = "<!-- closes: #1 -->\ncloses: #2\nrelated: #3\nFixes https://github.com/apache/airflow/issues/4"
    assert text.linked_issues(body) == {2, 4}


def test_maintainers_include_mergers():
    prs = [pr(1, merged_by="merger"), pr(2, events=[note(1, actor="triager")])]
    assert model.maintainers(prs) == {"merger", "triager"}
