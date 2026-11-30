# airflow-triage-shadow

A shadow mode version of the deterministic PR triage rules from AIP-124, which
is still a work in progress, written as Airflow 3 Dags.

This is my own prototype. It is not an Apache project, it is not endorsed by
Apache Airflow, and AIP-124 is still a draft that may change.

It reads apache/airflow pull requests, applies fixed rules, and keeps the
results in a local SQLite file. It never writes to GitHub.

The AIP asks what quality gate is needed before leaving shadow mode. This
prototype tries to put numbers on that.

## How it maps to AIP-124

| AIP-124 | Here |
|---|---|
| `pr_sense`: discovery, never classifies or mutates | `dags/pr_sense.py`, GraphQL queries only, emits the snapshot Asset |
| `pr_triage`: Asset batch, applies rules, never waits for humans | `dags/pr_triage.py`, writes typed proposal rows, emits the proposals Asset |
| HITL inbox | `dags/triage_inbox.py`, one `HITLOperator` per pending proposal |
| `pr_review` | Not built |
| Separate workflow database | SQLite at `TRIAGE_DB`, not Airflow Variables or XCom |
| R3 persistent CI failure, feedback or draft only | Comment first, draft if the PR already had a triage note. Never close |
| R4 possible duplicate, HITL always | Flags the newer PR, a person decides |
| R5 objective quality violation, shadow first | Comment, or route to a maintainer. Closing is never proposed directly |
| R1, R2, R6 | Not built, they need judgment |
| Shadow comparison | `dags/shadow_report.py` |

X1 is an extra rule that is **not in AIP-124**. It comes from a suggestion in the
dev@ thread: authors who open many PRs, or open them very fast, and do not
answer.

The AIP says Variables and XCom are not a ledger. XCom is only used here to pass
the proposal text and the answer between tasks in `triage_inbox`. Proposals and
decisions live in the workflow database.

## The rules

All thresholds are in `triage_shadow/config.py`. Each one is marked with its
source: a Magpie config file, the Airflow contributing docs, or `[prototype]`
for values I picked myself.

R3, R5 and X1 skip drafts, bots and maintainers' own PRs.

- **R3**: a check failed on the head commit and 48 hours passed with no push or
  reply from the author. Skipped if that head already has a triage note.
- **R4**: a newer open PR closes the same issue as an older one (up to 4 PRs per
  issue, more looks like a tracking issue), or changes nearly the same files
  (overlap 0.8) with a similar title (0.6). Same base branch only.
- **R5**: generic title, description that is empty or only the template, or
  failing static checks. More than 3 flagged PRs by one author routes to a
  maintainer.
- **X1**: a triage note unanswered for 7 days, and the author has more than 5
  open non-draft PRs or opened 5 within 24 hours.

## Setup

Python 3.12 or 3.13.

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[test]" \
  --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.12.txt
source env.sh            # AIRFLOW_HOME=.airflow, Dags folder, database path
airflow db migrate
```

Plain `pip install -e ".[test]"` with the same `--constraint` also works.

### GitHub token

Create a token with **no scopes** (classic token with every box unchecked, or a
fine grained token limited to public repositories, read only). That is enough to
read public data and cannot write anything.

```bash
export GITHUB_TOKEN=...
```

The token is only read from this variable. It is not stored in the database, the
cache, the logs or the report. As a second guard the client refuses to send
anything that is not a GraphQL query.

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `TRIAGE_DB` | `data/workflow.db` | Workflow database |
| `TRIAGE_CACHE` | `data/cache` | Cached GitHub responses |
| `TRIAGE_WEEKS` | `8` | Window for closed and merged PRs |
| `TRIAGE_REPORT` | `reports/shadow-report.md` | Report output |

## Running

One Dag at a time, no scheduler needed:

```bash
airflow dags test pr_sense        # fetch the snapshot
airflow dags test pr_triage       # create proposals
airflow dags test shadow_report   # write reports/shadow-report.md
```

`pr_sense` takes a smaller window with `-c '{"weeks": 3}'`.

The first fetch takes a while. Later runs only fetch PRs whose `updatedAt` or CI
state changed.

With the scheduler and UI:

```bash
airflow standalone
```

Unpause the four Dags. `pr_sense` runs every 6 hours, `pr_triage` starts when the
snapshot Asset updates, and `triage_inbox` starts when new proposals are ready.
`shadow_report` is manual.

### Answering the inbox

In the UI open **Required Actions**. Each item shows the evidence and the exact
comment and `gh` command. Choose Approve, Dismiss or Route to maintainer.

Approve only stores the decision. The rendered command is in the `record` task
log and in the database:

```bash
sqlite3 data/workflow.db "select rendered from decisions order by id desc limit 1"
```

Copy and run it yourself if you want it posted. This tool will not.

Each run shows 10 proposals (the `limit` param). An item with no answer after 72
hours fails and the proposal stays pending. Nothing is decided by timeout.

`airflow dags test triage_inbox` also works, but it waits until the items are
answered through the UI or REST API of an `airflow api-server` that uses the same
`AIRFLOW_HOME`.

## Backtest results

The full report is in [reports/shadow-report.md](reports/shadow-report.md).
These numbers are from one run on 2026-11-30 with `airflow dags test pr_sense`,
`pr_triage` and `shadow_report`.

- Window: 2026-10-05 10:15 to 2026-11-30 10:15 UTC, the full 8 weeks.
- Data: 3727 PRs, 984 open at snapshot time and 2743 closed or merged in the
  window.
- First fetch: 3725 PRs, 697 requests, 1366 of the 5000 hourly rate limit
  points, about 15 minutes.
- Second fetch with the cache: 8 PRs fetched again, 84 requests, about 4.5
  minutes, nearly all of it listing PRs.
- Proposals on the current snapshot: 138 (R3 76, R4 31, R5 31, X1 0).

7 day horizon:

| Rule | Backtest proposals | Strict precision | Strict base rate | Any triage step | Any-step base rate | Recall |
|---|---|---|---|---|---|---|
| R3 | 155 | 0/136 | 0.0% | 0/136 | 0.6% | 0/2 |
| R4 | 57 | 0/48 | 0.2% | 4/48 (8%) | 0.5% | 1/30 (3%) |
| R5 | 115 | 0/98 | 0.0% | 1/98 (1%) | 0.6% | 0/1 |
| X1 (not in AIP) | 0 | none judged | 0.0% | none judged | 0.6% | no actions |

14 day horizon: R3 any step 2/119 (2%), R4 any step 4/43 (9%), R5 any step 1/90
(1%). Strict precision stays at zero for all three.

### How it was measured

- The rules are replayed every 6 hours across the window. A rule only sees data
  dated at or before that moment, with the exceptions listed under Limitations.
- Only the first proposal per PR (per pair for R4) counts.
- Strict precision: after the proposal and within the horizon, a maintainer did
  the matching thing. R3: a triage note about CI, or a draft conversion while CI
  was failing. R4: one PR of the pair was closed with a duplicate or superseded
  comment. R5: the quality violation label, or a triage note about CI, title or
  description.
- A triage note is a comment, or a block folded into the PR description, that
  carries the marker from the Magpie comment templates.
- A maintainer is anyone with OWNER, MEMBER or COLLABORATOR on a loaded PR or
  comment, or who merged a loaded PR. Bots do not count.
- Proposals too recent to have had the full horizon are left out unless they
  already matched.
- Base rate: the same test on every eligible open PR at every sweep, with no
  rule.
- Recall: of the PRs with a matching maintainer action in the window, how many
  were proposed at any time before it.

### What the numbers mean

**These numbers cannot support a decision to leave shadow mode.** They also do
not show that the rules are wrong.

- For R3, R5 and X1 there is almost nothing to compare with: 2, 1 and 0
  maintainer actions in 8 weeks. Among the loaded PRs there are 51 marked
  maintainer triage notes from July, 8 from August and 1 inside the window, even
  though earlier months only count PRs that were still open on 5 October. In the
  window, bots recorded 85 draft conversions and 170 closes, which are not
  counted as maintainer judgment.
- R4 is the only rule with enough actions (30, just at my minimum). It caught 1.
  Of the 29 misses, 13 had no older PR that looked similar to the rule, 12 named
  a PR that was not open at the same time or not loaded, 3 matched a different PR
  or only between sweeps, and 1 had a bot author. The current signals are too
  narrow for how PRs actually get superseded.
- Descriptive only: 11% of PRs proposed by R3 had merged by the end of the data,
  against 42% of all eligible PRs, and 10% were closed by a bot against 5%. Older
  and stuck PRs are more likely to be proposed, so this is not evidence that the
  rule is right.

My suggestion for the AIP's open question: do not rely on matching past
behaviour. Let maintainers answer shadow proposals in the inbox and gate each
rule on those answers, for example at least 30 decisions and an agreed approval
rate. The `decisions` table already records this. Nobody has agreed to these
numbers, and no real decisions have been collected yet.

## Tests

```bash
pytest
```

Rules, the ground truth classifier, the replay, the workflow database, the
GitHub client guard and the Dag imports are covered with small hand written
fixtures. Tests do not need network access or a token.

## Limitations

Backtest:

- Changed files are the final list, so R4 can use files added later.
- A CI re-run replaces the earlier result.
- GitHub gives no push time for a normal push, so head order uses commit dates,
  corrected for force pushes.
- Only the last 40 commits, 15 description edits and 100 files of a PR are read.
- 723 of 2358 commits with a failed status had no failed or timed out check. The
  ones I spot checked only had cancelled runs. They are not treated as failing.
- Author association and the maintainer list are as of today. Private org
  membership is not visible, so some maintainers may be missed.
- The duplicate classifier is a keyword match on closing comments. It will be
  wrong sometimes.
- Informal feedback such as "please rebase" or "static checks fail" without the
  marker is not counted.
- PRs closed before the window are not loaded.

Rules:

- Merge conflicts, unresolved review threads and workflow approvals are not
  checked.
- Of the quality criteria, only title, empty description and static checks are
  covered. Imperative mood, coherent changes and the disclosure section are not.
- R4 only compares PRs that are open at the same time.
- The `[prototype]` thresholds in `config.py` are untested guesses. They were not
  tuned against the backtest.

Workflow:

- `pr_sense` polls. There is no webhook, and every run lists all PRs again.
- The database keeps only the latest snapshot, plus all proposals and decisions.
- The comment text follows the Magpie marker and bullet format, but the wording
  is mine and the Magpie footer is left out. Magpie folds some feedback into the
  PR description. Here only a comment is rendered.
- Approving rechecks the PR against the latest snapshot, not against live
  GitHub. Run `pr_sense` first if the snapshot is old.
- Only one inbox run is active at a time, so unanswered items can delay the next
  run for up to 72 hours.
- The inbox has no committer check. Anyone who can respond in your Airflow can
  decide.
- Tried only on one machine with SQLite, using `dags test` and `standalone`.

## License

Apache License 2.0, see `LICENSE`. Label names, thresholds and comment wording
follow Airflow's public contributing docs and Magpie triage configuration.
