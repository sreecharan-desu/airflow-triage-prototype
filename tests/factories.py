"""Small hand written fixtures. No real PR data and no tokens."""

from datetime import datetime, timedelta, timezone

from triage_shadow import model, rules

T0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
MARKER = (
    "[Pull Request quality criteria](https://github.com/apache/airflow/blob/main/"
    "contributing-docs/05_pull_requests.rst#pull-request-quality-criteria)"
)
GOOD_BODY = "Retry the connection check when the scheduler loses its database session."


def at(hours: float = 0) -> datetime:
    return T0 + timedelta(hours=hours)


def event(kind, hours, actor, association="NONE", **data):
    return model.Event(at(hours), kind, actor, False, association, data)


def comment(hours, actor, body, association="NONE"):
    return event("IssueComment", hours, actor, association, body=body)


def note(hours, category="Unit tests", actor="maint"):
    body = f"@x please see our {MARKER}.\n\n- :x: **{category}**. See [docs](https://example.org)."
    return comment(hours, actor, body, "MEMBER")


def commit(sha="aaa", hours=0, failed=(), failed_at=1):
    checks = [model.Check(name, at(failed_at)) for name in failed]
    return model.Commit(sha, at(hours), "FAILURE" if failed else "SUCCESS", checks)


def pr(number=1, **overrides):
    values = dict(
        number=number,
        title="Retry connection check in scheduler",
        body=GOOD_BODY,
        author="contributor",
        created_at=at(0),
        commits=[commit()],
        files=frozenset({"airflow-core/src/airflow/jobs/job.py"}),
    )
    values.update(overrides)
    values.setdefault("head_sha", values["commits"][-1].sha if values["commits"] else "")
    return model.PR(**values)


def context(prs, hours, maintainers=("maint",)):
    views = [v for p in prs if (v := model.view_at(p, at(hours)))]
    return rules.Context.build(views, maintainers)


def run_rule(rule, target, hours, others=(), maintainers=("maint",)):
    ctx = context([target, *others], hours, maintainers)
    return rule(ctx.views[target.number], ctx)
