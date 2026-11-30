"""Settings shared by the four Dags."""

from datetime import datetime, timezone

TAGS = ["triage", "shadow-mode", "aip-124"]
DEFAULT_ARGS = {"owner": "triage-shadow"}
START_DATE = datetime(2026, 1, 1, tzinfo=timezone.utc)
