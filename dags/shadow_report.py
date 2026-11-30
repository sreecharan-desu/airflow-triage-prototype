"""shadow_report: backtest the rules against maintainer actions and write Markdown."""

from airflow.sdk import dag, task


@dag(
    dag_id="shadow_report",
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["triage-shadow"],
    doc_md=__doc__,
)
def shadow_report():
    @task
    def write_report():
        from triage_shadow import report

        return report.run()

    write_report()


shadow_report()
