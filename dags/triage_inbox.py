"""
## triage_inbox: human decisions on triage proposals

Shows each pending proposal as a Required Action. A maintainer approves,
dismisses or routes it. The Dag records the decision and **never writes to
GitHub**: approving only renders the comment and `gh` command a person can run.

### How to answer

1. Open **Required Actions** (under Browse) and pick an item.
2. Read the evidence and the proposed comment.
3. Choose one option. `note` and `route_to` are optional.

| Option | Effect |
|---|---|
| Approve | Stores the approval and logs the command in `record_decision` |
| Dismiss | Stores a dismissal. Not asked again for the same commit |
| Route to area maintainer | Stores the handover and logs an add-reviewer command |

### Inputs

- Starts when the Asset `airflow_pr_proposals` is updated.
- Pending rows in the `proposals` table, R4 first, then R5, R3 and X1.
- Param `limit`: how many proposals one run shows.

### Outputs

- One row per answer in the `decisions` table, with who decided and when.
- A proposal whose PR changed or closed since the snapshot is marked
  `superseded` and no decision is stored.
- No answer within 72 hours fails the item. The proposal stays pending. There is
  no default option, so silence is never a decision.

### AIP-124

This is the shared human inbox that `pr_triage` hands cases to. It uses the
native `HITLOperator`. The AIP's area routing, committer check and the step that
performs the approved action are not built.
"""

from airflow.providers.standard.operators.hitl import HITLOperator
from airflow.sdk import Param, dag, task, task_group

from triage_shadow import config, inbox
from triage_shadow.assets import PROPOSALS
from triage_shadow.dag_defaults import DEFAULT_ARGS, START_DATE, TAGS

# Names each mapped task after its proposal, for example "R4 PR #123".
CASE_NAME = "{{ task.op_args[0]['label'] }}"

REVIEW_DOC = """
Waits for a maintainer in **Required Actions**.

- **Approve**: record the approval, nothing is posted.
- **Dismiss**: no action needed.
- **Route to area maintainer**: hand it to someone else.

No default option. After 72 hours without an answer the task fails and the
proposal stays pending.
"""


@dag(
    dag_id="triage_inbox",
    description="Maintainers approve, dismiss or route triage proposals (AIP-124, shadow mode)",
    schedule=[PROPOSALS],
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS,
    doc_md=__doc__,
    params={
        "limit": Param(
            config.INBOX_BATCH, type="integer", minimum=1, maximum=100,
            title="Proposals per run",
            description="How many pending proposals this run puts in the inbox.",
        )
    },
)
def triage_inbox():
    @task(task_display_name="Load pending proposals")
    def load_pending(params: dict) -> list[dict]:
        """Read pending proposals from the workflow database, most urgent first."""
        return inbox.load_cases(params["limit"])

    # The mapped tasks have no display names: Airflow 3.4.0 stores a display name
    # only on map index 0, so the lists would show two different names.
    @task_group(group_display_name="Review one proposal")
    def review_proposal(item: dict):
        @task(map_index_template=CASE_NAME)
        def prepare_case(item: dict) -> dict:
            """Pick out the subject and body for one proposal."""
            return item

        prepared = prepare_case(item)
        ask = HITLOperator(
            task_id="ask_maintainer",
            map_index_template="{{ task.subject.split(':')[0] }}",
            doc_md=REVIEW_DOC,
            subject=prepared["subject"],
            body=prepared["body"],
            options=inbox.OPTIONS,
            params={
                "note": Param(
                    None, type=["null", "string"], title="Note",
                    description="Optional. Why you chose this. Stored with the decision.",
                ),
                "route_to": Param(
                    None, type=["null", "string"], title="Maintainer GitHub login",
                    description="Only for Route to area maintainer. Empty leaves a placeholder in the command.",
                ),
            },
            # No default option: silence never becomes a decision.
            response_timeout=config.HITL_TIMEOUT,
        )

        @task(map_index_template=CASE_NAME)
        def record_decision(item: dict, response: dict) -> dict:
            """
            Store the answer in the workflow database. **Nothing is posted.**

            The log shows the comment and `gh` command for an approved or routed
            case. A PR that changed since the snapshot is marked superseded.
            """
            return inbox.record_response(item["proposal_id"], response)

        record_decision(prepared, ask.output)

    review_proposal.expand(item=load_pending())


triage_inbox()
