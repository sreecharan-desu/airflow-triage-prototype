"""pr_triage logic: apply the rules to the latest snapshot and store proposals."""

import json
import logging
from collections import Counter

from triage_shadow import db, model, rules

log = logging.getLogger(__name__)


def save_proposals(conn, proposals: list[rules.Proposal]) -> dict:
    """Store new proposals and retire pending ones that no longer match."""
    current = set()
    new = 0
    for p in proposals:
        key = (p.rule_id, p.pr, p.head_sha, p.target_pr)
        current.add(key)
        cursor = conn.execute(
            "INSERT OR IGNORE INTO proposals "
            "(rule_id, pr, head_sha, action, template, target_pr, evidence, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (p.rule_id, p.pr, p.head_sha, p.action, p.template, p.target_pr,
             json.dumps(p.evidence), p.created_at.isoformat()),
        )
        if cursor.rowcount:
            new += 1
        else:
            # Same case seen again: refresh the evidence, or revive it if it came back.
            conn.execute(
                "UPDATE proposals SET action=?, template=?, evidence=?, status='pending' "
                "WHERE rule_id=? AND pr=? AND head_sha=? AND target_pr=? "
                "AND status IN ('pending','superseded')",
                (p.action, p.template, json.dumps(p.evidence), *key),
            )
    stale = [
        row["id"]
        for row in conn.execute("SELECT * FROM proposals WHERE status='pending'")
        if (row["rule_id"], row["pr"], row["head_sha"], row["target_pr"]) not in current
    ]
    conn.executemany("UPDATE proposals SET status='superseded' WHERE id=?", [(i,) for i in stale])
    return {"new": new, "superseded": len(stale)}


def evaluate_snapshot(prs: list[model.PR], at) -> list[rules.Proposal]:
    views = [v for pr in prs if (v := model.view_at(pr, at, live=True))]
    ctx = rules.Context.build(views, model.maintainers(prs))
    return [p for view in views for p in rules.evaluate(view, ctx)]


def run() -> dict:
    with db.connect() as conn:
        snapshot = db.latest_snapshot(conn)
        if snapshot["window_end"] != snapshot["taken_at"]:
            raise RuntimeError("This database holds a past window. It is for backtests only, not triage.")
        proposals = evaluate_snapshot(model.load(conn), model.parse_time(snapshot["taken_at"]))
        summary = save_proposals(conn, proposals)
        summary["snapshot_id"] = snapshot["id"]
        summary["matches_by_rule"] = dict(sorted(Counter(p.rule_id for p in proposals).items()))
        summary["pending"] = conn.execute("SELECT COUNT(*) FROM proposals WHERE status='pending'").fetchone()[0]
    log.info("triage finished: %s", summary)
    return summary
