"""Small read-only GitHub GraphQL client with a disk cache."""

import gzip
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

log = logging.getLogger(__name__)

API_URL = "https://api.github.com/graphql"
MIN_REMAINING = 100


class GitHubError(RuntimeError):
    pass


class TokenError(GitHubError):
    """The token is missing or rejected. Retrying will not help."""


class QueryTooHeavy(GitHubError):
    """GitHub timed out. The caller should ask for less."""


def read_token() -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise TokenError(
            "GITHUB_TOKEN is not set. Create a token with no scopes (read-only public access) "
            "and export it as GITHUB_TOKEN."
        )
    return token


class GitHub:
    def __init__(self, session: requests.Session | None = None, sleep=time.sleep):
        self._session = session or requests.Session()
        self._session.headers.update(
            {"Authorization": f"bearer {read_token()}", "User-Agent": "airflow-triage-prototype"}
        )
        self._sleep = sleep
        self.requests_made = 0
        self.points_used = 0

    def query(self, query: str, variables: dict | None = None, attempts: int = 5) -> dict:
        # Hard read-only guard: only plain queries ever leave this process.
        if not query.lstrip().startswith("query") or "mutation" in query:
            raise GitHubError("Only GraphQL queries are allowed. This tool never writes to GitHub.")
        for attempt in range(1, attempts + 1):
            try:
                response = self._session.post(
                    API_URL, json={"query": query, "variables": variables or {}}, timeout=60
                )
            except requests.RequestException as error:
                # Report the type only, so request details never reach the logs.
                reason = type(error).__name__
                if attempt == attempts:
                    raise QueryTooHeavy(f"GitHub request failed: {reason}") from None
                self._sleep(2**attempt)
                continue
            self.requests_made += 1

            if response.status_code == 401:
                raise TokenError("GitHub rejected GITHUB_TOKEN (HTTP 401).")
            if response.status_code in (403, 429):
                wait = self._retry_wait(response)
                log.warning("GitHub rate limit (HTTP %s), waiting %ss", response.status_code, wait)
                if attempt == attempts:
                    raise GitHubError(f"GitHub kept rate limiting (HTTP {response.status_code}).")
                self._sleep(wait)
                continue
            if response.status_code >= 500:
                if attempt >= 2:
                    raise QueryTooHeavy(f"GitHub returned HTTP {response.status_code}")
                self._sleep(2)
                continue
            if response.status_code != 200:
                raise GitHubError(f"GitHub returned HTTP {response.status_code}")

            payload = response.json()
            errors = payload.get("errors")
            if errors:
                types = {e.get("type") for e in errors}
                if "RATE_LIMITED" in types:
                    self._sleep(self._retry_wait(response))
                    continue
                messages = "; ".join(str(e.get("message", ""))[:200] for e in errors[:3])
                if "timeout" in messages.lower() or "something went wrong" in messages.lower():
                    raise QueryTooHeavy(messages)
                raise GitHubError(f"GraphQL error: {messages}")
            data = payload["data"]
            self._respect_budget(data.get("rateLimit"))
            return data
        raise GitHubError("GitHub query failed after retries")

    @staticmethod
    def _retry_wait(response) -> int:
        if response.headers.get("retry-after"):
            return int(response.headers["retry-after"])
        reset = response.headers.get("x-ratelimit-reset")
        if reset and response.headers.get("x-ratelimit-remaining") == "0":
            return max(int(reset) - int(time.time()), 0) + 5
        return 60

    def _respect_budget(self, rate: dict | None) -> None:
        if not rate:
            return
        self.points_used += rate.get("cost", 0)
        if rate.get("remaining", MIN_REMAINING) >= MIN_REMAINING:
            return
        reset = datetime.fromisoformat(rate["resetAt"].replace("Z", "+00:00"))
        wait = max((reset - datetime.now(timezone.utc)).total_seconds(), 0) + 5
        log.warning("Only %s rate limit points left, waiting %.0fs", rate["remaining"], wait)
        self._sleep(wait)


class Cache:
    """One gzipped JSON file per object. An entry is valid while its signature matches."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, kind: str, key: str) -> Path:
        return self.root / kind / f"{key}.json.gz"

    def get(self, kind: str, key: str, signature: str):
        path = self._path(kind, key)
        if not path.exists():
            return None
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                entry = json.load(handle)
        except (OSError, EOFError, ValueError):
            return None
        return entry["value"] if entry.get("signature") == signature else None

    def put(self, kind: str, key: str, signature: str, value) -> None:
        path = self._path(kind, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as handle:
            json.dump({"signature": signature, "value": value}, handle)
        tmp.replace(path)
