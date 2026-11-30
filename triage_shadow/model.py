"""PR data and the view of a PR at a point in time.

Rules only ever see a PRView. A view is built from data dated at or before its
time, so a backtest cannot peek at what happened later. The exceptions (changed
file list, author association) are listed in the report.
"""

import json
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime

from triage_shadow import config, text


def parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


@dataclass(frozen=True)
class Event:
    at: datetime
    kind: str
    actor: str | None = None
    actor_is_bot: bool = False
    association: str | None = None
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Check:
    name: str
    completed_at: datetime


@dataclass
class Commit:
    sha: str
    committed_at: datetime
    rollup: str | None = None
    failed: list[Check] = field(default_factory=list)
    seen_at: datetime | None = None  # when it became visible on the PR


@dataclass(frozen=True)
class TriageNote:
    at: datetime
    actor: str
    categories: frozenset
    text: str


@dataclass
class PR:
    number: int
    title: str
    body: str
    author: str
    created_at: datetime
    state: str = "OPEN"
    is_draft: bool = False
    author_is_bot: bool = False
    author_association: str = "NONE"
    closed_at: datetime | None = None
    merged_at: datetime | None = None
    merged_by: str | None = None
    head_sha: str = ""
    base_ref: str = "main"
    files: frozenset = frozenset()
    files_complete: bool = True
    labels: frozenset = frozenset()
    api_linked_issues: frozenset = frozenset()
    events: list[Event] = field(default_factory=list)
    commits: list[Commit] = field(default_factory=list)
    body_versions: list[tuple[datetime, str | None, str]] = field(default_factory=list)

    def __post_init__(self):
        self.events.sort(key=lambda e: e.at)
        self.body_versions.sort(key=lambda v: v[0])
        # A force push tells us when its new head really arrived.
        pushed = {
            e.data["afterCommit"]: e.at
            for e in self.events
            if e.kind == "HeadRefForcePushedEvent" and "afterCommit" in e.data
        }
        for commit in self.commits:
            commit.seen_at = max(commit.committed_at, pushed.get(commit.sha, commit.committed_at))
        self.commits.sort(key=lambda c: c.seen_at)
        self._event_times = [e.at for e in self.events]
        self.all_notes = self._collect_notes()

    def events_until(self, at: datetime) -> list[Event]:
        return self.events[: bisect_right(self._event_times, at)]

    def _collect_notes(self) -> list[TriageNote]:
        """Triage notes written by someone other than the author, as comments or body folds."""
        notes = []
        for event in self.events:
            if event.kind not in ("IssueComment", "PullRequestReview") or event.actor_is_bot:
                continue
            body = event.data.get("body", "")
            if event.actor == self.author or not text.is_triage_note(body):
                continue
            notes.append(TriageNote(event.at, event.actor or "", text.note_categories(text.unquoted(body)), body))
        seen = set()
        versions = self.body_versions or [(self.created_at, None, self.body)]
        for edited_at, editor, body in versions:
            for header, content in text.FOLD.findall(body or ""):
                stamp = dict(p.split("=", 1) for p in header.split() if "=" in p).get("triaged")
                at = parse_time(stamp) if stamp else edited_at
                if at in seen or editor == self.author:
                    continue
                seen.add(at)
                plain = "\n".join(l.lstrip().removeprefix(">").strip() for l in content.splitlines())
                notes.append(TriageNote(at, editor or "", text.note_categories(plain), plain))
        return sorted(notes, key=lambda n: n.at)

    def is_open_at(self, at: datetime) -> bool:
        if at < self.created_at:
            return False
        changes = [e for e in self.events_until(at) if e.kind in ("ClosedEvent", "ReopenedEvent", "MergedEvent")]
        if changes:
            return changes[-1].kind == "ReopenedEvent"
        later = any(e.kind in ("ClosedEvent", "ReopenedEvent", "MergedEvent") for e in self.events)
        return later or not (self.closed_at and self.closed_at <= at)

    def draft_at(self, at: datetime) -> bool:
        toggles = [e for e in self.events if e.kind in ("ConvertToDraftEvent", "ReadyForReviewEvent")]
        if not toggles:
            return self.is_draft
        before = [e for e in toggles if e.at <= at]
        if before:
            return before[-1].kind == "ConvertToDraftEvent"
        # Before the first toggle the PR was in the opposite state.
        return toggles[0].kind == "ReadyForReviewEvent"

    def title_at(self, at: datetime) -> str:
        for event in self.events:
            if event.kind == "RenamedTitleEvent" and event.at > at:
                return event.data["previous"]
        return self.title

    def body_at(self, at: datetime) -> str:
        if not self.body_versions:
            return self.body
        chosen = self.body_versions[0][2]
        for edited_at, _, body in self.body_versions:
            if edited_at > at:
                break
            chosen = body
        return chosen

    def labels_at(self, at: datetime) -> frozenset:
        labels = set(self.labels)
        for event in reversed(self.events):
            if event.at <= at:
                break
            if event.kind == "LabeledEvent":
                labels.discard(event.data["label"])
            elif event.kind == "UnlabeledEvent":
                labels.add(event.data["label"])
        return frozenset(labels)


@dataclass
class PRView:
    pr: PR
    at: datetime
    title: str
    body: str
    is_draft: bool
    head: Commit | None
    failed_checks: list[Check]
    events: list[Event]
    notes: list[TriageNote]
    linked_issues: frozenset

    @property
    def number(self) -> int:
        return self.pr.number

    @property
    def head_sha(self) -> str:
        return self.head.sha if self.head else self.pr.head_sha

    @property
    def last_author_activity(self) -> datetime:
        """Latest push, comment, review or ready-for-review by the author."""
        latest = self.head.seen_at if self.head else self.pr.created_at
        for event in reversed(self.events):
            if event.actor == self.pr.author and event.kind in (
                "IssueComment", "PullRequestReview", "HeadRefForcePushedEvent", "ReadyForReviewEvent",
            ):
                return max(latest, event.at)
        return latest


def is_real_check(name: str) -> bool:
    low = name.lower()
    return not any(low == bot or low.startswith(bot) for bot in config.BOT_CHECKS)


def view_at(pr: PR, at: datetime, live: bool = False) -> PRView | None:
    """The PR as it looked at `at`, or None if it was not open then.

    live=True is used for the current snapshot. It trusts GitHub's own draft
    flag, head and linked issues instead of replaying them.
    """
    if live:
        if pr.state != "OPEN":
            return None
    elif not pr.is_open_at(at):
        return None
    head = None
    if live:
        head = next((c for c in pr.commits if c.sha == pr.head_sha), None)
    else:
        for commit in pr.commits:
            if commit.seen_at > at:
                break
            head = commit
    failed = [c for c in head.failed if c.completed_at <= at and is_real_check(c.name)] if head else []
    body = text.strip_fold(pr.body if live else pr.body_at(at))
    issues = text.linked_issues(body)
    return PRView(
        pr=pr,
        at=at,
        title=pr.title if live else pr.title_at(at),
        body=body,
        is_draft=pr.is_draft if live else pr.draft_at(at),
        head=head,
        failed_checks=failed,
        events=pr.events_until(at),
        notes=[n for n in pr.all_notes if n.at <= at],
        linked_issues=issues | pr.api_linked_issues if live else issues,
    )


def maintainers(prs: list[PR]) -> frozenset[str]:
    """People with write or triage rights, as far as public data shows.

    GitHub hides private org membership from a token without scopes, so anyone
    who merged a PR is added too.
    """
    found = set()
    for pr in prs:
        if pr.merged_by:
            found.add(pr.merged_by)
        if pr.author_association in config.MAINTAINER_ASSOCIATIONS:
            found.add(pr.author)
        for event in pr.events:
            if event.association in config.MAINTAINER_ASSOCIATIONS and not event.actor_is_bot:
                found.add(event.actor)
    return frozenset(n for n in found if n and n not in config.BOT_LOGINS and not n.endswith("[bot]"))


def load(conn) -> list[PR]:
    def grouped(query):
        groups = {}
        for row in conn.execute(query):
            groups.setdefault(row[0], []).append(row)
        return groups

    events = grouped("SELECT pr, at, kind, actor, actor_is_bot, actor_association, data FROM events")
    versions = grouped("SELECT pr, edited_at, editor, body FROM body_versions")
    commits = grouped("SELECT pr, sha, committed_at, rollup FROM commits")
    checks = grouped("SELECT sha, name, completed_at FROM checks WHERE completed_at IS NOT NULL")
    files = grouped("SELECT pr, path FROM files")
    labels = grouped("SELECT pr, name FROM labels")
    issues = grouped("SELECT pr, issue FROM linked_issues")

    prs = []
    for row in conn.execute("SELECT * FROM pulls ORDER BY number"):
        n = row["number"]
        paths = frozenset(r["path"] for r in files.get(n, []))
        prs.append(
            PR(
                number=n,
                title=row["title"],
                body=row["body"] or "",
                author=row["author"],
                created_at=parse_time(row["created_at"]),
                state=row["state"],
                is_draft=bool(row["is_draft"]),
                author_is_bot=bool(row["author_is_bot"]),
                author_association=row["author_association"],
                closed_at=parse_time(row["closed_at"]),
                merged_at=parse_time(row["merged_at"]),
                merged_by=row["merged_by"],
                head_sha=row["head_sha"],
                base_ref=row["base_ref"],
                files=paths,
                files_complete=len(paths) >= (row["changed_files"] or 0),
                labels=frozenset(r["name"] for r in labels.get(n, [])),
                api_linked_issues=frozenset(r["issue"] for r in issues.get(n, [])),
                events=[
                    Event(
                        parse_time(r["at"]), r["kind"], r["actor"], bool(r["actor_is_bot"]),
                        r["actor_association"], json.loads(r["data"]),
                    )
                    for r in events.get(n, [])
                ],
                commits=[
                    Commit(
                        r["sha"], parse_time(r["committed_at"]), r["rollup"],
                        [Check(c["name"], parse_time(c["completed_at"])) for c in checks.get(r["sha"], [])],
                    )
                    for r in commits.get(n, [])
                ],
                body_versions=[
                    (parse_time(r["edited_at"]), r["editor"], r["body"]) for r in versions.get(n, [])
                ],
            )
        )
    return prs
