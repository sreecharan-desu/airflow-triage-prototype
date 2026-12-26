"""Workflow database, rendering, decisions and the GitHub client guard."""

import sqlite3
from datetime import date

import pytest

from triage_shadow import (
    config,
    db,
    github,
    inbox,
    queries,
    render,
    report,
    sense,
    triage,
)


def node(number=1, **overrides):
    value = {
        "number": number, "title": "Fix bug", "body": "", "state": "OPEN", "isDraft": False,
        "createdAt": "2026-10-01T00:00:00Z", "updatedAt": "2026-10-02T00:00:00Z",
        "closedAt": None, "mergedAt": None, "author": {"login": "contributor", "__typename": "User"},
        "authorAssociation": "NONE", "mergedBy": None, "headRefOid": "abc", "baseRefName": "main",
        "changedFiles": 1, "mergeable": "MERGEABLE", "labels": {"nodes": [{"name": "area:core"}]},
        "closingIssuesReferences": {"nodes": [{"number": 3}]}, "files": {"nodes": [{"path": "a.py"}]},
        "userContentEdits": {"nodes": []},
        "commits": {"nodes": [{"commit": {"oid": "abc", "committedDate": "2026-10-01T00:00:00Z",
                                          "statusCheckRollup": {"state": "FAILURE"}}}]},
        "timelineItems": {"nodes": [
            {"__typename": "IssueComment", "createdAt": "2026-10-01T01:00:00Z",
             "author": {"login": "boring-cyborg", "__typename": "Bot"}, "authorAssociation": "NONE", "body": "hi"},
        ]},
    }
    value.update(overrides)
    return value


SUMMARY = {"taken_at": "2026-10-10T00:00:00+00:00", "window_start": "2026-09-10T00:00:00+00:00",
           "weeks": 4, "open_prs": 1, "closed_prs": 0}
CHECKS = {"abc": [{"name": "Static checks", "conclusion": "FAILURE", "completed_at": "2026-10-01T02:00:00Z"}]}


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("TRIAGE_DB", str(tmp_path / "w.db"))
    with db.connect() as conn:
        db.replace_snapshot(conn, SUMMARY, {1: node()}, CHECKS, sense.commits_of)
    return tmp_path


def test_snapshot_to_proposals_to_decision(workflow):
    first = triage.run()
    assert first["matches_by_rule"] == {"R3": 1, "R5": 1}
    assert triage.run()["new"] == 0  # reruns add nothing
    cases = inbox.load_cases()
    assert [c["subject"].split()[0] for c in cases] == ["R5", "R3"]
    assert cases[0]["subject"] == "R5 PR #1: generic title, empty description, failing static checks"
    assert cases[0]["label"] == "R5 PR #1"
    body = cases[0]["body"]
    assert "[#1](https://github.com/apache/airflow/pull/1) Fix bug" in body
    assert "```markdown\n@contributor" in body
    assert "Nothing is posted automatically" in body
    assert "Fix bug" in body and "Area labels: `area:core`" in body
    assert cases[1]["subject"] == "R3 PR #1: CI failing, no response for 8 days"

    approved = inbox.record_response(cases[0]["proposal_id"], {"chosen_options": ["Approve"], "responded_by_user": {"name": "me"}})
    assert approved["status"] == "approved" and "Nothing has been posted" in approved["rendered"]
    dismissed = inbox.record_response(cases[1]["proposal_id"], {"chosen_options": ["Dismiss"], "params_input": {"note": "flaky", "route_to": None}})
    assert dismissed == {"proposal_id": cases[1]["proposal_id"], "status": "dismissed", "recorded": True, "rendered": ""}
    again = inbox.record_response(cases[0]["proposal_id"], {"chosen_options": ["Dismiss"]})
    assert again["recorded"] is False

    triage.run()
    with db.connect() as conn:
        rows = conn.execute("SELECT decision, decided_by, note FROM decisions ORDER BY id").fetchall()
        assert [tuple(r) for r in rows] == [("approved", "me", ""), ("dismissed", "", "flaky")]
        assert conn.execute("SELECT COUNT(*) FROM proposals WHERE status='pending'").fetchone()[0] == 0


def test_new_head_supersedes_the_proposal(workflow):
    triage.run()
    case = inbox.load_cases()[0]
    with db.connect() as conn:
        db.replace_snapshot(conn, SUMMARY, {1: node(headRefOid="def")}, CHECKS, sense.commits_of)
        result = inbox.record_decision(conn, case["proposal_id"], inbox.APPROVE)
    assert result == {"proposal_id": case["proposal_id"], "status": "superseded", "recorded": False, "rendered": ""}


def test_fixed_pr_supersedes_pending_proposals(workflow):
    triage.run()
    with db.connect() as conn:
        db.replace_snapshot(conn, SUMMARY, {1: node(state="CLOSED")}, CHECKS, sense.commits_of)
    assert triage.run()["superseded"] == 2


def test_triage_needs_a_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("TRIAGE_DB", str(tmp_path / "empty.db"))
    with pytest.raises(RuntimeError, match="pr_sense"):
        triage.run()


def test_window_defaults_to_live(monkeypatch):
    monkeypatch.delenv("TRIAGE_WINDOW_START", raising=False)
    monkeypatch.delenv("TRIAGE_WINDOW_END", raising=False)
    assert config.resolve_window() is None


def test_window_from_dates_weeks_and_environment(monkeypatch):
    monkeypatch.delenv("TRIAGE_WINDOW_START", raising=False)
    monkeypatch.delenv("TRIAGE_WINDOW_END", raising=False)
    day = date.fromisoformat
    assert config.resolve_window("2026-07-01", "2026-08-31") == (day("2026-07-01"), day("2026-08-31"))
    assert config.resolve_window(None, "2026-08-31", 1) == (day("2026-08-25"), day("2026-08-31"))
    monkeypatch.setenv("TRIAGE_WINDOW_END", "2026-08-31")
    monkeypatch.setenv("TRIAGE_WINDOW_START", "2026-08-01")
    assert config.resolve_window() == (day("2026-08-01"), day("2026-08-31"))
    assert config.resolve_window("2026-07-01", None)[0] == day("2026-07-01")


@pytest.mark.parametrize("start, end", [("2026-07-01", None), ("2026-09-01", "2026-08-01"), (None, "soon")])
def test_bad_window_is_rejected(monkeypatch, start, end):
    monkeypatch.delenv("TRIAGE_WINDOW_START", raising=False)
    monkeypatch.delenv("TRIAGE_WINDOW_END", raising=False)
    with pytest.raises(ValueError):
        config.resolve_window(start, end)


def test_past_window_database_is_separate_and_never_triaged(workflow, monkeypatch):
    window = (date(2026, 7, 1), date(2026, 8, 31))
    assert config.history_db_path(*window) != config.db_path()
    past = {**SUMMARY, "window_end": "2026-09-01T00:00:00+00:00"}
    with db.connect() as conn:
        db.replace_snapshot(conn, past, {1: node()}, CHECKS, sense.commits_of)
    with pytest.raises(RuntimeError, match="past window"):
        triage.run()


def test_report_for_missing_past_window_says_what_to_do(workflow):
    with pytest.raises(RuntimeError, match="Run pr_sense"):
        report.run(None, "2026-07-01", "2026-08-31")


def test_older_database_gets_the_new_column(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, taken_at TEXT, "
                "window_start TEXT, weeks INTEGER, open_prs INTEGER, closed_prs INTEGER)")
    old.execute("INSERT INTO snapshots VALUES (1, 't', 's', 8, 1, 1)")
    old.commit()
    old.close()
    with db.connect(path) as conn:
        assert db.latest_snapshot(conn)["window_end"] == "t"


def test_discovery_leaves_out_prs_opened_after_the_window():
    class Client:
        def query(self, text, variables):
            if "search" in text:
                assert "created:<=2026-08-31" in variables["q"]
                return {"search": {"issueCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}}
            nodes = [{"number": n, "createdAt": d, "updatedAt": d, "commits": {"nodes": []}}
                     for n, d in ((1, "2026-08-31T23:00:00Z"), (2, "2026-09-01T00:00:00Z"))]
            return {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}

    found, n_open, _ = sense.discover(Client(), date(2026, 8, 30), date(2026, 8, 31), date(2026, 8, 31))
    assert list(found) == [1] and n_open == 1


def test_render_commands():
    proposal = {"id": 1, "pr": 7, "action": "convert_to_draft", "template": "draft",
                "evidence": {"categories": ["Unit tests"]}}
    out = render.render(proposal, "someone")
    assert "gh pr ready 7 --undo --repo apache/airflow" in out
    assert "<<'TRIAGE_COMMENT_END'" in out
    assert "- :x: **Unit tests**. See [docs](" in out
    assert "Pull Request quality criteria" in out


def test_untrusted_title_cannot_add_markdown():
    shown = render.escape("Fix [x](http://evil) <img src=y> `code`\n# big")
    assert "](" not in shown and "<img" not in shown.replace("\\<", "") and "\n" not in shown


@pytest.mark.parametrize(
    "rule, evidence, reason",
    [
        ("R3", {"hours_without_response": 30}, "CI failing, no response for 30 hours"),
        ("R4", {"duplicate_of": 9}, "may duplicate #9"),
        ("X1", {"open_non_draft_prs": 7}, "unanswered triage note, 7 open PRs"),
    ],
)
def test_subjects(rule, evidence, reason):
    assert render.subject({"rule_id": rule, "pr": 5, "evidence": evidence}) == f"{rule} PR #5: {reason}"


@pytest.mark.parametrize(
    "rule, action, evidence",
    [
        ("R4", "flag_duplicate", {"duplicate_of": 9, "shared_issues": [3], "file_overlap": 0.5,
                                  "title_overlap": 0.2, "same_author": False, "other_matches": [8]}),
        ("R5", "route_to_maintainer", {"violations": ["empty description"], "categories": ["PR description"],
                                       "flagged_prs_by_author": [5, 6]}),
        ("X1", "route_to_maintainer", {"open_non_draft_prs": 7, "most_opened_within_24h": 2,
                                       "unanswered_note_at": "2026-10-01T00:00:00+00:00"}),
    ],
)
def test_case_body_for_every_rule(rule, action, evidence):
    proposal = {"rule_id": rule, "pr": 5, "target_pr": 9, "action": action, "head_sha": "abcdef",
                "template": "duplicate" if rule == "R4" else None, "evidence": evidence,
                "title": "A title", "author": "someone"}
    body = render.case_body(proposal, [], "Other title")
    assert "#### Evidence" in body and "#### Proposed action" in body and "Area labels: none" in body
    assert ("No comment is proposed" in body) == (rule != "R4")


def test_route_target_is_shell_quoted():
    assert "--add-reviewer 'a; rm -rf x'" in render.gh_commands("route_to_maintainer", 7, None, "a; rm -rf x")


def test_missing_token_has_clear_message(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with pytest.raises(github.TokenError, match="GITHUB_TOKEN is not set"):
        github.GitHub()


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code, self._payload, self.headers = status, payload, {}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, *responses):
        self.headers, self.responses, self.calls = {}, list(responses), 0

    def post(self, *args, **kwargs):
        self.calls += 1
        return self.responses.pop(0)


def client(monkeypatch, *responses, sleeps=None):
    monkeypatch.setenv("GITHUB_TOKEN", "not-a-real-token")
    session = FakeSession(*responses)
    return github.GitHub(session, sleep=(sleeps.append if sleeps is not None else lambda s: None)), session


@pytest.mark.parametrize("text", ["mutation { x }", "{ viewer { login } }", "query { a } mutation { b }"])
def test_client_refuses_anything_but_queries(monkeypatch, text):
    gh, session = client(monkeypatch)
    with pytest.raises(github.GitHubError, match="Only GraphQL queries"):
        gh.query(text)
    assert session.calls == 0


def test_client_errors_never_contain_the_token(monkeypatch):
    gh, _ = client(monkeypatch, FakeResponse(401))
    with pytest.raises(github.GitHubError) as error:
        gh.query("query { a }")
    assert "not-a-real-token" not in str(error.value)


def test_client_waits_when_budget_is_low(monkeypatch):
    sleeps = []
    low = {"data": {"rateLimit": {"cost": 1, "remaining": 5, "resetAt": "2099-01-01T00:00:00Z"}}}
    gh, _ = client(monkeypatch, FakeResponse(200, low), sleeps=sleeps)
    gh.query("query { a }")
    assert sleeps and sleeps[0] > 0


def test_all_queries_are_read_only():
    texts = [queries.OPEN_PRS, queries.SEARCH_PRS, queries.TIMELINE_PAGE, queries.pr_batch([1]), queries.check_batch(["ab"])]
    assert all(t.startswith("query") and "mutation" not in t for t in texts)
    with pytest.raises(ValueError):
        queries.check_batch(['x") { }'])


def test_cache_reuses_only_matching_signature(tmp_path):
    cache = github.Cache(tmp_path)
    cache.put("pr", "1", "v1", {"a": 1})
    assert cache.get("pr", "1", "v1") == {"a": 1}
    assert cache.get("pr", "1", "v2") is None


def test_timeouts_split_the_batch():
    def fetch(items):
        if len(items) > 2:
            raise github.QueryTooHeavy("slow")
        return {i: i for i in items}

    assert sense._split_on_timeout(list(range(7)), fetch) == {i: i for i in range(7)}
