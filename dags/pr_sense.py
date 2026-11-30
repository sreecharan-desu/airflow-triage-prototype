"""pr_sense: read-only discovery of apache/airflow PRs into the workflow database.

It does not classify or change any PR.
"""

from datetime import timedelta

from airflow.sdk import Metadata, Param, dag, task
from airflow.sdk.exceptions import AirflowFailException

from triage_shadow.assets import SNAPSHOT


@dag(
    dag_id="pr_sense",
    schedule=timedelta(hours=6),
    catchup=False,
    max_active_runs=1,
    params={"weeks": Param(None, type=["null", "integer"], minimum=1, description="Window, default TRIAGE_WEEKS or 8")},
    tags=["triage-shadow"],
    doc_md=__doc__,
)
def pr_sense():
    @task(outlets=[SNAPSHOT], retries=2, retry_delay=timedelta(minutes=5))
    def snapshot_pull_requests(params: dict):
        from triage_shadow import sense
        from triage_shadow.github import TokenError

        try:
            summary = sense.run(params["weeks"])
        except TokenError as error:
            raise AirflowFailException(str(error)) from None  # fail now, no retries
        # Only the batch id and counts go on the Asset. The data stays in the workflow DB.
        yield Metadata(SNAPSHOT, {k: summary[k] for k in ("snapshot_id", "open_prs", "closed_prs", "weeks")})
        return summary

    snapshot_pull_requests()


pr_sense()
