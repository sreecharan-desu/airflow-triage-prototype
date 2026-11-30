"""Take screenshots of the local Airflow UI for the README.

Needs a running `airflow standalone` on localhost with
AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_ALL_ADMINS=True, so there is no password to
type or store, and a triage_inbox run that is waiting for answers.

    python scripts/screenshots.py http://127.0.0.1:8098
"""

import sys
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
WIDTH = 1500


def first_pending_case(base: str) -> tuple[str, int]:
    token = requests.get(f"{base}/auth/token", timeout=30).json()["access_token"]
    found = requests.get(
        f"{base}/api/v2/dags/triage_inbox/dagRuns/~/hitlDetails",
        params={"response_received": "false", "limit": 100},
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    ).json()["hitl_details"]
    if not found:
        raise SystemExit("No pending case. Trigger pr_triage and wait for triage_inbox.")
    task = min((h["task_instance"] for h in found), key=lambda t: t["map_index"])
    return task["dag_run_id"], task["map_index"]


def main(base: str) -> None:
    if urlparse(base).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("Only a local Airflow is supported.")
    OUT.mkdir(parents=True, exist_ok=True)
    run_id, map_index = first_pending_case(base)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": 900}, color_scheme="light")

        def shot(name, path, ready, height=900, width=WIDTH, click=None, enlarge=False):
            page.set_viewport_size({"width": width, "height": height})
            page.goto(base + path, wait_until="networkidle")
            if click:
                page.get_by_role("button", name=click).click()
            page.get_by_text(ready).first.wait_for(timeout=30000)
            page.wait_for_timeout(2000)  # let tables and Markdown settle
            if enlarge:  # the docs window has a resize handle in its corner
                box = page.get_by_role("dialog").bounding_box()
                page.mouse.move(box["x"] + box["width"] - 6, box["y"] + box["height"] - 6)
                page.mouse.down()
                page.mouse.move(width - 250, height - 40, steps=15)
                page.mouse.up()
                page.wait_for_timeout(500)
            page.screenshot(path=OUT / f"{name}.png")
            print(OUT / f"{name}.png")

        shot("dag-list", "/dags?tags=aip-124", "triage_inbox", height=800)
        shot("dag-docs", "/dags/triage_inbox", "How to answer", height=1250, click="Dag Docs", enlarge=True)
        shot("required-actions", "/required_actions", "R4 PR #", width=1800)
        shot(
            "hitl-form",
            f"/dags/triage_inbox/runs/{quote(run_id)}/tasks/review_proposal.ask_maintainer/mapped/{map_index}/required_actions",
            "Nothing is posted automatically",
            height=1700,
        )
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080")
