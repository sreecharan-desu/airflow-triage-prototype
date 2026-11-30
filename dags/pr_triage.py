"""pr_triage: apply the deterministic rules to a new snapshot and store proposals.

It never waits for a human and never changes a PR.
"""

from airflow.sdk import Metadata, dag, task

from triage_shadow.assets import PROPOSALS, SNAPSHOT


@dag(
    dag_id="pr_triage",
    schedule=[SNAPSHOT],
    catchup=False,
    max_active_runs=1,
    tags=["triage-shadow"],
    doc_md=__doc__,
)
def pr_triage():
    @task(outlets=[PROPOSALS])
    def apply_rules():
        from triage_shadow import triage

        summary = triage.run()
        yield Metadata(PROPOSALS, {"snapshot_id": summary["snapshot_id"], "pending": summary["pending"]})
        return summary

    apply_rules()


pr_triage()
