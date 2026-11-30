# Usage: source env.sh (from the repo root)
export AIRFLOW_HOME="$PWD/.airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export TRIAGE_DB="${TRIAGE_DB:-$PWD/data/workflow.db}"
