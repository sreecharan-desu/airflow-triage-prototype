import os
import tempfile

# Keep tests away from any real Airflow home. Must run before airflow is imported.
os.environ["AIRFLOW_HOME"] = tempfile.mkdtemp(prefix="airflow-test-")
os.environ["AIRFLOW__CORE__LOAD_EXAMPLES"] = "False"
