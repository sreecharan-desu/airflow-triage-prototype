# Demo and recording script

A 3–5 minute walkthrough of the prototype. The demo uses a small synthetic
workflow database, so it needs no GitHub token, no network access and stays the
same every time. The PR numbers and logins (`900001`+, `demo-contributor-*`) are
made up. Do not cite demo data as real results; the committed shadow reports are
the real measurements.

## One-time setup

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[test]" \
  --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt
source env.sh
airflow db migrate
```

## Start the demo

Use a separate workflow database so the real `data/workflow.db` is untouched.

```bash
source env.sh
export TRIAGE_DB="$PWD/data/demo.db"
python scripts/seed_demo.py --db "$TRIAGE_DB" --force
export AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_ALL_ADMINS=True
airflow standalone
```

`airflow standalone` prints the UI address (`http://localhost:8080` by default)
and starts the API server, scheduler, dag processor and triggerer. Leave it
running. All-admins is only for local recording; stop Airflow afterwards.

In a second terminal, with the same environment (`source env.sh` and
`export TRIAGE_DB="$PWD/data/demo.db"`), trigger one inbox run:

```bash
airflow dags unpause triage_inbox
airflow dags trigger triage_inbox
```

Or do the same from the UI: **Dags → triage_inbox → unpause → Trigger**.
Within a few seconds **Browse → Required Actions** should show four cases:
`R4 PR #900002`, `R5 PR #900003`, `R3 PR #900004` and `X1 PR #900005`.

Each case is a mapped `HITLOperator` task waiting for a person. The DAG moves
only when you answer an item; nothing is posted to GitHub.

## Suggested video outline (about 3½ minutes)

| Time | Screen | Say / show |
|---|---|---|
| 0:00–0:25 | README top | This is a shadow-mode prototype of the deterministic triage rules from WIP AIP-124, written as four Airflow 3 Dags. It reads GitHub read-only, keeps proposals in a separate SQLite ledger, and never writes to GitHub. |
| 0:25–1:00 | Repo: `dags/`, `triage_shadow/`, `reports/` | Four Dags: `pr_sense` (GraphQL snapshot, no classification), `pr_triage` (deterministic R3/R4/R5 + X1), `triage_inbox` (native `HITLOperator`), `shadow_report` (backtest). Point at the AIP-124 mapping table in the README. |
| 1:00–2:15 | Airflow UI: Dags filtered `aip-124`, then Required Actions | Show the four Dags and the `triage_inbox` DAG docs. Open Required Actions, pick the R4 duplicate case. Read the evidence, the older PR, file/title overlap, and the proposed comment. |
| 2:15–2:45 | HITL form | Choose **Approve**, add an optional note (for example `Looks duplicate, thanks`), submit. Back in the DAG run, open the `record_decision` mapped task log: it records the approval and prints the exact `gh pr comment` command for a person to run by hand, not executed by Airflow. Optionally show the `decisions` table with `sqlite3`. |
| 2:45–3:20 | `reports/shadow-report.md` and README results | Headline: in Jul–Aug strict precision for R3/R4/R5 was 22%/14%/13% against base rates of 2.9%/0.5%/2.9%, recall 37%/29%/37%. In the latest window there were only 1–2 maintainer triage notes, so the rules cannot be judged there. **Neither window supports posting without a person.** Mention the report's honesty about force-push history loss and that 268 of 269 Jul–Aug triage notes came from one maintainer's Magpie comments. |
| 3:20–3:40 | README "Limitations" / "What this is not" | R1/R2/R6, `pr_review`, model classification and webhooks are not built; thresholds marked `[prototype]` are guesses; this is not an Apache project. Ask for feedback on the shadow-mode quality gate and what would be most useful next. |

If a live UI glitch gets in the way, fall back to the committed screenshots in
`docs/screenshots/`; they show the same pages from real PR data.

## Optional shots to show after the approval

```bash
sqlite3 "$TRIAGE_DB" "select proposal_id, decision, decided_by, note, decided_at from decisions order by id desc limit 3;"
sqlite3 "$TRIAGE_DB" "select id, rule_id, pr, action, status from proposals order by id;"
sqlite3 "$TRIAGE_DB" "select rendered from decisions order by id desc limit 1;"
```

The last query shows the stored approval and the rendered `gh` command. The PR
is never changed by this prototype.

## Pre-flight checklist

- [ ] `.venv/bin/pytest -q` passes (118 tests, no network needed).
- [ ] `data/demo.db` is freshly seeded with `--force` and shows four Required
      Actions after `triage_inbox` runs.
- [ ] Browser at 100% or 90% zoom, 1440–1600 px wide; close notifications and
      unrelated tabs. Text in the HITL form is dense, so zoom in when reading the
      proposed comment.
- [ ] Reports open in a second tab or editor: `reports/shadow-report.md` and
      `reports/shadow-report-2026-07-01-to-2026-08-31.md`.
- [ ] Stop `airflow standalone` after recording.

## Using real data instead

For a live run against apache/airflow, leave `TRIAGE_DB` unset (or point it at
`data/workflow.db`), export a read-only `GITHUB_TOKEN`, and run:

```bash
airflow dags test pr_sense -c '{"weeks": 2}'   # fetch takes several minutes
airflow dags test pr_triage
airflow dags test shadow_report
```

The first 8-week fetch takes roughly 15 minutes; the synthetic demo above avoids
waiting during a recording.
