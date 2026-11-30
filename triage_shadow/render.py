"""Text a maintainer can paste. Nothing here talks to GitHub.

The wording follows the triage comments in use on apache/airflow. The marker
link text and the bullet format come from
magpie:pr-management-triage-comment-templates.md.
"""

import shlex

from triage_shadow import config, rules

MARKER_LINK = f"[{config.TRIAGE_MARKER}]({config.QUALITY_CRITERIA_URL})"
HEREDOC = "TRIAGE_COMMENT_END"


def violation_bullets(categories: list[str]) -> str:
    """One bullet per category, no individual job names."""
    return "\n".join(f"- :x: **{c}**. See [docs]({config.doc_url(c)})." for c in categories)


def comment_text(template: str, author: str, evidence: dict) -> str:
    if template == "duplicate":
        other = evidence["duplicate_of"]
        why = (
            "both link issue " + ", ".join(f"#{i}" for i in evidence["shared_issues"])
            if evidence["shared_issues"]
            else "they change the same files and have similar titles"
        )
        return (
            f"@{author} This PR may overlap with #{other} ({why}). Could you take a look and say "
            "whether both are needed? A maintainer will decide how to proceed.\n\n"
            f"See our {MARKER_LINK}."
        )
    bullets = violation_bullets(evidence["categories"])
    if template == "draft":
        intro = (
            f"@{author} This PR has been converted to **draft** because it does not yet meet our "
            f"{MARKER_LINK}."
        )
        outro = (
            "Fix each issue, then mark the PR as \"Ready for review\". There is no rush. "
            "Converting to draft is not a rejection."
        )
    else:
        intro = (
            f"@{author} This PR has a few issues that need to be addressed before it can be "
            f"reviewed. Please see our {MARKER_LINK}."
        )
        outro = "There is no rush. Push a fix when you are ready."
    return f"{intro}\n\n**Issues found:**\n{bullets}\n\n{outro}"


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
