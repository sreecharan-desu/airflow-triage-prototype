"""Text a maintainer can paste. Nothing here talks to GitHub.

The wording follows the triage comments in use on apache/airflow. The marker
link text and the bullet format come from
magpie:pr-management-triage-comment-templates.md.
"""

import re
import shlex
from datetime import datetime

from triage_shadow import config, rules

MARKER_LINK = f"[{config.TRIAGE_MARKER}]({config.QUALITY_CRITERIA_URL})"
HEREDOC = "TRIAGE_COMMENT_END"


def violation_bullets(categories: list[str]) -> str:
    """One bullet per category, no individual job names."""
    return "\n".join(f"- :x: **{c}**. See [docs]({config.doc_url(c)})." for c in categories)


def comment_text(template: str, author: str, evidence: dict) -> str:
    # One sentence per line, so the text is readable in the inbox code block.
    if template == "duplicate":
        other = evidence["duplicate_of"]
        why = (
            "Both link issue " + ", ".join(f"#{i}" for i in evidence["shared_issues"]) + "."
            if evidence["shared_issues"]
            else "They change the same files and have similar titles."
        )
        return "\n".join(
            [
                f"@{author} This PR may overlap with #{other}.",
                why,
                "Could you take a look and say whether both are needed?",
                "A maintainer will decide how to proceed.",
                "",
                f"See our {MARKER_LINK}.",
            ]
        )
    bullets = violation_bullets(evidence["categories"])
    if template == "draft":
        intro = [
            f"@{author} This PR has been converted to **draft**.",
            "It does not yet meet our",
            f"{MARKER_LINK}.",
        ]
        outro = [
            'Fix each issue, then mark the PR as "Ready for review".',
            "There is no rush. Converting to draft is not a rejection.",
        ]
    else:
        intro = [
            f"@{author} This PR has a few issues to address before it can be reviewed.",
            "Please see our",
            f"{MARKER_LINK}.",
        ]
        outro = ["There is no rush. Push a fix when you are ready."]
    return "\n".join([*intro, "", "**Issues found:**", bullets, "", *outro])


def gh_commands(action: str, number: int, comment: str | None, route_to: str = "") -> str:
    repo = f"--repo {config.GITHUB_REPO}"
    commands = []
    if action == rules.CONVERT_TO_DRAFT:
        commands.append(f"gh pr ready {int(number)} --undo {repo}")
    if action == rules.ROUTE:
        reviewer = shlex.quote(route_to) if route_to else "MAINTAINER_LOGIN"
        commands.append(f"gh pr edit {int(number)} {repo} --add-reviewer {reviewer}")
    if comment:
        # A quoted heredoc keeps the shell from expanding anything in the body.
        commands.append(
            f"gh pr comment {int(number)} {repo} --body-file - <<'{HEREDOC}'\n{comment}\n{HEREDOC}"
        )
    return "\n".join(commands)


def render(proposal: dict, author: str, route_to: str = "") -> str:
    """Markdown with the exact comment and commands for an approved proposal."""
    comment = (
        comment_text(proposal["template"], author, proposal["evidence"])
        if proposal["template"]
        else None
    )
    commands = gh_commands(proposal["action"], proposal["pr"], comment, route_to)
    return (
        f"Proposal {proposal['id']} for PR #{proposal['pr']}: {proposal['action']}\n\n"
        "Nothing has been posted. To apply it, a maintainer runs this by hand:\n\n"
        f"```bash\n{commands}\n```\n"
    )


# --- What a maintainer sees in the Airflow inbox ---


def subject(proposal: dict) -> str:
    """Rule id, PR number and a one line reason."""
    rule, evidence = proposal["rule_id"], proposal["evidence"]
    if rule == "R3":
        days = evidence["hours_without_response"] // 24
        quiet = f"{days} days" if days >= 2 else f"{evidence['hours_without_response']} hours"
        reason = f"CI failing, no response for {quiet}"
    elif rule == "R4":
        reason = f"may duplicate #{evidence['duplicate_of']}"
    elif rule == "R5":
        reason = ", ".join(evidence["violations"])
    else:
        reason = f"unanswered triage note, {evidence['open_non_draft_prs']} open PRs"
    return f"{rule} PR #{proposal['pr']}: {reason}"


def escape(text: str) -> str:
    """Make untrusted text, such as a PR title, show as plain text in Markdown."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~])", r"\\\1", " ".join(text.split()))


def code(text: str) -> str:
    return "`" + " ".join(str(text).split()).replace("`", "'") + "`"


def pr_link(number: int) -> str:
    return f"[#{int(number)}](https://github.com/{config.GITHUB_REPO}/pull/{int(number)})"


def _when(value: str) -> str:
    return f"{datetime.fromisoformat(value):%Y-%m-%d %H:%M} UTC"


def _some(items: list[str], limit: int = 5) -> str:
    more = f" and {len(items) - limit} more" if len(items) > limit else ""
    return ", ".join(items[:limit]) + more


def evidence_lines(proposal: dict, target_title: str | None = None) -> list[str]:
    rule, e = proposal["rule_id"], proposal["evidence"]
    if rule == "R3":
        names = _some([code(n) for n in e["failed_checks"]])
        return [
            f"Failed checks on the head commit ({e['failed_check_count']}): {names}",
            f"Failing since {_when(e['failing_since'])}",
            f"{e['hours_without_response']} hours without a push or reply from the author",
            f"Earlier triage notes on this PR: {e['earlier_triage_notes']}",
        ]
    if rule == "R4":
        older = f"Older open PR: {pr_link(e['duplicate_of'])}"
        lines = [older + (f" {escape(target_title)}" if target_title else "")]
        if e["shared_issues"]:
            lines.append("Both close issue " + ", ".join(pr_link_issue(i) for i in e["shared_issues"]))
        lines += [
            f"Changed file overlap: {e['file_overlap']:.0%}, title word overlap: {e['title_overlap']:.0%}",
            f"Same author: {'yes' if e['same_author'] else 'no'}",
        ]
        if e.get("other_matches"):
            lines.append("Other similar PRs: " + _some([pr_link(n) for n in e["other_matches"]]))
        return lines
    if rule == "R5":
        lines = [f"Quality criteria not met: {', '.join(e['violations'])}"]
        flagged = [n for n in e["flagged_prs_by_author"] if n != proposal["pr"]]
        if flagged:
            lines.append("Other flagged PRs by this author: " + _some([pr_link(n) for n in flagged]))
        return lines
    return [
        f"Open PRs that are not drafts: {e['open_non_draft_prs']}",
        f"Most PRs opened within 24 hours: {e['most_opened_within_24h']}",
        f"Triage note without an answer since {_when(e['unanswered_note_at'])}",
    ]


def pr_link_issue(number: int) -> str:
    return f"[#{int(number)}](https://github.com/{config.GITHUB_REPO}/issues/{int(number)})"


def action_sentence(proposal: dict) -> str:
    action = proposal["action"]
    if action == rules.CONVERT_TO_DRAFT:
        return "Convert the PR to draft and post the comment below."
    if action == rules.FLAG_DUPLICATE:
        return f"Post the comment below to flag a possible duplicate of {pr_link(proposal['target_pr'])}."
    if action == rules.ROUTE:
        return "Ask a maintainer to look at this author's PRs. Nothing is closed."
    return "Post the comment below."


def case_body(proposal: dict, areas: list[str], target_title: str | None = None) -> str:
    """Markdown body of one inbox item. Expects `title` and `author` on the proposal."""
    author = proposal["author"]
    bullets = evidence_lines(proposal, target_title)
    bullets.append("Area labels: " + (", ".join(code(a) for a in areas) if areas else "none"))
    bullets.append(f"Head commit: {code(proposal['head_sha'][:10])}")
    if proposal["template"]:
        comment = comment_text(proposal["template"], author, proposal["evidence"])
        comment_part = f"```markdown\n{comment}\n```"
    else:
        comment_part = "No comment is proposed for this action."
    return "\n".join(
        [
            f"### {pr_link(proposal['pr'])} {escape(proposal['title'])}",
            "",
            f"Author: [{escape(author)}](https://github.com/{author.removesuffix('[bot]')})",
            "",
            f"#### Evidence for {rules.RULE_NAMES[proposal['rule_id']]}",
            "",
            *[f"- {b}" for b in bullets],
            "",
            "#### Proposed action",
            "",
            action_sentence(proposal),
            "",
            "#### Comment to paste",
            "",
            comment_part,
            "",
            "#### Your choices",
            "",
            "- **Approve**: record the approval. The `gh` command to run appears in the log of the "
            "`record_decision` task.",
            "- **Dismiss**: record that nothing should happen. It is not asked again for this commit.",
            "- **Route to area maintainer**: record a handover. The log shows the command that adds "
            "them as reviewer.",
            "",
            "> **Nothing is posted automatically.** This workflow cannot write to GitHub. "
            "A person runs any command by hand.",
        ]
    )
