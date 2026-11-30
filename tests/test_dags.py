from pathlib import Path

import pytest
from airflow.dag_processing.dagbag import DagBag

DAGS = Path(__file__).resolve().parent.parent / "dags"


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=DAGS)


def test_no_import_errors(bag):
    assert bag.import_errors == {}
    assert sorted(bag.dag_ids) == ["pr_sense", "pr_triage", "shadow_report", "triage_inbox"]


def test_asset_wiring(bag):
    names = lambda dag_id: [a.name for a in bag.dags[dag_id].timetable.asset_condition.objects]
    assert names("pr_triage") == ["airflow_pr_snapshot"]
    assert names("triage_inbox") == ["airflow_pr_proposals"]
    sense = bag.dags["pr_sense"].task_dict["snapshot_pull_requests"]
    assert [a.name for a in sense.outlets] == ["airflow_pr_snapshot"]


def test_inbox_uses_hitl_without_a_default(bag):
    review = bag.dags["triage_inbox"].task_dict["case.review"]
    assert type(review).__name__ == "HITLOperator"
    assert review.options == ["Approve", "Dismiss", "Route to maintainer"]
    assert review.defaults is None
