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


def pct(hits, total) -> str:
    return f"{hits}/{total} ({100 * hits / total:.0f}%)" if total else "n/a (0 judged)"


def rate(value) -> str:
    return "n/a" if value is None else f"{100 * value:.1f}%"


def prs(numbers) -> str:
    unique = list(dict.fromkeys(numbers))
    if not unique:
        return "none"
    # Spread the examples over the list instead of taking the oldest ones.
    step = max(len(unique) // EXAMPLES, 1)
    return ", ".join(f"[#{n}](https://github.com/{config.GITHUB_REPO}/pull/{n})" for n in unique[::step][:EXAMPLES])


def summary_rows(result: dict, days: int) -> list[str]:
    rows = [
        "| Rule | Proposals | Strict precision | Strict base rate | Any triage step | Any-step base rate | Recall |",
        "|---|---|---|---|---|---|---|",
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
        "| Rule | Maintainer actions to compare with | Can precision and recall be judged? |",
        "|---|---|---|",
    ]
    for rule_id, data in result["results"].items():
        count = data["recall"]["actions"]
        enough = "yes, with care" if count >= config.MIN_ACTIONS_TO_JUDGE else "no, too few"
        lines.append(f"| {rule_id} | {count} PRs | {enough} (needs {config.MIN_ACTIONS_TO_JUDGE}) |")
    return lines


def final_state_table(result: dict) -> list[str]:
    lines = [
        "| Group | PRs | " + " | ".join(backtest.OUTCOMES) + " |",
        "|---|---|" + "---|" * len(backtest.OUTCOMES),
    ]
    for group, counts in result["final_states"].items():
        total = sum(counts.values())
        cells = [f"{100 * counts[o] / total:.0f}%" if total else "n/a" for o in backtest.OUTCOMES]
        lines.append(f"| {group} | {total} | " + " | ".join(cells) + " |")
    return lines


def markdown(result: dict, snapshot: dict) -> str:
    start, end = result["start"], result["end"]
    short, long = config.HORIZONS_DAYS
    lines = [
        "# Shadow report",
        "",
        f"Backtest window: {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC ({snapshot['weeks']} weeks).",
        f"Data: {result['prs']} PRs ({snapshot['open_prs']} open at snapshot time, "
        f"{snapshot['closed_prs']} closed or merged inside the window). "
        f"{result['maintainers']} accounts treated as maintainers.",
        "Nothing was written to GitHub.",
        "",
        "## Read this first",
        "",
        *verdicts(result),
        "",
        "Where there are too few actions, a low precision says that maintainers did not record "
        "that kind of step in this window. It does not show the proposals were wrong.",
        "",
        "## How to read the numbers",
        "",
        f"- Rules are replayed every {int(config.SWEEP_INTERVAL.total_seconds() // 3600)} hours. "
        "Only the first proposal per PR (per PR pair for R4) is counted.",
        "- Strict precision: the share of proposals where a maintainer did the matching thing "
        "after the proposal and within the horizon.",
        "- Any triage step: same, but any maintainer triage note, draft conversion, unmerged close or "
        "quality label counts. For R4 it means either PR was closed unmerged by anyone.",
        "- A proposal without a hit whose horizon runs past the snapshot is left out of the denominator.",
        "- Base rate: the same measure for every eligible open PR at every sweep, with no rule at all. "
        "Precision close to the base rate means the rule adds little.",
        "- Recall: of the PRs where maintainers did the strict thing inside the window, how many had a "
        "proposal before it. Recall has no horizon: a proposal made any time earlier counts.",
        "",
        "Strict match per rule:",
        "",
        *[f"- {r}: {STRICT_MEANING[r]}." for r in result["results"]],
        "",
    ]
    for days in config.HORIZONS_DAYS:
        lines += [f"## Results, {days} day horizon", "", *summary_rows(result, days), ""]

    for rule_id, data in result["results"].items():
        out = data["horizons"][short]
        found = data["recall"]
        actions = ", ".join(f"{k}: {v}" for k, v in sorted(Counter(data["actions"]).items())) or "none"
        lines += [
            f"## {rules.RULE_NAMES[rule_id]}",
            "",
            f"Proposed actions: {actions}.",
            "",
            f"False positive examples ({len(out.false_positives)} with no maintainer step in {short} days): "
            f"{prs(out.false_positives)}",
            "",
            f"Maintainer acted for another reason ({len(out.other_concern)}): {prs(out.other_concern)}",
            "",
            f"Missed examples ({len(found['misses'])}): {prs(found['misses'])}",
            "",
        ]
        if found["reasons"]:
            lines += ["Why misses happened (rule result one second before the maintainer action):", ""]
            lines += [f"- {reason}: {count}" for reason, count in found["reasons"].most_common()]
            lines.append("")
        for title, breakdown in (("violation", data["violations"]), ("signal", data["signals"])):
            if breakdown:
                lines += [
                    f"By {title} ({short} days):",
                    "",
                    f"| {title.title()} | Proposals | Strict precision | Any triage step |",
                    "|---|---|---|---|",
                    *[
                        f"| {name} | {o.proposals} | {pct(o.strict_hits, o.strict_judged)} "
                        f"| {pct(o.lenient_hits, o.lenient_judged)} |"
                        for name, o in breakdown.items()
                    ],
                    "",
                ]

    lines += [
        "## R3 grace period sensitivity",
        "",
        f"| Grace | Proposals | Strict precision ({short} d) | Any triage step ({short} d) | Recall |",
        "|---|---|---|---|---|",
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
    bots = result["bot_actions"]
    lines += [
        "",
        "## What maintainers did in the window",
        "",
        *[f"- {kind}: {count}" for kind, count in result["action_kinds"].most_common()],
        "",
        "Triage note categories (a note can have several): "
        + ", ".join(f"{k}: {v}" for k, v in result["note_categories"].most_common()) + ".",
        "",
        f"Maintainer triage notes by month, over all loaded PRs: {months}. Months before the window "
        "only cover PRs that were still open when it started, so they are undercounts.",
        "",
        f"{len(actors)} different maintainers took these actions. The most active one took "
        f"{pct(top, total)} of them.",
        "",
        f"Automation, not counted as maintainer action: bots converted PRs to draft "
        f"{bots['ConvertToDraftEvent']} times and closed PRs {bots['ClosedEvent']} times.",
        "",
        "## What happened to proposed PRs",
        "",
        "State at the end of the data, one row per rule. This is descriptive only. PRs that stay open "
        "longer have more chances to be proposed, so the rows are not a fair comparison.",
        "",
        *final_state_table(result),
        "",
        "## Where the replay is not exact",
        "",
        "Rebuilt from timestamps: open or closed state, draft flag, title, description (from edit history, "
        "up to 15 edits), head commit, failed checks (by finish time), comments, reviews, triage notes, "
        "linked issues (parsed from the description at that time).",
        "",
        "Not rebuilt, so these can leak later information into a proposal:",
        "",
        "- Changed files are the final list. R4 file overlap may use files added after the sweep.",
        "- CI results are the latest ones GitHub keeps. A re-run replaces the earlier result, so a failure "
        "that was re-run later can look later than it was, or disappear.",
        f"- Of {result['failed_commits']} commits with a failed status, {result['missing_failed_checks']} "
        "returned no check with a failed or timed out result. The ones spot checked only had "
        "cancelled runs. R3 and R5 do not treat them as failing.",
        "- Head commit order uses the commit date, corrected only for force pushes. GitHub does not give "
        "the push time of a normal push. Only the last 40 commits of a PR are read.",
        "- Author association and the maintainer list are as of today.",
        f"- {result['truncated_files']} PRs changed more than 100 files. File overlap is skipped for them.",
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


def run() -> dict:
    with db.connect() as conn:
        snapshot = db.latest_snapshot(conn)
        loaded = model.load(conn)
    result = backtest.run(
        loaded, model.parse_time(snapshot["window_start"]), model.parse_time(snapshot["taken_at"])
    )
    path = config.report_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown(result, snapshot), encoding="utf-8")
    table = "\n".join(summary_rows(result, config.HORIZONS_DAYS[0]))
    log.info("report written to %s\n%s", path, table)
    return {"report": str(path), "prs": result["prs"]}
