"""Assets that link the Dags."""

from airflow.sdk import Asset

SNAPSHOT = Asset(name="airflow_pr_snapshot", uri="x-triage://workflow-db/snapshot")
PROPOSALS = Asset(name="airflow_pr_proposals", uri="x-triage://workflow-db/proposals")
