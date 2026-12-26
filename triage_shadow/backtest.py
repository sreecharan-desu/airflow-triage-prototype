"""Replay the rules over the window and compare them with maintainer actions."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from triage_shadow import config, model, rules, truth

JUST_BEFORE = timedelta(seconds=1)


@dataclass
class Outcome:
    """Counts for one rule at one horizon."""

    proposals: int = 0
    strict_hits: int = 0
    lenient_hits: int = 0
    strict_judged: int = 0
    lenient_judged: int = 0
    false_positives: list = field(default_factory=list)  # PRs with no maintainer step at all
    other_concern: list = field(default_factory=list)  # maintainer acted, for something else

    @property
    def strict_precision(self):
        return self.strict_hits / self.strict_judged if self.strict_judged else None

    @property
    def lenient_precision(self):
        return self.lenient_hits / self.lenient_judged if self.lenient_judged else None


def sweep_times(start: datetime, end: datetime) -> list[datetime]:
    times = []
    t = start
    while t < end:
        times.append(t)
        t += config.SWEEP_INTERVAL
    times.append(end)
    return times


def context_at(prs, at, people) -> rules.Context:
    return rules.Context.build([v for pr in prs if (v := model.view_at(pr, at))], people)


def replay(prs: list[model.PR], start: datetime, end: datetime, people: frozenset) -> dict:
    """Run every rule at every sweep. Keeps the first proposal per case."""
    first: dict[tuple, rules.Proposal] = {}
    variants = {grace: {} for grace in config.R3_GRACE_VARIANTS}
    coverage = Counter()  # how much of the CI history is visible at the sweeps
    eligible = []  # (pr, time) pairs a contributor rule could look at, for base rates
    open_samples = []  # same for R4, which also covers drafts and maintainers
    for at in sweep_times(start, end):
        ctx = context_at(prs, at, people)
        for view in ctx.views.values():
            for p in rules.evaluate(view, ctx):
                first.setdefault((p.rule_id, p.pr, p.target_pr), p)
            for grace, seen in variants.items():
                p = rules.r3_ci_failure(view, ctx, grace)
                if isinstance(p, rules.Proposal):
                    seen.setdefault((p.rule_id, p.pr, 0), p)
            if not view.pr.author_is_bot:
                open_samples.append((view.number, at))
                if rules.ineligible(view, ctx) is None:
                    eligible.append((view.number, at))
                    coverage["eligible"] += 1
                    if view.head is None:
                        coverage["no head commit"] += 1
                    elif view.head.rollup is None:
                        coverage["no CI result"] += 1
    return {
        "first": first, "variants": variants, "eligible": eligible, "open": open_samples,
        "coverage": coverage,
    }


def _within(actions, after, horizon, test):
    return any(after < a.at <= after + horizon and test(a) for a in actions)


def score(rule_id: str, proposals: list, actions: dict, end: datetime, horizon: timedelta) -> Outcome:
    """Precision: how often a maintainer did the matching thing within the horizon.

    A proposal with no hit yet whose horizon runs past the snapshot is not
    judged, because the maintainer may still act.
    """
    out = Outcome(proposals=len(proposals))
    for p in sorted(proposals, key=lambda p: (p.pr, p.target_pr)):
        mine = list(actions.get(p.pr, []))
        if rule_id == "R4":
            other = actions.get(p.target_pr, [])
            # Strict: either PR of the pair is closed as a duplicate and the comment
            # does not point somewhere else.
            pair = {p.pr, p.target_pr}

            def strict(a, pair=pair):
                return truth.matches("R4", a) and (not a.refs or bool(a.refs & (pair - {a.pr})))

            lenient = lambda a: a.kind in (truth.CLOSE, truth.DUPLICATE)
            mine = mine + list(other)
        else:
            strict = lambda a: truth.matches(rule_id, a)
            lenient = truth.is_triage_action
        complete = p.created_at + horizon <= end
        strict_hit = _within(mine, p.created_at, horizon, strict)
        lenient_hit = strict_hit or _within(mine, p.created_at, horizon, lenient)
        if strict_hit or complete:
            out.strict_judged += 1
            out.strict_hits += strict_hit
        if lenient_hit or complete:
            out.lenient_judged += 1
            out.lenient_hits += lenient_hit
        if complete and not lenient_hit:
            out.false_positives.append(p.pr)
        elif complete and not strict_hit:
            out.other_concern.append(p.pr)
    return out


def recall(rule_id: str, first: dict, actions: dict, prs_by_number: dict, start, end, people, prs) -> dict:
    """Of the PRs where maintainers acted on this concern, how many were proposed before that."""
    targets = {}
    for number, items in actions.items():
        for action in items:
            if start < action.at <= end and truth.matches(rule_id, action):
                targets.setdefault(number, action)
                break
    proposed = defaultdict(list)
    for (rid, number, target), p in first.items():
        if rid == rule_id:
            proposed[number].append((p.created_at, target))
            if rid == "R4":
                proposed[target].append((p.created_at, number))
    hits, misses, reasons = [], [], Counter()
    for number, action in sorted(targets.items()):
        pair_ok = [
            t for t, other in proposed.get(number, [])
            if t < action.at and (rule_id != "R4" or not action.refs or other in action.refs)
        ]
        if pair_ok:
            hits.append(number)
            continue
        misses.append(number)
        reasons[miss_reason(rule_id, prs_by_number[number], action, people, prs)] += 1
    return {"actions": len(targets), "hits": len(hits), "misses": misses, "reasons": reasons}


def miss_reason(rule_id, pr, action, people, prs) -> str:
    """Why the rule stayed quiet just before the maintainer acted."""
    at = action.at - JUST_BEFORE
    view = model.view_at(pr, at)
    if view is None:
        return "PR not open just before the action"
    if rule_id == "R4":
        if action.refs and not any(
            (other := next((p for p in prs if p.number == ref), None)) and other.is_open_at(at)
            for ref in action.refs
        ):
            return "the PR named as duplicate was not open at the same time (or not in the data)"
        ctx = context_at(prs, at, people)
    else:
        ctx = rules.Context.build([view], people)
        if rule_id == "X1":
            ctx = context_at(prs, at, people)
    result = rules.RULES[rule_id](ctx.views[pr.number], ctx)
    if isinstance(result, rules.Proposal):
        if rule_id == "R4":
            return "matched a different PR, or only between two sweeps"
        return "matched only between two sweeps"
    if view.head is None and result.reason in ("no failed check on head", "no violation"):
        return "head commit not known at that time"
    return result.reason


def base_rate(rule_id, samples, actions, end, horizon) -> float | None:
    """How often a PR picked at random from the eligible pool gets the same outcome."""
    if rule_id == "R4":
        strict = lambda a: a.kind == truth.DUPLICATE
        lenient = lambda a: a.kind in (truth.CLOSE, truth.DUPLICATE)
    else:
        strict = lambda a: truth.matches(rule_id, a)
        lenient = truth.is_triage_action
    judged = [(n, t) for n, t in samples if t + horizon <= end]
    if not judged:
        return None, None
    return tuple(
        sum(_within(actions.get(n, []), t, horizon, test) for n, t in judged) / len(judged)
        for test in (strict, lenient)
    )


OUTCOMES = ("merged", "closed by maintainer", "closed by a bot", "closed by author", "closed by other", "still open")


def final_state(pr: model.PR, people: frozenset) -> str:
    """Where a PR stood at the end of the data."""
    if pr.state == "MERGED":
        return "merged"
    if pr.state == "OPEN":
        return "still open"
    close = next((e for e in reversed(pr.events) if e.kind == "ClosedEvent"), None)
    if close and (close.actor_is_bot or close.actor in config.BOT_LOGINS):
        return "closed by a bot"
    if close and close.actor == pr.author:
        return "closed by author"
    if close and close.actor in people:
        return "closed by maintainer"
    return "closed by other"


def run(prs: list[model.PR], start: datetime, end: datetime, observed: datetime | None = None) -> dict:
    """Backtest the window from start to end.

    `observed` is how far the data goes. For a past window it is later than the
    end, and actions up to a proposal's horizon are used even after the end.
    """
    observed = observed or end
    people = model.maintainers(prs)
    actions = {
        pr.number: found
        for pr in prs
        if (found := [a for a in truth.maintainer_actions(pr, people) if a.at <= observed])
    }
    data = replay(prs, start, end, people)
    by_number = {pr.number: pr for pr in prs}
    results = {}
    for rule_id in rules.RULES:
        proposals = [p for key, p in data["first"].items() if key[0] == rule_id]
        samples = data["open"] if rule_id == "R4" else data["eligible"]
        results[rule_id] = {
            "horizons": {
                days: score(rule_id, proposals, actions, observed, timedelta(days=days))
                for days in config.HORIZONS_DAYS
            },
            "base": {
                days: base_rate(rule_id, samples, actions, observed, timedelta(days=days))
                for days in config.HORIZONS_DAYS
            },
            "recall": recall(rule_id, data["first"], actions, by_number, start, end, people, prs),
            "actions": [p.action for p in proposals],
            "violations": _violation_breakdown(proposals, actions, observed) if rule_id == "R5" else None,
            "signals": _signal_breakdown(proposals, actions, observed) if rule_id == "R4" else None,
        }
    variants = {
        grace: score("R3", list(found.values()), actions, observed, timedelta(days=config.HORIZONS_DAYS[0]))
        for grace, found in data["variants"].items()
    }
    recall_variants = {
        grace: recall("R3", found, actions, by_number, start, end, people, prs)
        for grace, found in data["variants"].items()
    }
    in_window = [a for items in actions.values() for a in items if start < a.at <= end]
    window_commits = [c for pr in prs for c in pr.commits if start <= c.committed_at <= end]
    window_failed = [c for c in window_commits if c.rollup in ("FAILURE", "ERROR")]
    force_pushes = [e for pr in prs for e in pr.events if e.kind == "HeadRefForcePushedEvent"]
    def states(numbers):
        return Counter(final_state(by_number[n], people) for n in set(numbers))

    final_states = {
        rule_id: states(p for rid, p, _ in data["first"] if rid == rule_id) for rule_id in rules.RULES
    }
    final_states["All eligible PRs"] = states(n for n, _ in data["eligible"])
    bot_actions = Counter(
        e.kind
        for pr in prs
        for e in pr.events
        if start < e.at <= end
        and (e.actor_is_bot or e.actor in config.BOT_LOGINS)
        and e.kind in ("ConvertToDraftEvent", "ClosedEvent")
    )
    return {
        "final_states": final_states,
        "bot_actions": bot_actions,
        "notes_per_month": Counter(
            f"{n.at:%Y-%m}" for pr in prs for n in pr.all_notes if n.actor in people and n.at <= observed
        ),
        "start": start,
        "end": end,
        "observed": observed,
        "coverage": data["coverage"],
        "force_pushes": len(force_pushes),
        "lost_force_pushes": sum(1 for e in force_pushes if "beforeCommit" not in e.data),
        "long_commit_lists": sum(1 for pr in prs if len(pr.commits) >= 40),
        "long_edit_histories": sum(1 for pr in prs if len(pr.body_versions) >= 15),
        "prs": len(prs),
        "maintainers": len(people),
        "results": results,
        "r3_variants": {g: (variants[g], recall_variants[g]) for g in variants},
        "action_kinds": Counter(a.kind for a in in_window),
        "action_actors": Counter(a.actor for a in in_window if a.by_maintainer),
        "note_categories": Counter(c for a in in_window if a.kind == truth.NOTE for c in (a.categories or {"none parsed"})),
        "missing_failed_checks": sum(1 for c in window_failed if not c.failed),
        "failed_commits": len(window_failed),
        "truncated_files": sum(1 for pr in prs if not pr.files_complete),
    }


def _breakdown(groups: dict, rule_id, actions, end) -> dict:
    horizon = timedelta(days=config.HORIZONS_DAYS[0])
    return {name: score(rule_id, items, actions, end, horizon) for name, items in sorted(groups.items())}


def _violation_breakdown(proposals, actions, end):
    groups = defaultdict(list)
    for p in proposals:
        for violation in p.evidence["violations"]:
            groups[violation].append(p)
    return _breakdown(groups, "R5", actions, end)


def _signal_breakdown(proposals, actions, end):
    groups = defaultdict(list)
    for p in proposals:
        groups[p.evidence["signal"]].append(p)
    return _breakdown(groups, "R4", actions, end)
