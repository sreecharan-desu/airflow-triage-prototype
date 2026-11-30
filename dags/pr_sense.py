"""
## pr_sense: read-only discovery of pull requests

Takes a snapshot of apache/airflow pull requests into the workflow database. It
does not classify any PR and **never writes to GitHub**. It only sends GraphQL
queries.

### Inputs

| Input | Meaning |
|---|---|
| `GITHUB_TOKEN` (env) | Token with no scopes. The task fails at once if it is missing |
| `weeks` | Length of the window, default `TRIAGE_WEEKS` or 8 |
| `window_end` | Last day of a **past** window. Empty means the live window ending now |
| `window_start` | First day of a past window. Empty means `weeks` before the end |

The window params can also be set with `TRIAGE_WINDOW_START` and
`TRIAGE_WINDOW_END`.

### Outputs

- Live window: tables in the workflow database (`TRIAGE_DB`) and the Asset
  `airflow_pr_snapshot`, which starts `pr_triage`.
- Past window: a separate file, `backtest-<start>-<end>.db`, next to the
  workflow database. No Asset, so nothing is triaged. Use `shadow_report` with
  the same window.
- GitHub responses are cached in `TRIAGE_CACHE`, so reruns only fetch changes.

### AIP-124

This is the `pr_sense` Dag: discovery on a reconciliation schedule that emits a
batch and does not classify or mutate a PR. The AIP also mentions webhooks and
due deadlines. Those are not built.
"""

from datetime import timedelta

from airflow.sdk import Metadata, Param, dag, task
from airflow.sdk.exceptions import AirflowFailException

from triage_shadow.assets import SNAPSHOT
from triage_shadow.dag_defaults import DEFAULT_ARGS, START_DATE, TAGS

RETRIES = {"retries": 2, "retry_delay": timedelta(minutes=5)}


def _take_snapshot(params: dict) -> dict:
    from triage_shadow import sense
    from triage_shadow.github import TokenError

    try:
        return sense.run(params["weeks"], params["window_start"], params["window_end"])
    except (TokenError, ValueError) as error:
        raise AirflowFailException(str(error)) from None  # a retry cannot fix these


@dag(
    dag_id="pr_sense",
    description="Read-only snapshot of apache/airflow pull requests (AIP-124, shadow mode)",
    schedule=timedelta(hours=6),
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS,
    doc_md=__doc__,
    params={
        "weeks": Param(
            None, type=["null", "integer"], minimum=1, title="Window length in weeks",
            description="Empty uses TRIAGE_WEEKS, or 8. Ignored when both dates are set.",
        ),
        "window_end": Param(
            None, type=["null", "string"], format="date", title="Past window: last day",
            description="Leave empty for the live window ending now.",
        ),
        "window_start": Param(
            None, type=["null", "string"], format="date", title="Past window: first day",
            description="Only used with a last day. Empty counts back the window length.",
        ),
    },
)
def pr_sense():
    @task.branch(task_display_name="Choose window")
    def choose_window(params: dict) -> str:
        """Pick the live path or the past window path from the params and environment."""
        from triage_shadow import config

        try:
            window = config.resolve_window(params["window_start"], params["window_end"], params["weeks"])
        except ValueError as error:
            raise AirflowFailException(str(error)) from None
        return "snapshot_past_window" if window else "snapshot_pull_requests"

    @task(outlets=[SNAPSHOT], task_display_name="Snapshot open and recent PRs", **RETRIES)
    def snapshot_pull_requests(params: dict):
        """
        Fetch open PRs and PRs closed inside the window, read-only.

        Replaces the snapshot in the workflow database and updates the Asset
        `airflow_pr_snapshot`. The Asset event only carries the snapshot id and counts.
        """
        summary = _take_snapshot(params)
        yield Metadata(SNAPSHOT, {k: summary[k] for k in ("snapshot_id", "open_prs", "closed_prs", "weeks")})
        return summary

    @task(task_display_name="Snapshot a past window", **RETRIES)
    def snapshot_past_window(params: dict) -> dict:
        """
        Fetch the PRs that existed in a past window, for backtests only.

        Writes to its own database file and updates no Asset, so no proposals are
        created from old data.
        """
        return _take_snapshot(params)

    choose_window() >> [snapshot_pull_requests(), snapshot_past_window()]


pr_sense()
