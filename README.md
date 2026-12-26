# airflow-triage-prototype

A shadow mode version of the deterministic PR triage rules from AIP-124, which
is still a work in progress, written as Airflow 3 Dags.

This is my own prototype. It is not an Apache project, it is not endorsed by
Apache Airflow, and AIP-124 is still a draft that may change.

It reads apache/airflow pull requests, applies fixed rules, and keeps the
results in a local SQLite file. It never writes to GitHub.

The AIP asks what quality gate is needed before leaving shadow mode. This
prototype tries to put numbers on that.

It is a reference prototype and shadow-backtest evidence, not production code,
and it is not Airflow's current triage tooling. Airflow's maintainer triage docs
now point to the `pr-management-triage` local skill in `apache/magpie`.

[![Watch the 68 second demo](docs/demo-poster.png)](docs/demo.mp4)

[Watch the 68 second demo](docs/demo.mp4) (captioned, no audio). The PRs in the
UI walkthrough are made up; the backtest numbers are from the reports.

## At a glance

- **What works:** `pr_sense` (GraphQL snapshot, no classification) →
  `pr_triage` (deterministic rules R3, R4, R5 plus an extra X1 from the dev@
  thread) → SQLite proposals → `triage_inbox` (native Airflow `HITLOperator`
  Required Actions) → `shadow_report` (replay backtest). It never writes to
  GitHub; approving only records the decision and renders the `gh` command a
  person can run.
- **Headline result:** in July–August, strict precision for R3/R4/R5 was
  22% / 14% / 13% against base rates of 2.9% / 0.5% / 2.9%, with recall
  37% / 29% / 37%. In the latest window there were only 1–2 maintainer triage
  notes, too few to judge the rules. **Neither window supports posting without
  a person.**
- **Suggested gate (nobody has agreed to this):** stay in shadow mode, collect
  maintainer answers in the inbox, and gate each rule on those answers, for
  example at least 30 decisions and an agreed approval rate.
- **Walkthrough:** [docs/DEMO.md](docs/DEMO.md) has a 3½-minute offline
  recording script using a synthetic database, with no token or network needed.

## How it maps to AIP-124

| AIP-124 | Here |
|---|---|
| `pr_sense`: discovery, never classifies or mutates | `dags/pr_sense.py`, GraphQL queries only, emits the snapshot Asset |
| `pr_triage`: Asset batch, applies rules, never waits for humans | `dags/pr_triage.py`, writes typed proposal rows, emits the proposals Asset |
| HITL inbox | `dags/triage_inbox.py`, one `HITLOperator` per pending proposal, native Airflow UI only |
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
| `TRIAGE_WEEKS` | `8` | Length of the window |
| `TRIAGE_WINDOW_END` | empty | Last day of a past window, see below |
| `TRIAGE_WINDOW_START` | empty | First day of a past window |
| `TRIAGE_REPORT` | `reports/shadow-report.md` | Report output for the live window |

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

### Demo without a token

`scripts/seed_demo.py` builds a small synthetic workflow database with one
pending case per rule, so the UI can be shown offline and gives the same result
every time:

```bash
source env.sh
export TRIAGE_DB="$PWD/data/demo.db"
python scripts/seed_demo.py --db "$TRIAGE_DB" --force
export AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_ALL_ADMINS=True   # local recording only
airflow standalone
```

Then unpause and trigger `triage_inbox` from the UI or with
`airflow dags unpause triage_inbox && airflow dags trigger triage_inbox`.
**Browse → Required Actions** shows four cases (`#900001`+,
`demo-contributor-*`). Those PRs are made up and must not be cited as results;
the committed shadow reports are the real measurements. See
[docs/DEMO.md](docs/DEMO.md) for the full recording script and checklist.

### Backtest on a past window

Give both Dags the same dates. The end date is included.

```bash
window='{"window_start": "2026-07-01", "window_end": "2026-08-31"}'
airflow dags test pr_sense -c "$window"
airflow dags test shadow_report -c "$window"
```

The same dates can come from `TRIAGE_WINDOW_START` and `TRIAGE_WINDOW_END`.
Without a start date the window is `weeks` long. Unset the variables afterwards,
or the scheduled `pr_sense` keeps fetching the past window.

A past window is written to `data/backtest-<start>-<end>.db` and its report to
`reports/shadow-report-<start>-to-<end>.md`. It does not touch the live workflow
database, updates no Asset and is never triaged. It reuses the same cache, so
PRs already fetched are not fetched again.

With the scheduler and UI:

```bash
airflow standalone
```

Unpause the four Dags. `pr_sense` runs every 6 hours, `pr_triage` starts when the
snapshot Asset updates, and `triage_inbox` starts when new proposals are ready.
`shadow_report` is manual.

Airflow's log servers listen on all network interfaces in `standalone`, even if
the API server is bound to localhost. To keep every port local, run the parts
separately:

```bash
export AIRFLOW__API__HOST=127.0.0.1
airflow db migrate
airflow api-server &
airflow dag-processor &
airflow scheduler --skip-serve-logs
```

### Answering the inbox

Open **Browse, Required Actions**. Each item is named like
`R4 PR #123: may duplicate #100` and shows the PR, the evidence, the proposed
action and the comment a person could paste.

| Choice | What is stored and shown |
|---|---|
| Approve | The approval. The `gh` command appears in the `record_decision` log |
| Dismiss | The dismissal. Not asked again for the same commit |
| Route to area maintainer | The handover. The log shows an add-reviewer command |

`note` and the maintainer login are optional. This Airflow version only supports
plain option labels in `HITLOperator`, so the choices are explained in the item
text and the docs.

Nothing is posted. The command is also in the database:

```bash
sqlite3 data/workflow.db "select rendered from decisions order by id desc limit 1"
```

Each run shows 10 proposals (the `limit` param). An item with no answer after 72
hours fails and the proposal stays pending. Nothing is decided by timeout.

`airflow dags test triage_inbox` also works, but it waits until the items are
answered through the UI or REST API of an `airflow api-server` that uses the same
`AIRFLOW_HOME`.

## Screenshots

Airflow 3.4.0, its own UI with no plugin or custom styling. Taken on localhost
against a copy of the workflow database, with
`AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_ALL_ADMINS=True`, so no password was used.
The names and titles shown are public data from apache/airflow.

Dag list, filtered by the `aip-124` tag:

![Dag list](docs/screenshots/dag-list.png)

Dag documentation:

![Dag documentation](docs/screenshots/dag-docs.png)

Required Actions list:

![Required Actions](docs/screenshots/required-actions.png)

One proposal waiting for an answer:

![HITL form](docs/screenshots/hitl-form.png)

To take them again, start Airflow as above with the all admins setting, run
`pr_triage`, then:

```bash
uv pip install -e ".[screenshots]"
playwright install chromium
python scripts/screenshots.py http://127.0.0.1:8080
```

## Backtest results

Two windows, same code, same rules and thresholds:

| | Latest window | Past window |
|---|---|---|
| Report | [shadow-report.md](reports/shadow-report.md) | [shadow-report-2026-07-01-to-2026-08-31.md](reports/shadow-report-2026-07-01-to-2026-08-31.md) |
| Window (UTC) | 2026-10-05 10:58 to 2026-11-30 10:58, 8 weeks | 2026-07-01 to 2026-08-31, both days included |
| Data fetched | 2026-11-30 10:58 | 2026-11-30 10:41 |
| PRs loaded | 3735: 983 open, 2752 closed or merged in the window | 3225: 100 still open, 3125 closed or merged since 1 July |
| Maintainer triage notes in the window | 1 | 269 |
| Proposals can be scored after the window end | no | yes, data runs to November |

The past window was chosen because maintainers left many triage notes then. It
was picked for having something to compare with, so it is not a random sample.

7 day horizon, latest window:

| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any step base rate | Recall |
|---|--:|--:|--:|--:|--:|--:|
| R3 | 154 | 0/138 | 0.0% | 0/138 | 0.6% | 0/2 |
| R4 | 58 | 0/49 | 0.2% | 4/49 (8%) | 0.5% | 1/31 (3%) |
| R5 | 118 | 0/100 | 0.0% | 1/100 (1%) | 0.6% | 0/1 |
| X1 (not in AIP) | 0 | none judged | 0.0% | none judged | 0.6% | no actions |

7 day horizon, July and August:

| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any step base rate | Recall |
|---|--:|--:|--:|--:|--:|--:|
| R3 | 128 | 28/128 (22%) | 2.9% | 39/128 (30%) | 6.4% | 37/99 (37%) |
| R4 | 118 | 16/118 (14%) | 0.5% | 49/118 (42%) | 3.0% | 20/70 (29%) |
| R5 | 159 | 20/159 (13%) | 2.9% | 41/159 (26%) | 6.4% | 37/100 (37%) |
| X1 (not in AIP) | 12 | 0/12 | 0.0% | 4/12 (33%) | 6.4% | 0/23 |

14 day horizon, strict precision then any triage step:

| Rule | Latest window | July and August |
|---|---|---|
| R3 | 0/120, 2/120 (2%) | 37/128 (29%), 50/128 (39%) |
| R4 | 0/43, 4/44 (9%) | 19/118 (16%), 61/118 (52%) |
| R5 | 0/92, 1/92 (1%) | 34/159 (21%), 57/159 (36%) |
| X1 | none judged | 0/12, 4/12 (33%) |

The latest live snapshot has 137 pending proposals (R3 75, R4 31, R5 31, X1 0).

### How it was measured

Both windows:

- The rules are replayed every 6 hours across the window. A rule only sees data
  dated at or before that moment, with the exceptions listed under Limitations.
- Only the first proposal per PR (per pair for R4) counts.
- Strict precision: after the proposal and within the horizon, a maintainer did
  the matching thing. R3: a triage note about CI, or a draft conversion while CI
  was failing. R4: one PR of the pair was closed with a duplicate or superseded
  comment. R5: the quality violation label, or a triage note about CI, title or
  description. X1: the label, or a note about flagged PRs or author silence.
- A triage note is a comment, or a block folded into the PR description, that
  carries the marker from the Magpie comment templates.
- A maintainer is anyone with OWNER, MEMBER or COLLABORATOR on a loaded PR or
  comment, or who merged a loaded PR. Bots do not count. The list is built per
  window.
- Base rate: the same test on every eligible open PR at every sweep, with no
  rule.
- Recall: of the PRs with a matching maintainer action in the window, how many
  were proposed at any time before it.

Different between them:

- Latest window: data stops at the window end. A proposal too recent to have had
  the full horizon is left out unless it already matched.
- Past window: actions up to the horizon after a proposal count even if they fall
  after 31 August, so nothing is left out. Recall still only counts actions
  inside the window.

Commands used:

```bash
airflow dags test pr_sense
airflow dags test pr_triage
airflow dags test shadow_report
window='{"window_start": "2026-07-01", "window_end": "2026-08-31"}'
airflow dags test pr_sense -c "$window"
airflow dags test shadow_report -c "$window"
```

The past window fetch took about 15 minutes: 2943 PRs fetched, 282 taken from the
cache, 605 requests and 1135 rate limit points.

### What the numbers mean

**Neither window supports posting these proposals without a person.**

- In July and August, R3, R4 and R5 did much better than picking a PR at random.
  Still, within 7 days roughly 4 in 5 or more proposals saw no matching
  maintainer step (78% for R3, 86% for R4, 87% for R5), and the three
  rules found only 29% to 37% of the matching cases.
- That agreement leans on one person: 268 of the 269 triage notes came from the
  same maintainer, in batches, using the Magpie comment format. All were written before
  16 August. These numbers partly measure how close the rules are to that
  maintainer's tooling.
- The latest window cannot judge R3, R5 or X1 (2, 1 and 0 maintainer actions).
  A zero there is not evidence that a rule is wrong.
- R4 differs a lot between windows: recall 29% against 3%, any step precision 42%
  against 8%. Both have enough actions by my minimum, the latest only just (31).
  I do not know why they differ, so I would not quote either one alone.
- R4 misses in July and August (50): 30 had no older PR that looked similar to the
  rule, 15 named a PR that was not open at the same time or not loaded, 5 matched
  a different PR or only between sweeps.
- R3 misses (62): for 27 the head commit was not known, 13 PRs were drafts, 10
  were inside the 48 hour grace, 12 had other reasons. R5 misses (63): 27 unknown
  head, 17 drafts, 14 with no violation the rule checks, 5 other.
- R5 is mostly the static check test (152 of 159 proposals). The title and empty
  description tests made 8 proposals and none matched strictly, so this says
  little about them.
- X1 made 12 proposals with no strict match. 22 of its 23 misses were drafts,
  which the rule skips.
- R3 grace in July and August (precision, recall): 24 h 15% and 45%, 48 h 22% and
  37%, 96 h 20% and 26%. I kept 48 hours. Choosing a value from this table would
  be fitting to the data it is measured on.

**The replay has a large blind spot.** GitHub no longer returns the replaced
commit for most force pushes (94% in July and August, 84% in the latest data).
So the head commit was unknown for 38% and 20% of eligible PR sweeps. R3 and the
R5 static check test cannot fire there. My first version of this report did not
say this. Running the replay forward from stored snapshots would avoid it.

My suggestion for the AIP's open question: keep shadow mode, let maintainers
answer proposals in the inbox, and gate each rule on those answers, for example
at least 30 decisions and an agreed approval rate. Nobody has agreed to these
numbers, and no real decisions have been collected yet.

### What changed between the two versions of the report

The rules, thresholds and ground truth classifier are the same as in the first
version: `rules.py`, `truth.py`, `text.py` and `model.py` are not touched.
`backtest.py` can now use data from after a window ends, which changes nothing
for the latest window. Also added: the past window option, a data coverage table,
a separate miss reason for an unknown head commit, and a tidier layout. The latest window numbers
moved slightly because the snapshot is newer. The wording of rendered comments
changed to one sentence per line, which no number depends on.

## Tests

```bash
pytest
```

Rules, the ground truth classifier, the replay, past windows, the workflow
database, the inbox text, the offline demo seed, the GitHub client guard and the
Dags are covered with small hand written fixtures. Tests do not need network
access or a token. GitHub Actions runs `pytest -q` on pushes to `main` and on
pull requests.

## Limitations

Backtest:

- Changed files are the final list, so R4 can use files added later.
- A CI re-run replaces the earlier result.
- Most commits replaced by a force push are gone, see above.
- GitHub gives no push time for a normal push, so head order uses commit dates,
  corrected by force push times where GitHub still returns the commit.
- Only the last 40 commits, 15 description edits and 100 files of a PR are read.
- Many commits with a failed status have no failed or timed out check (620 of
  1883 in the latest window, 362 of 1521 in July and August). The 16 I spot
  checked had cancelled runs and no failure that I saw. They are not treated as failing.
- Author association and the maintainer list are as of today. Private org
  membership is not visible, so some maintainers may be missed.
- The duplicate classifier is a keyword match on closing comments. It will be
  wrong sometimes.
- 62 triage notes in July and August got no category: 43 about unresolved review
  threads, 18 about inactivity and 1 other. Some inactivity notes are probably
  missing from the X1 strict matches.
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
- "Route to area maintainer" does not pick a person. The item shows the `area:`
  labels and you type the login.
- `HITLOperator` in this version takes plain option labels without descriptions.
- Airflow 3.4.0 keeps a task display name only on map index 0, so the mapped
  inbox tasks use their task ids.
- Long lines in the comment box, such as documentation links, scroll sideways.
- Tried only on one machine with SQLite.

## License

Apache License 2.0, see `LICENSE`. Label names, thresholds and comment wording
follow Airflow's public contributing docs and Magpie triage configuration.
