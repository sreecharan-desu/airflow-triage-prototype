"""triage_inbox: a maintainer approves, dismisses or routes each pending proposal.

Approve only records the decision and renders the text and gh command a person
can paste. Nothing is posted to GitHub.
"""

from airflow.providers.standard.operators.hitl import HITLOperator
from airflow.sdk import Param, dag, task, task_group

from triage_shadow import config, inbox
from triage_shadow.assets import PROPOSALS


@dag(
    dag_id="triage_inbox",
    schedule=[PROPOSALS],
    catchup=False,
    max_active_runs=1,
    params={"limit": Param(config.INBOX_BATCH, type="integer", minimum=1, maximum=100)},
    tags=["triage-shadow"],
    doc_md=__doc__,
)
def triage_inbox():
    @task
    def load_pending(params: dict) -> list[dict]:
        return inbox.load_cases(params["limit"])

    @task_group
    def case(item: dict):
        @task
        def prepare(item: dict) -> dict:
            return item

        prepared = prepare(item)
        review = HITLOperator(
            task_id="review",
            subject=prepared["subject"],
            body=prepared["body"],
            options=inbox.OPTIONS,
            params={
                "note": Param("", type="string", description="Why, optional"),
                "route_to": Param("", type="string", description="GitHub login, used when routing"),
            },
            # No default option: silence never becomes a decision.
            response_timeout=config.HITL_TIMEOUT,
        )

        @task
        def record(item: dict, response: dict) -> dict:
            return inbox.record_response(item["proposal_id"], response)

        record(prepared, review.output)

    case.expand(item=load_pending())


triage_inbox()
