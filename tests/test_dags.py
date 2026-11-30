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
    review = bag.dags["triage_inbox"].task_dict["review_proposal.ask_maintainer"]
    assert type(review).__name__ == "HITLOperator"
    assert review.options == ["Approve", "Dismiss", "Route to area maintainer"]
    assert sorted(review.params) == ["note", "route_to"]
    assert all(review.params.get_param(name).description for name in review.params)
    assert review.defaults is None


def test_every_dag_is_documented_and_tagged(bag):
    for dag in bag.dags.values():
        assert "never writes to GitHub" in " ".join(dag.doc_md.replace("*", "").split())
        assert "AIP-124" in dag.doc_md and "AIP-124" in dag.description
        assert set(dag.tags) == {"triage", "shadow-mode", "aip-124"}
        for task in dag.tasks:
            assert task.owner == "triage-shadow"
            assert task.doc_md, f"{dag.dag_id}.{task.task_id}"
            if not task.task_id.startswith("review_proposal."):
                assert task.task_display_name != task.task_id


def test_past_window_snapshot_updates_no_asset(bag):
    sense = bag.dags["pr_sense"]
    assert sense.task_dict["snapshot_past_window"].outlets == []
    assert sense.task_dict["choose_window"].downstream_task_ids == {
        "snapshot_pull_requests", "snapshot_past_window",
    }
