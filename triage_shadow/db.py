"""The workflow database. Separate from the Airflow metadata database."""

import json
import sqlite3
from contextlib import contextmanager

from triage_shadow import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  taken_at TEXT NOT NULL, window_start TEXT NOT NULL, weeks INTEGER NOT NULL,
  open_prs INTEGER NOT NULL, closed_prs INTEGER NOT NULL,
  window_end TEXT
);
CREATE TABLE IF NOT EXISTS pulls (
  number INTEGER PRIMARY KEY, title TEXT, body TEXT, state TEXT, is_draft INTEGER,
  author TEXT, author_is_bot INTEGER, author_association TEXT,
  created_at TEXT, updated_at TEXT, closed_at TEXT, merged_at TEXT, merged_by TEXT,
  head_sha TEXT, base_ref TEXT, changed_files INTEGER, mergeable TEXT
);
CREATE TABLE IF NOT EXISTS events (
  pr INTEGER, at TEXT, kind TEXT, actor TEXT, actor_is_bot INTEGER,
  actor_association TEXT, data TEXT
);
CREATE INDEX IF NOT EXISTS events_pr ON events (pr);
CREATE TABLE IF NOT EXISTS body_versions (pr INTEGER, edited_at TEXT, editor TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS commits (pr INTEGER, sha TEXT, committed_at TEXT, rollup TEXT);
CREATE TABLE IF NOT EXISTS checks (sha TEXT, name TEXT, conclusion TEXT, completed_at TEXT);
CREATE INDEX IF NOT EXISTS checks_sha ON checks (sha);
CREATE TABLE IF NOT EXISTS files (pr INTEGER, path TEXT);
CREATE TABLE IF NOT EXISTS labels (pr INTEGER, name TEXT);
CREATE TABLE IF NOT EXISTS linked_issues (pr INTEGER, issue INTEGER);

CREATE TABLE IF NOT EXISTS proposals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rule_id TEXT NOT NULL, pr INTEGER NOT NULL, head_sha TEXT NOT NULL,
  action TEXT NOT NULL, template TEXT, target_pr INTEGER NOT NULL DEFAULT 0,
  evidence TEXT NOT NULL, created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  UNIQUE (rule_id, pr, head_sha, target_pr)
);
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  proposal_id INTEGER NOT NULL UNIQUE REFERENCES proposals (id),
  decision TEXT NOT NULL, decided_by TEXT, note TEXT, route_to TEXT,
  rendered TEXT, decided_at TEXT NOT NULL
);
"""

SNAPSHOT_TABLES = ("pulls", "events", "body_versions", "commits", "checks", "files", "labels", "linked_issues")


@contextmanager
def connect(path=None):
    path = path or config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=60)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        with conn:  # commit on success, roll back on error
            yield conn
    finally:
        conn.close()


def _migrate(conn) -> None:
    """Add columns that older workflow databases do not have."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(snapshots)")}
    if "window_end" not in columns:
        conn.execute("ALTER TABLE snapshots ADD COLUMN window_end TEXT")


def _login(actor) -> str | None:
    return actor["login"] if actor else None


def _is_bot(actor) -> int:
    if not actor:
        return 0
    login = actor["login"]
    return int(actor.get("__typename") == "Bot" or login.endswith("[bot]") or login in config.BOT_LOGINS)


def _event_rows(number: int, node: dict):
    for item in node["timelineItems"]["nodes"]:
        kind = item.get("__typename")
        # A pending review has no createdAt that matters to anyone else.
        if not kind or item.get("state") == "PENDING":
            continue
        actor = item.get("author") if "author" in item else item.get("actor")
        data = {}
        if "body" in item:
            data["body"] = item["body"]
        if "label" in item:
            data["label"] = item["label"]["name"]
        if "currentTitle" in item:
            data["previous"], data["current"] = item["previousTitle"], item["currentTitle"]
        for key in ("beforeCommit", "afterCommit"):
            if item.get(key):
                data[key] = item[key]["oid"]
        yield (
            number, item["createdAt"], kind, _login(actor), _is_bot(actor),
            item.get("authorAssociation"), json.dumps(data),
        )


def replace_snapshot(conn, summary: dict, pulls: dict, checks: dict, commits_of) -> int:
    """Swap in a new PR snapshot. Proposals and decisions are kept."""
    for table in SNAPSHOT_TABLES:
        conn.execute(f"DELETE FROM {table}")
    for number, node in sorted(pulls.items()):
        author = node.get("author")
        conn.execute(
            f"INSERT INTO pulls VALUES ({','.join('?' * 17)})",
            (
                number, node["title"], node["body"], node["state"], int(node["isDraft"]),
                _login(author) or "ghost", _is_bot(author), node["authorAssociation"],
                node["createdAt"], node["updatedAt"], node["closedAt"], node["mergedAt"],
                _login(node.get("mergedBy")), node["headRefOid"], node["baseRefName"],
                node["changedFiles"], node["mergeable"],
            ),
        )
        conn.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?)", _event_rows(number, node))
        conn.executemany(
            "INSERT INTO body_versions VALUES (?,?,?,?)",
            [
                (number, e["editedAt"], _login(e.get("editor")), e["diff"])
                for e in node["userContentEdits"]["nodes"]
                if e.get("diff") is not None
            ],
        )
        conn.executemany(
            "INSERT INTO commits VALUES (?,?,?,?)",
            [
                (number, c["oid"], c["committedDate"], (c.get("statusCheckRollup") or {}).get("state"))
                for c in commits_of(node)
            ],
        )
        conn.executemany(
            "INSERT INTO files VALUES (?,?)",
            [(number, f["path"]) for f in (node.get("files") or {}).get("nodes", [])],
        )
        conn.executemany(
            "INSERT INTO labels VALUES (?,?)", [(number, l["name"]) for l in node["labels"]["nodes"]]
        )
        conn.executemany(
            "INSERT INTO linked_issues VALUES (?,?)",
            [(number, i["number"]) for i in node["closingIssuesReferences"]["nodes"]],
        )
    for sha, runs in checks.items():
        conn.executemany(
            "INSERT INTO checks VALUES (?,?,?,?)",
            [(sha, r["name"], r["conclusion"], r["completed_at"]) for r in runs],
        )
    cursor = conn.execute(
        "INSERT INTO snapshots (taken_at, window_start, weeks, open_prs, closed_prs, window_end) "
        "VALUES (?,?,?,?,?,?)",
        (
            *(summary[k] for k in ("taken_at", "window_start", "weeks", "open_prs", "closed_prs")),
            summary.get("window_end", summary["taken_at"]),
        ),
    )
    return cursor.lastrowid


def latest_snapshot(conn) -> dict:
    row = conn.execute("SELECT * FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        raise RuntimeError("No snapshot in the workflow database. Run the pr_sense Dag first.")
    snapshot = dict(row)
    snapshot["window_end"] = snapshot["window_end"] or snapshot["taken_at"]
    return snapshot
