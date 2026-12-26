"""Offline demo seed used for UI walkthroughs and recordings."""

import pytest

from triage_shadow import demo, inbox


def test_demo_seed_builds_one_case_per_rule(tmp_path, monkeypatch):
    path = tmp_path / "demo.db"
    summary = demo.seed(path)
    assert summary["matches_by_rule"] == {"R3": 1, "R4": 1, "R5": 1, "X1": 1}
    assert summary["pending"] == 4

    with pytest.raises(FileExistsError, match="--force"):
        demo.seed(path)

    assert demo.seed(path, force=True)["pending"] == 4
    monkeypatch.setenv("TRIAGE_DB", str(path))
    cases = inbox.load_cases()
    assert [c["subject"].split()[0] for c in cases] == ["R4", "R5", "R3", "X1"]
    assert cases[0]["subject"] == "R4 PR #900002: may duplicate #900001"
    assert "demo-contributor" in cases[3]["body"]

    approved = inbox.record_response(
        cases[0]["proposal_id"],
        {"chosen_options": ["Approve"], "responded_by_user": {"name": "demo"}},
    )
    assert (
        approved["status"] == "approved"
        and "gh pr comment 900002" in approved["rendered"]
    )
