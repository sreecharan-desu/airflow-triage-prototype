from datetime import timedelta

from factories import at, comment, commit, event, note, pr
from triage_shadow import backtest, report

TESTS = "Postgres tests: core"


def history():
    # Rule fires and a maintainer agrees later.
    agreed = pr(1, title="Alpha change one", files=frozenset({"a.py"}),
                commits=[commit("a", 0, [TESTS])], events=[note(100)])
    # Rule fires and the PR is merged with no triage.
    merged = pr(2, title="Beta change two", author="b", files=frozenset({"b.py"}),
                commits=[commit("b", 0, [TESTS])], state="MERGED", merged_at=at(300), closed_at=at(300),
                events=[event("MergedEvent", 300, "maint", "MEMBER")])
    # Maintainer acts before the grace period is over.
    early = pr(3, title="Gamma change three", author="c", files=frozenset({"c.py"}),
               commits=[commit("c", 0, [TESTS])], events=[note(10)])
    return [agreed, merged, early]


def test_replay_precision_and_recall():
    result = backtest.run(history(), at(0), at(24 * 30))
    r3 = result["results"]["R3"]
    week = r3["horizons"][7]
    assert (week.proposals, week.strict_hits, week.strict_judged) == (2, 1, 2)
    assert week.false_positives == [2]
    assert r3["recall"]["actions"] == 2
    assert r3["recall"]["hits"] == 1
    assert r3["recall"]["misses"] == [3]
    assert r3["recall"]["reasons"] == {"grace period not over": 1}
    text = report.markdown(result, {"weeks": 4, "open_prs": 2, "closed_prs": 1})
    assert "| R3 | 2 | 1/2 (50%)" in text
    assert "[#3]" in text
    assert "| R3 | 2 | no, too few (needs 30) |" in text
    assert "Shadow report: latest window" in text
    assert result["final_states"]["R3"] == {"merged": 1, "still open": 1}


def test_recent_proposals_are_not_judged():
    result = backtest.run([history()[0]], at(0), at(60))
    week = result["results"]["R3"]["horizons"][7]
    assert (week.proposals, week.strict_judged) == (1, 0)


def test_horizon_limits_agreement():
    target = pr(commits=[commit("a", 0, [TESTS])], events=[note(48 + 24 * 10)])
    result = backtest.run([target], at(0), at(24 * 40))
    horizons = result["results"]["R3"]["horizons"]
    assert horizons[7].strict_hits == 0
    assert horizons[14].strict_hits == 1


def test_r4_pair_agreement():
    old = pr(1, body="closes: #9", author="a")
    new = pr(2, body="closes: #9", author="b", created_at=at(1), state="CLOSED", closed_at=at(50),
             events=[comment(49, "maint", "Duplicate of #1", "MEMBER"), event("ClosedEvent", 50, "maint")])
    result = backtest.run([old, new], at(0), at(24 * 20))
    r4 = result["results"]["R4"]
    assert r4["horizons"][7].strict_hits == 1
    assert (r4["recall"]["hits"], r4["recall"]["actions"]) == (1, 1)


def test_past_window_uses_actions_after_its_end():
    target = pr(commits=[commit("a", 0, [TESTS])], events=[note(100)])
    live = backtest.run([target], at(0), at(60))
    past = backtest.run([target], at(0), at(60), observed=at(24 * 40))
    assert live["results"]["R3"]["horizons"][7].strict_judged == 0
    week = past["results"]["R3"]["horizons"][7]
    assert (week.strict_hits, week.strict_judged) == (1, 1)
    # Recall only counts what maintainers did inside the window.
    assert past["results"]["R3"]["recall"]["actions"] == 0
    text = report.markdown(past, {"open_prs": 1, "closed_prs": 0})
    assert "Shadow report: past window" in text


def test_lost_force_push_commits_are_counted():
    lost = event("HeadRefForcePushedEvent", 5, "contributor")
    kept = event("HeadRefForcePushedEvent", 6, "contributor", beforeCommit="a", afterCommit="b")
    result = backtest.run([pr(events=[lost, kept], commits=[commit("late", 50)])], at(0), at(24))
    assert (result["force_pushes"], result["lost_force_pushes"]) == (2, 1)
    assert result["coverage"]["no head commit"] == result["coverage"]["eligible"] > 0


def test_miss_on_an_unknown_head_is_named():
    target = pr(commits=[commit("late", 500, [TESTS], 501)], events=[note(100)])
    found = backtest.run([target], at(0), at(24 * 10))["results"]["R3"]["recall"]
    assert found["reasons"] == {"head commit not known at that time": 1}


def test_sweeps_cover_both_ends():
    times = backtest.sweep_times(at(0), at(13))
    assert times[0] == at(0) and times[-1] == at(13)
    assert times[1] - times[0] == timedelta(hours=6)
