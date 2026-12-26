"""Small offline demo database for showing the workflow UI without a token.

The PRs here are synthetic. They are not fetched from GitHub, never touch the
network, and must not be used for a backtest. `scripts/seed_demo.py` is the
command line wrapper.
"""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from triage_shadow import config, db, sense, triage

MARKER = (
    "[Pull Request quality criteria](https://github.com/apache/airflow/blob/main/"
    "contributing-docs/05_pull_requests.rst#pull-request-quality-criteria)"
)
GOOD_BODY = "Retry the connection check when the scheduler loses its database session."
DEMO_AUTHOR = "demo-contributor"


def _iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _commit(sha: str, when: datetime, rollup: str = "SUCCESS") -> dict:
    return {
        "oid": sha,
        "committedDate": _iso(when),
        "statusCheckRollup": {"state": rollup},
    }


def _comment(
    when: datetime, actor: str, body: str, association: str = "COLLABORATOR"
) -> dict:
    return {
        "__typename": "IssueComment",
        "createdAt": _iso(when),
        "author": {"login": actor, "__typename": "User"},
        "authorAssociation": association,
        "body": body,
    }


def _node(
    number: int,
    title: str,
    body: str,
    author: str,
    created: datetime,
    *,
    files: tuple[str, ...],
    sha: str,
    committed: datetime,
    rollup: str = "SUCCESS",
    issue: int | None = None,
    labels: tuple[str, ...] = ("area:core",),
    timeline: tuple[dict, ...] = (),
) -> dict:
    return {
        "number": number,
        "title": title,
        "body": body,
        "state": "OPEN",
        "isDraft": False,
        "createdAt": _iso(created),
        "updatedAt": _iso(committed),
        "closedAt": None,
        "mergedAt": None,
        "author": {"login": author, "__typename": "User"},
        "authorAssociation": "NONE",
        "mergedBy": None,
        "headRefOid": sha,
        "baseRefName": "main",
        "changedFiles": len(files),
        "mergeable": "MERGEABLE",
        "labels": {"nodes": [{"name": name} for name in labels]},
        "closingIssuesReferences": {"nodes": [{"number": issue}] if issue else []},
        "files": {"nodes": [{"path": path} for path in files]},
        "userContentEdits": {"nodes": []},
        "commits": {"nodes": [{"commit": _commit(sha, committed, rollup)}]},
        "timelineItems": {"nodes": list(timeline)},
    }


def snapshot(now: datetime | None = None) -> tuple[dict, dict, dict]:
    """Return (summary, pulls, checks) for ten sample open PRs."""
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    day = timedelta(days=1)
    pulls: dict[int, dict] = {}
    checks: dict[str, list[dict]] = {}

    # R4: two open PRs that close the same issue and edit the same files.
    pulls[900001] = _node(
        900001,
        "Retry scheduler health checks",
        "Closes #990001\n\nRetry the scheduler health check when the database session drops.",
        "demo-contributor-a",
        now - 10 * day,
        files=(
            "airflow-core/src/airflow/jobs/scheduler_job_runner.py",
            "tests/unit/jobs/test_scheduler_job.py",
        ),
        sha="a" * 40,
        committed=now - 9 * day,
        issue=990001,
    )
    pulls[900002] = _node(
        900002,
        "Retry scheduler health checks",
        "Closes #990001\n\nThis follows up on the scheduler health check retry work.",
        "demo-contributor-b",
        now - 2 * day,
        files=(
            "airflow-core/src/airflow/jobs/scheduler_job_runner.py",
            "tests/unit/jobs/test_scheduler_job.py",
        ),
        sha="b" * 40,
        committed=now - day,
        issue=990001,
    )

    # R5: generic title, empty description and failing static checks.
    sha_r5 = "c" * 40
    pulls[900003] = _node(
        900003,
        "Fix bug",
        "<!-- Describe the change and why it is needed. -->",
        "demo-contributor-c",
        now - 6 * day,
        files=("airflow-core/src/airflow/models/dag.py",),
        sha=sha_r5,
        committed=now - 3 * day,
        rollup="FAILURE",
    )
    checks[sha_r5] = [
        {
            "name": "Static checks",
            "conclusion": "FAILURE",
            "completed_at": _iso(now - 2 * timedelta(hours=1)),
        }
    ]

    # R3: CI failing for more than 48 hours with no author response.
    sha_r3 = "d" * 40
    pulls[900004] = _node(
        900004,
        "Add retry budget to scheduler job",
        "Retry the connection check when the scheduler loses its database session.",
        "demo-contributor-d",
        now - 7 * day,
        files=("airflow-core/src/airflow/jobs/scheduler_job_runner.py",),
        sha=sha_r3,
        committed=now - 4 * day,
        rollup="FAILURE",
    )
    checks[sha_r3] = [
        {
            "name": "Unit tests",
            "conclusion": "FAILURE",
            "completed_at": _iso(now - 3 * day),
        }
    ]

    # X1: one author with six open PRs and an unanswered triage note.
    note_body = (
        f"@{DEMO_AUTHOR} Please see our {MARKER}.\n\n"
        "- :x: **Unit tests**. See [docs](https://github.com/apache/airflow/blob/main/contributing-docs/09_testing.rst)."
    )
    for index in range(6):
        number = 900005 + index
        sha = f"{index + 1:x}" * 40
        timeline = (
            (_comment(now - 10 * day, "demo-maintainer", note_body),)
            if index == 0
            else ()
        )
        pulls[number] = _node(
            number,
            f"Improve scheduler unit test coverage part {index + 1}",
            "Add focused tests for scheduler job retry handling and connection cleanup.",
            DEMO_AUTHOR,
            now - 12 * day,
            files=(f"tests/unit/jobs/test_scheduler_retry_{index + 1}.py",),
            sha=sha,
            committed=now - 11 * day,
            labels=("area:core", "tests"),
            timeline=timeline,
        )

    summary = {
        "taken_at": now.isoformat(),
        "window_start": (now - timedelta(weeks=8)).isoformat(),
        "weeks": 8,
        "open_prs": len(pulls),
        "closed_prs": 0,
    }
    return summary, pulls, checks


def seed(
    path: Path | str | None = None, force: bool = False, now: datetime | None = None
) -> dict:
    """Write a fresh demo workflow database with four pending proposals."""
    path = Path(path) if path else config.db_path()
    if path.exists():
        if not force:
            raise FileExistsError(
                f"{path} exists; pass force=True or --force to replace it"
            )
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    summary, pulls, checks = snapshot(now)
    with db.connect(path) as conn:
        db.replace_snapshot(conn, summary, pulls, checks, sense.commits_of)
    previous = os.environ.get("TRIAGE_DB")
    os.environ["TRIAGE_DB"] = str(path)
    try:
        return triage.run()
    finally:
        if previous is None:
            os.environ.pop("TRIAGE_DB", None)
        else:
            os.environ["TRIAGE_DB"] = previous
