"""shadow_report logic: write the backtest as Markdown."""

import logging
from collections import Counter

from triage_shadow import backtest, config, db, model, rules

log = logging.getLogger(__name__)
EXAMPLES = 8

STRICT_MEANING = {
    "R3": "triage note naming a CI problem, or conversion to draft while the head was failing",
    "R4": "either PR of the pair closed unmerged with a duplicate or superseded comment",
    "R5": "quality violation label, or triage note naming CI, title or description",
    "X1": "quality violation label, or triage note about flagged PRs or author silence",
}
ACTION_NAMES = {
    "triage_note": "Triage notes",
    "converted_to_draft": "Conversions to draft",
    "closed_unmerged": "Closed without merge",
    "quality_label": "Quality violation label added",
    "closed_as_duplicate": "Closed as duplicate (by maintainer or author)",
}


def pct(hits, total) -> str:
    return f"{hits}/{total} ({100 * hits / total:.0f}%)" if total else "none judged"


def rate(value) -> str:
    return "n/a" if value is None else f"{100 * value:.1f}%"


def share(part, whole) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def prs(numbers) -> str:
    unique = list(dict.fromkeys(numbers))
    if not unique:
        return "none"
    # Spread the examples over the list instead of taking the oldest ones.
    step = max(len(unique) // EXAMPLES, 1)
    return ", ".join(
        f"[#{n}](https://github.com/{config.GITHUB_REPO}/pull/{n})" for n in unique[::step][:EXAMPLES]
    )


def summary_rows(result: dict, days: int) -> list[str]:
    rows = [
        "| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any step base rate | Recall |",
        "|---|--:|--:|--:|--:|--:|--:|",
    ]
    for rule_id, data in result["results"].items():
        out = data["horizons"][days]
        base_strict, base_lenient = data["base"][days]
        found = data["recall"]
        label = rule_id + (" (not in AIP)" if rule_id == "X1" else "")
        rows.append(
            f"| {label} | {out.proposals} | {pct(out.strict_hits, out.strict_judged)} | {rate(base_strict)} "
            f"| {pct(out.lenient_hits, out.lenient_judged)} | {rate(base_lenient)} "
            f"| {pct(found['hits'], found['actions'])} |"
        )
    return rows


def verdicts(result: dict) -> list[str]:
    """Say plainly which rules have enough maintainer activity to be judged."""
    lines = [
        "| Rule | PRs with a matching maintainer action | Enough to judge? |",
        "|---|--:|---|",
    ]
    for rule_id, data in result["results"].items():
        count = data["recall"]["actions"]
        enough = "yes, with care" if count >= config.MIN_ACTIONS_TO_JUDGE else "no, too few"
        lines.append(f"| {rule_id} | {count} | {enough} (needs {config.MIN_ACTIONS_TO_JUDGE}) |")
    return lines


def final_state_table(result: dict) -> list[str]:
    lines = [
        "| Group | PRs | " + " | ".join(o.capitalize() for o in backtest.OUTCOMES) + " |",
        "|---|--:|" + "--:|" * len(backtest.OUTCOMES),
    ]
    for group, counts in result["final_states"].items():
        total = sum(counts.values())
        cells = [f"{100 * counts[o] / total:.0f}%" if total else "n/a" for o in backtest.OUTCOMES]
        lines.append(f"| {group} | {total} | " + " | ".join(cells) + " |")
    return lines


def rule_section(rule_id: str, data: dict) -> list[str]:
    short = config.HORIZONS_DAYS[0]
    out, found = data["horizons"][short], data["recall"]
    lines = [f"### {rules.RULE_NAMES[rule_id]}", ""]
    if not out.proposals and not found["actions"]:
        return lines + ["No proposals and no matching maintainer actions.", ""]
    actions = ", ".join(f"{k}: {v}" for k, v in sorted(Counter(data["actions"]).items())) or "none"
    lines += [
        f"Proposed actions: {actions}.",
        "",
        f"- No maintainer step within {short} days ({len(out.false_positives)}), counted as false "
        f"positives: {prs(out.false_positives)}",
        f"- Maintainer acted for another reason ({len(out.other_concern)}): {prs(out.other_concern)}",
        f"- Missed ({len(found['misses'])}): {prs(found['misses'])}",
        "",
    ]
    if found["reasons"]:
        lines += [
            "What the rule said one second before each missed action:",
            "",
            "| Reason | Misses |",
            "|---|--:|",
            *[f"| {reason} | {count} |" for reason, count in found["reasons"].most_common()],
            "",
        ]
    for title, breakdown in (("Violation", data["violations"]), ("Signal", data["signals"])):
        if breakdown:
            lines += [
                f"By {title.lower()}, {short} day horizon:",
                "",
                f"| {title} | Proposals | Strict precision | Any triage step |",
                "|---|--:|--:|--:|",
                *[
                    f"| {name} | {o.proposals} | {pct(o.strict_hits, o.strict_judged)} "
                    f"| {pct(o.lenient_hits, o.lenient_judged)} |"
                    for name, o in breakdown.items()
                ],
                "",
            ]
    return lines


def markdown(result: dict, snapshot: dict) -> str:
    start, end, observed = result["start"], result["end"], result["observed"]
    past = observed > end
    short = config.HORIZONS_DAYS[0]
    hours = int(config.SWEEP_INTERVAL.total_seconds() // 3600)
    fetched = (
        f"{snapshot['open_prs']} still open when fetched, {snapshot['closed_prs']} closed or merged "
        "since the window started"
        if past
        else f"{snapshot['open_prs']} open at snapshot time, {snapshot['closed_prs']} closed or merged "
        "inside the window"
    )
    lines = [
        "# Shadow report: " + ("past window" if past else "latest window"),
        "",
        "| | |",
        "|---|---|",
        f"| Window | {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC |",
        f"| Data fetched | {observed:%Y-%m-%d %H:%M} UTC |",
        f"| PRs loaded | {result['prs']} ({fetched}) |",
        f"| Accounts treated as maintainers | {result['maintainers']} |",
        "| GitHub writes | none |",
        "",
    ]
    if past:
        lines += [
            "This is a past window. Rules are replayed only inside it. Actions that happened up to the "
            "horizon after a proposal count, even when they fall after the window end. Recall only "
            "counts actions inside the window. Read the data coverage section before comparing it with "
            "another window.",
            "",
        ]
    lines += [
        "## Can the rules be judged?",
        "",
        *verdicts(result),
        "",
        "Where there are too few actions, a low precision says that maintainers did not record that "
        "kind of step. It does not show the proposals were wrong.",
        "",
    ]
    for days in config.HORIZONS_DAYS:
        lines += [f"## Results, {days} day horizon", "", *summary_rows(result, days), ""]
    lines += [
        "## How to read the numbers",
        "",
        f"- Rules are replayed every {hours} hours. Only the first proposal per PR (per PR pair for R4) "
        "is counted.",
        "- Strict precision: the share of proposals where a maintainer did the matching thing after the "
        "proposal and within the horizon.",
        "- Any triage step: same, but any maintainer triage note, draft conversion, unmerged close or "
        "quality label counts. For R4 it means either PR was closed unmerged by anyone.",
        "- A proposal without a hit whose horizon runs past the fetched data is left out of the denominator.",
        "- Base rate: the same measure for every eligible open PR at every sweep, with no rule at all. "
        "Precision close to the base rate means the rule adds little.",
        "- Recall: of the PRs where maintainers did the strict thing inside the window, how many had a "
        "proposal before it. Recall has no horizon: a proposal made any time earlier counts.",
        "",
        "| Rule | Strict match means |",
        "|---|---|",
        *[f"| {r} | {STRICT_MEANING[r]} |" for r in result["results"]],
        "",
        "## Per rule",
        "",
    ]
    for rule_id, data in result["results"].items():
        lines += rule_section(rule_id, data)

    lines += [
        "## R3 grace period sensitivity",
        "",
        f"| Grace | Proposals | Strict precision ({short} d) | Any triage step ({short} d) | Recall |",
        "|---|--:|--:|--:|--:|",
    ]
    main = (result["results"]["R3"]["horizons"][short], result["results"]["R3"]["recall"])
    for grace, (out, found) in sorted({config.R3_GRACE: main, **result["r3_variants"]}.items()):
        used = " (used)" if grace == config.R3_GRACE else ""
        lines.append(
            f"| {int(grace.total_seconds() // 3600)} h{used} | {out.proposals} "
            f"| {pct(out.strict_hits, out.strict_judged)} | {pct(out.lenient_hits, out.lenient_judged)} "
            f"| {pct(found['hits'], found['actions'])} |"
        )

    actors = result["action_actors"]
    total = sum(actors.values())
    top = actors.most_common(1)[0][1] if actors else 0
    months = ", ".join(f"{m}: {n}" for m, n in sorted(result["notes_per_month"].items())) or "none"
    categories = ", ".join(f"{k}: {v}" for k, v in result["note_categories"].most_common()) or "none"
    bots = result["bot_actions"]
    lines += [
        "",
        "## What maintainers did in the window",
        "",
        "| Action | Count |",
        "|---|--:|",
        *[f"| {ACTION_NAMES.get(k, k)} | {v} |" for k, v in result["action_kinds"].most_common()],
        "",
        f"- Triage note categories (a note can have several): {categories}.",
        f"- {len(actors)} different maintainers took these actions. The most active one took "
        f"{pct(top, total)} of them.",
        f"- Maintainer triage notes by month, over all loaded PRs: {months}. Months outside the window "
        "only cover the loaded PRs, so they are undercounts.",
        f"- Automation, not counted as maintainer action: bots converted PRs to draft "
        f"{bots['ConvertToDraftEvent']} times and closed PRs {bots['ClosedEvent']} times.",
        "",
        "## What happened to proposed PRs",
        "",
        "State when the data was fetched, one row per rule. This is descriptive only. PRs that stay "
        "open longer have more chances to be proposed, so the rows are not a fair comparison.",
        "",
        *final_state_table(result),
    ]
    coverage = result["coverage"]
    eligible = coverage["eligible"]
    lines += [
        "",
        "## Data coverage",
        "",
        "| Check | Value |",
        "|---|--:|",
        f"| Eligible PR sweeps with no known head commit | {share(coverage['no head commit'], eligible)} |",
        f"| Eligible PR sweeps whose head has no CI result | {share(coverage['no CI result'], eligible)} |",
        f"| Force pushes on loaded PRs | {result['force_pushes']} |",
        f"| Of those, replaced commit no longer returned by GitHub | "
        f"{share(result['lost_force_pushes'], result['force_pushes'])} |",
        f"| Commits dated in the window with a failed status | {result['failed_commits']} |",
        f"| Of those, with no failed or timed out check returned | {result['missing_failed_checks']} |",
        f"| PRs with the commit list cut at 40 | {result['long_commit_lists']} |",
        f"| PRs with the edit history cut at 15 | {result['long_edit_histories']} |",
        f"| PRs with more than 100 changed files (no file overlap check) | {result['truncated_files']} |",
        "",
        "A sweep with no known head cannot be seen by R3 or by the R5 static check test. It happens "
        "because GitHub drops most commits that a force push replaced. Recall for those rules is held "
        "down by this, and what they do see leans towards PRs that were rebased less.",
        "",
        "## Where the replay is not exact",
        "",
        "Rebuilt from timestamps: open or closed state, draft flag, title, description (from edit "
        "history), head commit, failed checks (by finish time), comments, reviews, triage notes, linked "
        "issues (parsed from the description at that time).",
        "",
        "Not rebuilt, so these can leak later information into a proposal:",
        "",
        "- Changed files are the final list. R4 file overlap may use files added after the sweep.",
        "- CI results are the latest ones GitHub keeps. A re-run replaces the earlier result, so a "
        "failure that was re-run later can look later than it was, or disappear.",
        "- Failed commits with no failed check returned are not treated as failing. The ones spot "
        "checked only had cancelled runs.",
        "- Head commit order uses the commit date, corrected by the force push time when GitHub still "
        "returns the new commit. GitHub does not give the push time of a normal push. Older commits "
        "drop out of the 40 that are read.",
        "- Author association and the maintainer list are as of the fetch.",
        "- Merge conflicts are only known for the present, so no rule uses them.",
        "- PRs that were closed before the window started are not loaded. R4 cannot see duplicates of them.",
        "",
        "## What agreement does not prove",
        "",
        "- Maintainers triage in batches and cannot look at every PR. No action does not mean the "
        "proposal was wrong.",
        "- Many triage notes on apache/airflow come from the Magpie tooling, then get a maintainer's "
        "approval. High agreement partly means these rules resemble that tool.",
        "- A proposal and a later action can be unrelated, which is why the base rate is shown.",
        "- Notes folded into a description and later removed are found only through the edit history.",
        "",
    ]
    return "\n".join(lines)


def run(weeks: int | None = None, window_start: str | None = None, window_end: str | None = None) -> dict:
    window = config.resolve_window(window_start, window_end, weeks)
    database = config.history_db_path(*window) if window else config.db_path()
    if window and not database.exists():
        raise RuntimeError(f"No data for {window[0]} to {window[1]}. Run pr_sense with the same window first.")
    with db.connect(database) as conn:
        snapshot = db.latest_snapshot(conn)
        loaded = model.load(conn)
    result = backtest.run(
        loaded,
        model.parse_time(snapshot["window_start"]),
        model.parse_time(snapshot["window_end"]),
        observed=model.parse_time(snapshot["taken_at"]),
    )
    path = config.report_path(window)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown(result, snapshot), encoding="utf-8")
    table = "\n".join(summary_rows(result, config.HORIZONS_DAYS[0]))
    log.info("report written to %s\n%s", path, table)
    return {"report": str(path), "prs": result["prs"]}
