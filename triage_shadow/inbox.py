"""triage_inbox logic: show pending proposals and record what a maintainer decided."""

import json
import logging
from datetime import datetime, timezone

from triage_shadow import config, db, render, rules

log = logging.getLogger(__name__)

APPROVE = "Approve"
DISMISS = "Dismiss"
ROUTE = "Route to maintainer"
OPTIONS = [APPROVE, DISMISS, ROUTE]
STATUS = {APPROVE: "approved", DISMISS: "dismissed", ROUTE: "routed"}


def _row_to_proposal(row) -> dict:
    proposal = dict(row)
    proposal["evidence"] = json.loads(proposal["evidence"])
    return proposal


def pending_cases(conn, limit: int = config.INBOX_BATCH) -> list[dict]:
    """Subject and Markdown body for each pending proposal, most urgent first."""
    rows = conn.execute(
        "SELECT p.*, u.title, u.author FROM proposals p JOIN pulls u ON u.number = p.pr "
        "WHERE p.status = 'pending'"
    ).fetchall()
    # Newest PRs first inside each rule, they are the ones most likely to still matter.
    rows.sort(key=lambda r: (rules.PRIORITY[r["rule_id"]], -r["pr"]))
    cases = []
    for row in rows[:limit]:
        p = _row_to_proposal(row)
        preview = render.render(p, p["author"])
        # PR titles are untrusted, keep them from being read as Markdown.
        title = p["title"].replace("`", "'")
        body = (
            f"**{rules.RULE_NAMES[p['rule_id']]}**\n\n"
            f"PR: https://github.com/{config.GITHUB_REPO}/pull/{p['pr']}\n\n"
            f"Title: `{title}`\n\nAuthor: `{p['author']}`  Head: `{p['head_sha'][:10]}`\n\n"
            f"Evidence:\n\n```json\n{json.dumps(p['evidence'], indent=2)}\n```\n\n{preview}"
        )
        cases.append(
            {"proposal_id": p["id"], "subject": f"{p['rule_id']} PR #{p['pr']}: {p['action']}", "body": body}
        )
    return cases


def record_decision(
    conn, proposal_id: int, choice: str, decided_by: str = "", note: str = "", route_to: str = ""
) -> dict:
    """Store a decision. Approving renders the commands, it does not run them."""
    if choice not in STATUS:
        raise ValueError(f"unknown choice {choice!r}")
    row = conn.execute(
        "SELECT p.*, u.author, u.head_sha AS current_head, u.state FROM proposals p "
        "LEFT JOIN pulls u ON u.number = p.pr WHERE p.id = ?",
        (proposal_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"no proposal {proposal_id}")
    if row["status"] != "pending":
        return {"proposal_id": proposal_id, "status": row["status"], "recorded": False, "rendered": ""}
    # Revalidate: a changed or closed PR needs a fresh proposal.
    if row["state"] != "OPEN" or row["current_head"] != row["head_sha"]:
        conn.execute("UPDATE proposals SET status='superseded' WHERE id=?", (proposal_id,))
        return {"proposal_id": proposal_id, "status": "superseded", "recorded": False, "rendered": ""}

    p = _row_to_proposal(row)
    rendered = ""
    if choice == APPROVE:
        rendered = render.render(p, p["author"], route_to)
    elif choice == ROUTE:
        rendered = render.render({**p, "action": rules.ROUTE, "template": None}, p["author"], route_to)
    conn.execute(
        "INSERT INTO decisions (proposal_id, decision, decided_by, note, route_to, rendered, decided_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (proposal_id, STATUS[choice], decided_by, note, route_to, rendered,
         datetime.now(timezone.utc).isoformat()),
    )
    conn.execute("UPDATE proposals SET status=? WHERE id=?", (STATUS[choice], proposal_id))
    return {"proposal_id": proposal_id, "status": STATUS[choice], "recorded": True, "rendered": rendered}


def load_cases(limit: int = config.INBOX_BATCH) -> list[dict]:
    with db.connect() as conn:
        return pending_cases(conn, limit)


def record_response(proposal_id: int, response: dict) -> dict:
    """Record the output of a HITL task."""
    user = response.get("responded_by_user") or {}
    params = response.get("params_input") or {}
    with db.connect() as conn:
        result = record_decision(
            conn, proposal_id, response["chosen_options"][0],
            decided_by=user.get("name") or user.get("id") or "",
            note=params.get("note") or "", route_to=params.get("route_to") or "",
        )
    log.info("proposal %s: %s\n%s", proposal_id, result["status"], result["rendered"])
    return result
