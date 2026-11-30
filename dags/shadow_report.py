"""
## shadow_report: compare the rules with what maintainers did

Replays the rules over a window, compares each proposal with later maintainer
actions and writes a Markdown report. It reads the workflow database only and
**never writes to GitHub**.

### Inputs

| Param | Meaning |
|---|---|
| `window_end` | Last day of a past window. Empty means the latest live snapshot |
| `window_start` | First day of a past window |
| `weeks` | Length of a past window when no first day is given |

A past window needs the data first: run `pr_sense` with the same params. The
params can also be set with `TRIAGE_WINDOW_START` and `TRIAGE_WINDOW_END`.

### Outputs

- Live window: `reports/shadow-report.md` (or `TRIAGE_REPORT`).
- Past window: `reports/shadow-report-<start>-to-<end>.md`.

The report gives proposals, precision, base rate and recall per rule, example PR
numbers, and where the replay is not exact.

### AIP-124

The AIP asks what quality gate is needed before leaving shadow mode. This Dag
produces the numbers for that question. It does not decide anything.
"""

from airflow.sdk import Param, dag, task
from airflow.sdk.exceptions import AirflowFailException

from triage_shadow.dag_defaults import DEFAULT_ARGS, START_DATE, TAGS


@dag(
    dag_id="shadow_report",
    description="Backtest the rules against maintainer actions (AIP-124, shadow mode)",
    schedule=None,
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS,
    doc_md=__doc__,
    params={
        "window_end": Param(
            None, type=["null", "string"], format="date", title="Past window: last day",
            description="Leave empty to report on the latest live snapshot.",
        ),
        "window_start": Param(
            None, type=["null", "string"], format="date", title="Past window: first day",
            description="Use the same dates as the pr_sense run.",
        ),
        "weeks": Param(
            None, type=["null", "integer"], minimum=1, title="Window length in weeks",
            description="Only used for a past window without a first day.",
        ),
    },
)
def shadow_report():
    @task(task_display_name="Write shadow report")
    def write_report(params: dict) -> dict:
        """
        Replay the rules and write the report file.

        The summary table is also printed in this task log. The return value gives
        the report path.
        """
        from triage_shadow import report

        try:
            return report.run(params["weeks"], params["window_start"], params["window_end"])
        except ValueError as error:
            raise AirflowFailException(str(error)) from None

    write_report()


shadow_report()
