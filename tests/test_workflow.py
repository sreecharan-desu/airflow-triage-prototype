"""Workflow database, rendering, decisions and the GitHub client guard."""

import pytest

from factories import at, commit, pr
from triage_shadow import db, github, inbox, queries, render, sense, triage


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
    assert "gh pr comment 1 --repo apache/airflow" in cases[0]["body"]

    approved = inbox.record_response(cases[0]["proposal_id"], {"chosen_options": ["Approve"], "responded_by_user": {"name": "me"}})
    assert approved["status"] == "approved" and "Nothing has been posted" in approved["rendered"]
    dismissed = inbox.record_response(cases[1]["proposal_id"], {"chosen_options": ["Dismiss"], "params_input": {"note": "flaky"}})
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


def test_render_commands():
    proposal = {"id": 1, "pr": 7, "action": "convert_to_draft", "template": "draft",
                "evidence": {"categories": ["Unit tests"]}}
    out = render.render(proposal, "someone")
    assert "gh pr ready 7 --undo --repo apache/airflow" in out
    assert "<<'TRIAGE_COMMENT_END'" in out
    assert "- :x: **Unit tests**. See [docs](" in out
    assert "Pull Request quality criteria" in out


def test_route_target_is_shell_quoted():
    assert "--add-reviewer 'a; rm -rf x'" in render.gh_commands("route_to_maintainer", 7, None, "a; rm -rf x")


def test_missing_token_has_clear_message(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with pytest.raises(github.GitHubError, match="GITHUB_TOKEN is not set"):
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
