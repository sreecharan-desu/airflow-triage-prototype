"""
## pr_triage: apply the deterministic rules

Reads the latest snapshot, applies the rules and stores one typed proposal per
match. It never waits for a person and **never writes to GitHub**.

### Inputs

- Starts when the Asset `airflow_pr_snapshot` is updated.
- Reads the live snapshot in the workflow database (`TRIAGE_DB`).

### Rules

| Rule | Finds | Proposes |
|---|---|---|
| R3 | CI failing with no response for 48 hours | Comment, or draft on a repeat |
| R4 | Possible duplicate of an older open PR | Flag it for a maintainer |
| R5 | Generic title, empty description, failing static checks | Comment, or ask a maintainer |
| X1 | Many open PRs and an unanswered triage note (**not in AIP-124**) | Ask a maintainer |

Thresholds and their sources are in `triage_shadow/config.py`.

### Outputs

- Rows in the `proposals` table: rule id, PR, head sha, action, evidence.
  Pending proposals that no longer match are marked `superseded`.
- The Asset `airflow_pr_proposals`, which starts `triage_inbox`.

### AIP-124

This is the `pr_triage` Dag: it takes an Asset batch, applies rules, records every
match and leaves decisions to the human inbox. R1, R2 and R6 are not built.
"""

from airflow.sdk import Metadata, dag, task

from triage_shadow.assets import PROPOSALS, SNAPSHOT
from triage_shadow.dag_defaults import DEFAULT_ARGS, START_DATE, TAGS


@dag(
    dag_id="pr_triage",
    description="Apply deterministic triage rules and store proposals (AIP-124, shadow mode)",
    schedule=[SNAPSHOT],
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS,
    doc_md=__doc__,
)
def pr_triage():
    @task(outlets=[PROPOSALS], task_display_name="Apply triage rules")
    def apply_rules():
        """
        Run R3, R4, R5 and X1 on every open PR in the snapshot.

        The log line `triage finished` shows new, superseded and pending counts.
        Running it again on the same snapshot adds nothing.
        """
        from triage_shadow import triage

        summary = triage.run()
        yield Metadata(PROPOSALS, {"snapshot_id": summary["snapshot_id"], "pending": summary["pending"]})
        return summary

    apply_rules()


pr_triage()
