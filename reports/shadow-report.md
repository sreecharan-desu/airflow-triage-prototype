# Shadow report: latest window

| | |
|---|---|
| Window | 2026-10-05 10:58 to 2026-11-30 10:58 UTC |
| Data fetched | 2026-11-30 10:58 UTC |
| PRs loaded | 3735 (983 open at snapshot time, 2752 closed or merged inside the window) |
| Accounts treated as maintainers | 45 |
| GitHub writes | none |

## Can the rules be judged?

| Rule | PRs with a matching maintainer action | Enough to judge? |
|---|--:|---|
| R3 | 2 | no, too few (needs 30) |
| R4 | 31 | yes, with care (needs 30) |
| R5 | 1 | no, too few (needs 30) |
| X1 | 0 | no, too few (needs 30) |

Where there are too few actions, a low precision says that maintainers did not record that kind of step. It does not show the proposals were wrong.

## Results, 7 day horizon

| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any step base rate | Recall |
|---|--:|--:|--:|--:|--:|--:|
| R3 | 154 | 0/138 (0%) | 0.0% | 0/138 (0%) | 0.6% | 0/2 (0%) |
| R4 | 58 | 0/49 (0%) | 0.2% | 4/49 (8%) | 0.5% | 1/31 (3%) |
| R5 | 118 | 0/100 (0%) | 0.0% | 1/100 (1%) | 0.6% | 0/1 (0%) |
| X1 (not in AIP) | 0 | none judged | 0.0% | none judged | 0.6% | none judged |

## Results, 14 day horizon

| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any step base rate | Recall |
|---|--:|--:|--:|--:|--:|--:|
| R3 | 154 | 0/120 (0%) | 0.0% | 2/120 (2%) | 1.1% | 0/2 (0%) |
| R4 | 58 | 0/43 (0%) | 0.3% | 4/44 (9%) | 0.9% | 1/31 (3%) |
| R5 | 118 | 0/92 (0%) | 0.0% | 1/92 (1%) | 1.1% | 0/1 (0%) |
| X1 (not in AIP) | 0 | none judged | 0.0% | none judged | 1.1% | none judged |

## How to read the numbers

- Rules are replayed every 6 hours. Only the first proposal per PR (per PR pair for R4) is counted.
- Strict precision: the share of proposals where a maintainer did the matching thing after the proposal and within the horizon.
- Any triage step: same, but any maintainer triage note, draft conversion, unmerged close or quality label counts. For R4 it means either PR was closed unmerged by anyone.
- A proposal without a hit whose horizon runs past the fetched data is left out of the denominator.
- Base rate: the same measure for every eligible open PR at every sweep, with no rule at all. Precision close to the base rate means the rule adds little.
- Recall: of the PRs where maintainers did the strict thing inside the window, how many had a proposal before it. Recall has no horizon: a proposal made any time earlier counts.

| Rule | Strict match means |
|---|---|
| R3 | triage note naming a CI problem, or conversion to draft while the head was failing |
| R4 | either PR of the pair closed unmerged with a duplicate or superseded comment |
| R5 | quality violation label, or triage note naming CI, title or description |
| X1 | quality violation label, or triage note about flagged PRs or author silence |

## Per rule

### R3 persistent CI failure

Proposed actions: comment: 149, convert_to_draft: 5.

- No maintainer step within 7 days (138), counted as false positives: [#61630](https://github.com/apache/airflow/pull/61630), [#70922](https://github.com/apache/airflow/pull/70922), [#72447](https://github.com/apache/airflow/pull/72447), [#73389](https://github.com/apache/airflow/pull/73389), [#74010](https://github.com/apache/airflow/pull/74010), [#74456](https://github.com/apache/airflow/pull/74456), [#75434](https://github.com/apache/airflow/pull/75434), [#76586](https://github.com/apache/airflow/pull/76586)
- Maintainer acted for another reason (0): none
- Missed (2): [#64998](https://github.com/apache/airflow/pull/64998), [#68778](https://github.com/apache/airflow/pull/68778)

What the rule said one second before each missed action:

| Reason | Misses |
|---|--:|
| maintainer author | 2 |

### R4 possible duplicate

Proposed actions: flag_duplicate: 58.

- No maintainer step within 7 days (45), counted as false positives: [#69897](https://github.com/apache/airflow/pull/69897), [#73679](https://github.com/apache/airflow/pull/73679), [#74211](https://github.com/apache/airflow/pull/74211), [#74611](https://github.com/apache/airflow/pull/74611), [#75541](https://github.com/apache/airflow/pull/75541), [#75831](https://github.com/apache/airflow/pull/75831), [#76531](https://github.com/apache/airflow/pull/76531), [#76957](https://github.com/apache/airflow/pull/76957)
- Maintainer acted for another reason (4): [#71840](https://github.com/apache/airflow/pull/71840), [#71949](https://github.com/apache/airflow/pull/71949), [#71988](https://github.com/apache/airflow/pull/71988), [#77295](https://github.com/apache/airflow/pull/77295)
- Missed (30): [#68786](https://github.com/apache/airflow/pull/68786), [#70158](https://github.com/apache/airflow/pull/70158), [#71840](https://github.com/apache/airflow/pull/71840), [#73378](https://github.com/apache/airflow/pull/73378), [#74309](https://github.com/apache/airflow/pull/74309), [#75133](https://github.com/apache/airflow/pull/75133), [#76126](https://github.com/apache/airflow/pull/76126), [#76824](https://github.com/apache/airflow/pull/76824)

What the rule said one second before each missed action:

| Reason | Misses |
|---|--:|
| no similar older PR | 14 |
| the PR named as duplicate was not open at the same time (or not in the data) | 12 |
| matched a different PR, or only between two sweeps | 3 |
| bot author | 1 |

By signal, 7 day horizon:

| Signal | Proposals | Strict precision | Any triage step |
|---|--:|--:|--:|
| same files and similar title | 5 | 0/5 (0%) | 0/5 (0%) |
| shared issue | 53 | 0/44 (0%) | 4/44 (9%) |

### R5 objective quality violation

Proposed actions: comment: 118.

- No maintainer step within 7 days (99), counted as false positives: [#65924](https://github.com/apache/airflow/pull/65924), [#71947](https://github.com/apache/airflow/pull/71947), [#72908](https://github.com/apache/airflow/pull/72908), [#73979](https://github.com/apache/airflow/pull/73979), [#74399](https://github.com/apache/airflow/pull/74399), [#75078](https://github.com/apache/airflow/pull/75078), [#75982](https://github.com/apache/airflow/pull/75982), [#76720](https://github.com/apache/airflow/pull/76720)
- Maintainer acted for another reason (1): [#71840](https://github.com/apache/airflow/pull/71840)
- Missed (1): [#65587](https://github.com/apache/airflow/pull/65587)

What the rule said one second before each missed action:

| Reason | Misses |
|---|--:|
| maintainer author | 1 |

By violation, 7 day horizon:

| Violation | Proposals | Strict precision | Any triage step |
|---|--:|--:|--:|
| empty description | 7 | 0/7 (0%) | 0/7 (0%) |
| failing static checks | 111 | 0/93 (0%) | 1/93 (1%) |

### X1 many open PRs and unanswered notes (not in AIP-124)

No proposals and no matching maintainer actions.

## R3 grace period sensitivity

| Grace | Proposals | Strict precision (7 d) | Any triage step (7 d) | Recall |
|---|--:|--:|--:|--:|
| 24 h | 173 | 0/156 (0%) | 0/156 (0%) | 0/2 (0%) |
| 48 h (used) | 154 | 0/138 (0%) | 0/138 (0%) | 0/2 (0%) |
| 96 h | 136 | 0/120 (0%) | 0/120 (0%) | 0/2 (0%) |

## What maintainers did in the window

| Action | Count |
|---|--:|
| Closed without merge | 53 |
| Closed as duplicate (by maintainer or author) | 31 |
| Conversions to draft | 18 |
| Triage notes | 1 |

- Triage note categories (a note can have several): text: 1.
- 13 different maintainers took these actions. The most active one took 24/83 (29%) of them.
- Maintainer triage notes by month, over all loaded PRs: 2026-04: 2, 2026-05: 4, 2026-06: 25, 2026-07: 51, 2026-08: 8, 2026-11: 1. Months outside the window only cover the loaded PRs, so they are undercounts.
- Automation, not counted as maintainer action: bots converted PRs to draft 86 times and closed PRs 170 times.

## What happened to proposed PRs

State when the data was fetched, one row per rule. This is descriptive only. PRs that stay open longer have more chances to be proposed, so the rows are not a fair comparison.

| Group | PRs | Merged | Closed by maintainer | Closed by a bot | Closed by author | Closed by other | Still open |
|---|--:|--:|--:|--:|--:|--:|--:|
| R3 | 154 | 10% | 2% | 10% | 1% | 0% | 77% |
| R4 | 54 | 17% | 6% | 7% | 4% | 0% | 67% |
| R5 | 118 | 31% | 2% | 7% | 2% | 0% | 59% |
| X1 | 0 | n/a | n/a | n/a | n/a | n/a | n/a |
| All eligible PRs | 1468 | 42% | 2% | 5% | 2% | 0% | 50% |

## Data coverage

| Check | Value |
|---|--:|
| Eligible PR sweeps with no known head commit | 19.5% |
| Eligible PR sweeps whose head has no CI result | 0.1% |
| Force pushes on loaded PRs | 6332 |
| Of those, replaced commit no longer returned by GitHub | 83.7% |
| Commits dated in the window with a failed status | 1883 |
| Of those, with no failed or timed out check returned | 620 |
| PRs with the commit list cut at 40 | 18 |
| PRs with the edit history cut at 15 | 23 |
| PRs with more than 100 changed files (no file overlap check) | 35 |

A sweep with no known head cannot be seen by R3 or by the R5 static check test. It happens because GitHub drops most commits that a force push replaced. Recall for those rules is held down by this, and what they do see leans towards PRs that were rebased less.

## Where the replay is not exact

Rebuilt from timestamps: open or closed state, draft flag, title, description (from edit history), head commit, failed checks (by finish time), comments, reviews, triage notes, linked issues (parsed from the description at that time).

Not rebuilt, so these can leak later information into a proposal:

- Changed files are the final list. R4 file overlap may use files added after the sweep.
- CI results are the latest ones GitHub keeps. A re-run replaces the earlier result, so a failure that was re-run later can look later than it was, or disappear.
- Failed commits with no failed check returned are not treated as failing. The ones spot checked only had cancelled runs.
- Head commit order uses the commit date, corrected by the force push time when GitHub still returns the new commit. GitHub does not give the push time of a normal push. Older commits drop out of the 40 that are read.
- Author association and the maintainer list are as of the fetch.
- Merge conflicts are only known for the present, so no rule uses them.
- PRs that were closed before the window started are not loaded. R4 cannot see duplicates of them.

## What agreement does not prove

- Maintainers triage in batches and cannot look at every PR. No action does not mean the proposal was wrong.
- Many triage notes on apache/airflow come from the Magpie tooling, then get a maintainer's approval. High agreement partly means these rules resemble that tool.
- A proposal and a later action can be unrelated, which is why the base rate is shown.
- Notes folded into a description and later removed are found only through the edit history.
