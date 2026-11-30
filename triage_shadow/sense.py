"""pr_sense logic: discover PRs, fetch them read-only, store a snapshot.

This module never classifies a PR and never changes anything on GitHub.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone

from triage_shadow import config, db, queries
from triage_shadow.github import GitHub, Cache, QueryTooHeavy

log = logging.getLogger(__name__)

PR_BATCH = 10
CHECK_BATCH = 10
WORKERS = 3  # keep concurrency low to stay clear of secondary rate limits
FAILED_ROLLUPS = {"FAILURE", "ERROR"}


def _signature(node: dict) -> str:
    commits = (node.get("commits") or {}).get("nodes") or []
    rollup = commits[-1]["commit"].get("statusCheckRollup") if commits else None
    return f"{node['updatedAt']}|{(rollup or {}).get('state')}"


def discover(
    client: GitHub, since: date, until: date, created_until: date | None = None
) -> tuple[dict[int, str], int, int]:
    """Return {pr number: cache signature} for open PRs and PRs closed since `since`.

    With `created_until`, PRs opened after that day are left out.
    """
    found: dict[int, str] = {}
    after = None
    while True:
        page = client.query(queries.OPEN_PRS, {"after": after})["repository"]["pullRequests"]
        for node in page["nodes"]:
            if created_until and date.fromisoformat(node["createdAt"][:10]) > created_until:
                continue
            found[node["number"]] = _signature(node)
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    n_open = len(found)

    # Search returns at most 1000 results, so walk the window in short slices.
    n_closed = 0
    created = f" created:<={created_until}" if created_until else ""
    start = since
    while start <= until:
        end = min(start + timedelta(days=2), until)
        q = f"repo:{config.GITHUB_REPO} is:pr is:closed closed:{start}..{end}{created} sort:created-asc"
        after = None
        while True:
            result = client.query(queries.SEARCH_PRS, {"q": q, "after": after})["search"]
            if result["issueCount"] > 1000:
                raise RuntimeError(f"More than 1000 PRs closed in {start}..{end}, use shorter slices")
            for node in result["nodes"]:
                if node and node["number"] not in found:
                    n_closed += 1
                if node:
                    found[node["number"]] = _signature(node)
            if not result["pageInfo"]["hasNextPage"]:
                break
            after = result["pageInfo"]["endCursor"]
        start = end + timedelta(days=1)
        log.info("listed closed PRs up to %s, %s PRs so far", end, len(found))
    return found, n_open, n_closed


def _split_on_timeout(items: list, fetch) -> dict:
    """Run fetch(items). If GitHub times out, halve the batch and retry."""
    try:
        return fetch(items)
    except QueryTooHeavy:
        if len(items) == 1:
            return fetch(items)
        middle = len(items) // 2
        return {**_split_on_timeout(items[:middle], fetch), **_split_on_timeout(items[middle:], fetch)}


def fetch_pulls(client: GitHub, cache: Cache, wanted: dict[int, str]) -> tuple[dict[int, dict], int]:
    pulls, missing = {}, []
    for number, signature in wanted.items():
        cached = cache.get("pr", str(number), signature)
        if cached is None:
            missing.append(number)
        else:
            pulls[number] = cached
    log.info("%s PRs cached, %s to fetch", len(pulls), len(missing))

    def fetch(numbers):
        repo = client.query(queries.pr_batch(numbers))["repository"]
        out = {}
        for number in numbers:
            node = repo[f"p{number}"]
            timeline = node["timelineItems"]
            while timeline["pageInfo"]["hasNextPage"]:
                page = client.query(
                    queries.TIMELINE_PAGE,
                    {"number": number, "after": timeline["pageInfo"]["endCursor"]},
                )["repository"]["pullRequest"]["timelineItems"]
                timeline["nodes"].extend(page["nodes"])
                timeline["pageInfo"] = page["pageInfo"]
            cache.put("pr", str(number), wanted[number], node)
            out[number] = node
        return out

    batches = [missing[i : i + PR_BATCH] for i in range(0, len(missing), PR_BATCH)]
    with ThreadPoolExecutor(WORKERS) as pool:
        for done, result in enumerate(pool.map(lambda b: _split_on_timeout(b, fetch), batches), 1):
            pulls.update(result)
            if done % 25 == 0 or done == len(batches):
                log.info("PR batches %s/%s, rate limit points used %s", done, len(batches), client.points_used)
    return pulls, len(missing)


def commits_of(node: dict) -> list[dict]:
    """All commits we know about, including heads replaced by a force push."""
    found = {n["commit"]["oid"]: n["commit"] for n in node["commits"]["nodes"]}
    for item in node["timelineItems"]["nodes"]:
        if item.get("__typename") == "HeadRefForcePushedEvent":
            for key in ("beforeCommit", "afterCommit"):
                commit = item.get(key)
                if commit:
                    found.setdefault(commit["oid"], commit)
    return list(found.values())


def parse_checks(obj: dict | None) -> list[dict]:
    if not obj:
        return []
    checks = []
    for suite in (obj.get("checkSuites") or {}).get("nodes") or []:
        for run in suite["checkRuns"]["nodes"]:
            checks.append(
                {"name": run["name"], "conclusion": run["conclusion"], "completed_at": run["completedAt"]}
            )
    for context in (obj.get("status") or {}).get("contexts") or []:
        if context["state"] in FAILED_ROLLUPS:
            checks.append(
                {"name": context["context"], "conclusion": "FAILURE", "completed_at": context["createdAt"]}
            )
    return checks


def fetch_checks(client: GitHub, cache: Cache, pulls: dict[int, dict]) -> dict[str, list[dict]]:
    """Failed check names and finish times for every commit whose CI failed."""
    wanted = {}
    for node in pulls.values():
        for commit in commits_of(node):
            state = (commit.get("statusCheckRollup") or {}).get("state")
            if state in FAILED_ROLLUPS:
                wanted[commit["oid"]] = state
    checks, missing = {}, []
    for sha, state in wanted.items():
        cached = cache.get("checks", sha, state)
        if cached is None:
            missing.append(sha)
        else:
            checks[sha] = cached
    log.info("%s failed commits cached, %s to fetch", len(checks), len(missing))

    def fetch(shas):
        repo = client.query(queries.check_batch(shas))["repository"]
        out = {}
        for index, sha in enumerate(shas):
            out[sha] = parse_checks(repo[f"c{index}"])
            cache.put("checks", sha, wanted[sha], out[sha])
        return out

    batches = [missing[i : i + CHECK_BATCH] for i in range(0, len(missing), CHECK_BATCH)]
    with ThreadPoolExecutor(WORKERS) as pool:
        for done, result in enumerate(pool.map(lambda b: _split_on_timeout(b, fetch), batches), 1):
            checks.update(result)
            if done % 50 == 0 or done == len(batches):
                log.info("check batches %s/%s, rate limit points used %s", done, len(batches), client.points_used)
    return checks


def run(weeks: int | None = None, window_start: str | None = None, window_end: str | None = None) -> dict:
    """Store a snapshot. Without a window end this is the live window ending now."""
    weeks = weeks or config.window_weeks()
    window = config.resolve_window(window_start, window_end, weeks)
    taken_at = datetime.now(timezone.utc).replace(microsecond=0)
    if window:
        start = datetime.combine(window[0], time.min, timezone.utc)
        end = datetime.combine(window[1] + timedelta(days=1), time.min, timezone.utc)
        if end > taken_at:
            raise ValueError("The window end date must be before today. Leave it empty for the live window.")
        weeks = round((end - start) / timedelta(weeks=1))
        database = config.history_db_path(*window)
    else:
        start, end = taken_at - timedelta(weeks=weeks), taken_at
        database = config.db_path()
    client = GitHub()  # fails early if the token is missing
    cache = Cache(config.cache_dir())

    wanted, n_open, n_closed = discover(
        client, start.date(), taken_at.date(), created_until=window[1] if window else None
    )
    log.info("discovered %s open and %s closed PRs since %s", n_open, n_closed, start.date())
    pulls, fetched = fetch_pulls(client, cache, wanted)
    checks = fetch_checks(client, cache, pulls)

    summary = {
        "taken_at": taken_at.isoformat(),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "weeks": weeks,
        "open_prs": n_open,
        "closed_prs": n_closed,
    }
    with db.connect(database) as conn:
        summary["snapshot_id"] = db.replace_snapshot(conn, summary, pulls, checks, commits_of)
    summary.update(
        database=database.name, prs_fetched=fetched,
        github_requests=client.requests_made, rate_limit_points=client.points_used,
    )
    log.info("snapshot stored: %s", summary)
    return summary
