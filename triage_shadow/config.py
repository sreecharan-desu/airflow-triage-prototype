"""All thresholds, labels and URLs in one place.

Each value says where it comes from:
  [magpie:<file>]  Airflow's maintainer triage config
  [upstream:<doc>] apache/airflow contributing docs
  [prototype]      my own choice, no source. These need community input.
"""

import os
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GITHUB_REPO = "apache/airflow"


def db_path() -> Path:
    return Path(os.environ.get("TRIAGE_DB", REPO_ROOT / "data" / "workflow.db"))


def cache_dir() -> Path:
    return Path(os.environ.get("TRIAGE_CACHE", REPO_ROOT / "data" / "cache"))


def history_db_path(start: date, end: date) -> Path:
    """A past window gets its own file, so it never replaces the live snapshot."""
    return db_path().with_name(f"backtest-{start}-{end}.db")


def report_path(window: tuple[date, date] | None = None) -> Path:
    if window:
        return REPO_ROOT / "reports" / f"shadow-report-{window[0]}-to-{window[1]}.md"
    return Path(os.environ.get("TRIAGE_REPORT", REPO_ROOT / "reports" / "shadow-report.md"))


def window_weeks() -> int:
    return int(os.environ.get("TRIAGE_WEEKS", "8"))  # [prototype]


def resolve_window(
    start: str | None = None, end: str | None = None, weeks: int | None = None
) -> tuple[date, date] | None:
    """First and last day of a past window, or None for the live window that ends now.

    Arguments win over TRIAGE_WINDOW_START and TRIAGE_WINDOW_END. Without a start
    date the window is `weeks` long.
    """
    start = start or os.environ.get("TRIAGE_WINDOW_START") or None
    end = end or os.environ.get("TRIAGE_WINDOW_END") or None
    if not end:
        if start:
            raise ValueError("A window start date also needs a window end date.")
        return None
    last = date.fromisoformat(end)
    first = date.fromisoformat(start) if start else last - timedelta(weeks=weeks or window_weeks(), days=-1)
    if first > last:
        raise ValueError(f"Window start {first} is after window end {last}.")
    return first, last


# --- Labels [magpie:pr-management-config.md, "Project-specific labels"] ---
LABEL_QUALITY_CLOSE = "closed because of multiple quality violations"
LABEL_READY = "ready for maintainer review"
LABEL_SUSPICIOUS = "suspicious changes detected"
LABEL_OPEN_PR_LIMIT = "closed because of open PR limit"

AREA_LABEL_PREFIX = "area:"  # [magpie:pr-management-config.md, "Identifiers"]

# --- Open PR limit [magpie:pr-management-config.md, "Open PR limit"] ---
MAX_OPEN_PRS = 5

# --- Grace windows [magpie:pr-management-config.md, "Grace windows"] ---
# "Stale-draft close threshold (triaged)". X1 uses it as the time an author
# has to answer a triage note.
UNANSWERED_NOTE_GRACE = timedelta(days=7)

# --- Markers [magpie:pr-management-triage-comment-templates.md] ---
TRIAGE_MARKER = "Pull Request quality criteria"
CONFIRMATION_MARKER = "ready for maintainer review confirmation"
QUALITY_CRITERIA_URL = (
    "https://github.com/apache/airflow/blob/main/contributing-docs/"
    "05_pull_requests.rst#pull-request-quality-criteria"
)

# --- CI check categories [magpie:pr-management-triage-ci-check-map.md] ---
# Order matters, first match wins.
_DOCS = "https://github.com/apache/airflow/blob/main/contributing-docs/"
CI_CATEGORIES = [
    (("static checks", "pre-commit", "prek"), "Pre-commit / static checks", "08_static_code_checks.rst"),
    (("ruff",), "Ruff (linting / formatting)", "08_static_code_checks.rst"),
    (("mypy-",), "mypy (type checking)", "08_static_code_checks.rst"),
    (("unit test", "test-"), "Unit tests", "09_testing.rst"),
    (("docs", "spellcheck-docs", "build-docs"), "Build docs", "11_documentation_building.rst"),
    (("helm",), "Helm tests", "testing/helm_unit_tests.rst"),
    (("k8s", "kubernetes"), "Kubernetes tests", "testing/k8s_tests.rst"),
    (("build ci image", "build prod image", "ci-image", "prod-image"), "Image build", "08_static_code_checks.rst"),
    (("provider",), "Provider tests", "12_provider_distributions.rst"),
]
CI_CATCH_ALL = ("Other failing CI checks", "08_static_code_checks.rst")
STATIC_CHECK_CATEGORIES = {
    "Pre-commit / static checks",
    "Ruff (linting / formatting)",
    "mypy (type checking)",
}


# [prototype] A summary job that fails whenever any other job fails.
AGGREGATE_CHECKS = {"ci passed"}


def ci_categories(check_names) -> list[str]:
    """Categories to name in a comment. Summary jobs only count when alone."""
    specific = [n for n in check_names if n.lower() not in AGGREGATE_CHECKS]
    return sorted({ci_category(n) for n in specific or check_names})


def ci_category(check_name: str) -> str:
    name = check_name.lower()
    for patterns, category, _ in CI_CATEGORIES:
        if any(p in name for p in patterns):
            return category
    return CI_CATCH_ALL[0]


def doc_url(category: str) -> str:
    for _, name, page in CI_CATEGORIES:
        if name == category:
            return _DOCS + page
    if category == CI_CATCH_ALL[0]:
        return _DOCS + CI_CATCH_ALL[1]
    return QUALITY_CRITERIA_URL


# Checks that are not real CI. [magpie:pr-management-quick-merge-config.md,
# "Real-CI patterns" names these as bot checks]
BOT_CHECKS = ("mergeable", "dco", "boring-cyborg")

BOT_LOGINS = {"boring-cyborg", "github-actions", "dependabot", "renovate", "copilot-pull-request-reviewer"}
MAINTAINER_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}

# --- R3 persistent CI failure ---
# [prototype] pr-management-config.md says a triage sweep runs every 1-2 days.
# I wait the upper end of that before calling a failure persistent.
R3_GRACE = timedelta(hours=48)
R3_GRACE_VARIANTS = (timedelta(hours=24), timedelta(hours=96))  # [prototype] report only

# --- R4 possible duplicate ---
R4_FILE_OVERLAP = 0.8  # [prototype] Jaccard over changed file paths
R4_TITLE_OVERLAP = 0.6  # [prototype] Jaccard over title words
R4_MAX_PRS_PER_ISSUE = 4  # [prototype] more than this looks like a tracking issue

# --- R5 objective quality violation ---
# [upstream:05_pull_requests.rst] lists title, description and static checks.
R5_MIN_DESCRIPTION_WORDS = 5  # [prototype] "empty or template only"
R5_GENERIC_TITLES = {  # [upstream:05_pull_requests.rst] examples, plus close variants [prototype]
    "fix bug", "update code", "changes", "fix", "update", "bug fix", "fixes", "minor changes",
}
R5_MAX_FLAGGED_PRS = 3  # [upstream:05_pull_requests.rst] more than 3 flagged PRs may be closed

# --- X1 (not in AIP-124) too many or too fast, and not answering ---
X1_BURST_COUNT = 5  # [prototype] this many PRs opened inside X1_BURST_WINDOW
X1_BURST_WINDOW = timedelta(hours=24)  # [prototype]

# --- Backtest ---
SWEEP_INTERVAL = timedelta(hours=6)  # [prototype]
HORIZONS_DAYS = (7, 14)  # 7 matches the triaged stale-draft window, 14 the untriaged one
# [prototype] With fewer maintainer actions than this, the report says a rule
# cannot be judged.
MIN_ACTIONS_TO_JUDGE = 30
INBOX_BATCH = 10  # [prototype] proposals shown per triage_inbox run
HITL_TIMEOUT = timedelta(hours=72)  # [prototype]
