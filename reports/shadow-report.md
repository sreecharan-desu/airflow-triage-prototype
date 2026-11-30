# Shadow report

Backtest window: 2026-10-05 10:15 to 2026-11-30 10:15 UTC (8 weeks).
Data: 3727 PRs (984 open at snapshot time, 2743 closed or merged inside the window). 45 accounts treated as maintainers.
Nothing was written to GitHub.

## Read this first

| Rule | Maintainer actions to compare with | Can precision and recall be judged? |
|---|---|---|
| R3 | 2 PRs | no, too few (needs 30) |
| R4 | 30 PRs | yes, with care (needs 30) |
| R5 | 1 PRs | no, too few (needs 30) |
| X1 | 0 PRs | no, too few (needs 30) |

Where there are too few actions, a low precision says that maintainers did not record that kind of step in this window. It does not show the proposals were wrong.

## How to read the numbers

- Rules are replayed every 6 hours. Only the first proposal per PR (per PR pair for R4) is counted.
- Strict precision: the share of proposals where a maintainer did the matching thing after the proposal and within the horizon.
- Any triage step: same, but any maintainer triage note, draft conversion, unmerged close or quality label counts. For R4 it means either PR was closed unmerged by anyone.
- A proposal without a hit whose horizon runs past the snapshot is left out of the denominator.
- Base rate: the same measure for every eligible open PR at every sweep, with no rule at all. Precision close to the base rate means the rule adds little.
- Recall: of the PRs where maintainers did the strict thing inside the window, how many had a proposal before it. Recall has no horizon: a proposal made any time earlier counts.

Strict match per rule:

- R3: triage note naming a CI problem, or conversion to draft while the head was failing.
- R4: either PR of the pair closed unmerged with a duplicate or superseded comment.
- R5: quality violation label, or triage note naming CI, title or description.
- X1: quality violation label, or triage note about flagged PRs or author silence.

## Results, 7 day horizon

| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any-step base rate | Recall |
|---|---|---|---|---|---|---|
| R3 | 155 | 0/136 (0%) | 0.0% | 0/136 (0%) | 0.6% | 0/2 (0%) |
| R4 | 57 | 0/48 (0%) | 0.2% | 4/48 (8%) | 0.5% | 1/30 (3%) |
| R5 | 115 | 0/98 (0%) | 0.0% | 1/98 (1%) | 0.6% | 0/1 (0%) |
| X1 (not in AIP) | 0 | n/a (0 judged) | 0.0% | n/a (0 judged) | 0.6% | n/a (0 judged) |

## Results, 14 day horizon

| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any-step base rate | Recall |
|---|---|---|---|---|---|---|
| R3 | 155 | 0/119 (0%) | 0.0% | 2/119 (2%) | 1.1% | 0/2 (0%) |
| R4 | 57 | 0/42 (0%) | 0.3% | 4/43 (9%) | 0.9% | 1/30 (3%) |
| R5 | 115 | 0/90 (0%) | 0.0% | 1/90 (1%) | 1.1% | 0/1 (0%) |
| X1 (not in AIP) | 0 | n/a (0 judged) | 0.0% | n/a (0 judged) | 1.1% | n/a (0 judged) |

## R3 persistent CI failure

Proposed actions: comment: 150, convert_to_draft: 5.

False positive examples (136 with no maintainer step in 7 days): [#61630](https://github.com/apache/airflow/pull/61630), [#70922](https://github.com/apache/airflow/pull/70922), [#72447](https://github.com/apache/airflow/pull/72447), [#73389](https://github.com/apache/airflow/pull/73389), [#74010](https://github.com/apache/airflow/pull/74010), [#74456](https://github.com/apache/airflow/pull/74456), [#75434](https://github.com/apache/airflow/pull/75434), [#76631](https://github.com/apache/airflow/pull/76631)

Maintainer acted for another reason (0): none

Missed examples (2): [#64998](https://github.com/apache/airflow/pull/64998), [#68778](https://github.com/apache/airflow/pull/68778)

Why misses happened (rule result one second before the maintainer action):

- maintainer author: 2

## R4 possible duplicate

Proposed actions: flag_duplicate: 57.

False positive examples (44 with no maintainer step in 7 days): [#69897](https://github.com/apache/airflow/pull/69897), [#73679](https://github.com/apache/airflow/pull/73679), [#74211](https://github.com/apache/airflow/pull/74211), [#74611](https://github.com/apache/airflow/pull/74611), [#75543](https://github.com/apache/airflow/pull/75543), [#75917](https://github.com/apache/airflow/pull/75917), [#76546](https://github.com/apache/airflow/pull/76546), [#77066](https://github.com/apache/airflow/pull/77066)

Maintainer acted for another reason (4): [#71840](https://github.com/apache/airflow/pull/71840), [#71949](https://github.com/apache/airflow/pull/71949), [#71988](https://github.com/apache/airflow/pull/71988), [#77295](https://github.com/apache/airflow/pull/77295)

Missed examples (29): [#68786](https://github.com/apache/airflow/pull/68786), [#70158](https://github.com/apache/airflow/pull/70158), [#71840](https://github.com/apache/airflow/pull/71840), [#73378](https://github.com/apache/airflow/pull/73378), [#74527](https://github.com/apache/airflow/pull/74527), [#75193](https://github.com/apache/airflow/pull/75193), [#76415](https://github.com/apache/airflow/pull/76415), [#77372](https://github.com/apache/airflow/pull/77372)

Why misses happened (rule result one second before the maintainer action):

- no similar older PR: 13
- the PR named as duplicate was not open at the same time (or not in the data): 12
- matched a different PR, or only between two sweeps: 3
- bot author: 1

By signal (7 days):

| Signal | Proposals | Strict precision | Any triage step |
|---|---|---|---|
| same files and similar title | 5 | 0/5 (0%) | 0/5 (0%) |
| shared issue | 52 | 0/43 (0%) | 4/43 (9%) |

## R5 objective quality violation

Proposed actions: comment: 115.

False positive examples (97 with no maintainer step in 7 days): [#65924](https://github.com/apache/airflow/pull/65924), [#71947](https://github.com/apache/airflow/pull/71947), [#72908](https://github.com/apache/airflow/pull/72908), [#73979](https://github.com/apache/airflow/pull/73979), [#74456](https://github.com/apache/airflow/pull/74456), [#75590](https://github.com/apache/airflow/pull/75590), [#76220](https://github.com/apache/airflow/pull/76220), [#76726](https://github.com/apache/airflow/pull/76726)

Maintainer acted for another reason (1): [#71840](https://github.com/apache/airflow/pull/71840)

Missed examples (1): [#65587](https://github.com/apache/airflow/pull/65587)

Why misses happened (rule result one second before the maintainer action):

- maintainer author: 1

By violation (7 days):

| Violation | Proposals | Strict precision | Any triage step |
|---|---|---|---|
| empty description | 7 | 0/7 (0%) | 0/7 (0%) |
| failing static checks | 108 | 0/91 (0%) | 1/91 (1%) |

## X1 many open PRs and unanswered notes (not in AIP-124)

Proposed actions: none.

False positive examples (0 with no maintainer step in 7 days): none

Maintainer acted for another reason (0): none

Missed examples (0): none

## R3 grace period sensitivity

| Grace | Proposals | Strict precision (7 d) | Any triage step (7 d) | Recall |
|---|---|---|---|---|
| 24 h | 175 | 0/155 (0%) | 0/155 (0%) | 0/2 (0%) |
| 48 h (used) | 155 | 0/136 (0%) | 0/136 (0%) | 0/2 (0%) |
| 96 h | 137 | 0/120 (0%) | 0/120 (0%) | 0/2 (0%) |

## What maintainers did in the window

- closed_unmerged: 53
- closed_as_duplicate: 30
- converted_to_draft: 18
- triage_note: 1

Triage note categories (a note can have several): text: 1.

Maintainer triage notes by month, over all loaded PRs: 2026-04: 2, 2026-05: 4, 2026-06: 25, 2026-07: 51, 2026-08: 8, 2026-11: 1. Months before the window only cover PRs that were still open when it started, so they are undercounts.

13 different maintainers took these actions. The most active one took 24/83 (29%) of them.

Automation, not counted as maintainer action: bots converted PRs to draft 85 times and closed PRs 170 times.

## What happened to proposed PRs

State at the end of the data, one row per rule. This is descriptive only. PRs that stay open longer have more chances to be proposed, so the rows are not a fair comparison.

| Group | PRs | merged | closed by maintainer | closed by a bot | closed by author | closed by other | still open |
|---|---|---|---|---|---|---|---|
| R3 | 155 | 11% | 2% | 10% | 1% | 0% | 76% |
| R4 | 53 | 17% | 6% | 8% | 4% | 0% | 66% |
| R5 | 115 | 29% | 2% | 7% | 2% | 0% | 61% |
| X1 | 0 | n/a | n/a | n/a | n/a | n/a | n/a |
| All eligible PRs | 1466 | 42% | 2% | 5% | 2% | 0% | 50% |

## Where the replay is not exact

Rebuilt from timestamps: open or closed state, draft flag, title, description (from edit history, up to 15 edits), head commit, failed checks (by finish time), comments, reviews, triage notes, linked issues (parsed from the description at that time).

Not rebuilt, so these can leak later information into a proposal:

- Changed files are the final list. R4 file overlap may use files added after the sweep.
- CI results are the latest ones GitHub keeps. A re-run replaces the earlier result, so a failure that was re-run later can look later than it was, or disappear.
- Of 2358 commits with a failed status, 723 returned no check with a failed or timed out result. The ones spot checked only had cancelled runs. R3 and R5 do not treat them as failing.
- Head commit order uses the commit date, corrected only for force pushes. GitHub does not give the push time of a normal push. Only the last 40 commits of a PR are read.
- Author association and the maintainer list are as of today.
- 35 PRs changed more than 100 files. File overlap is skipped for them.
- Merge conflicts are only known for the present, so no rule uses them.
- PRs that were closed before the window started are not loaded. R4 cannot see duplicates of them.

## What agreement does not prove

- Maintainers triage in batches and cannot look at every PR. No action does not mean the proposal was wrong.
- Many triage notes on apache/airflow come from the Magpie tooling, then get a maintainer's approval. High agreement partly means these rules resemble that tool.
- A proposal and a later action can be unrelated, which is why the base rate is shown.
- Notes folded into a description and later removed are found only through the edit history.
