"""Following a play along made-up games. Every result here can be worked out by hand."""

import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from ghostline import config, gamestate, story as st, story_rank, tactics
from ghostline.geometry import mirror_uv
from ghostline.search import Baseline, Index
from ghostline.story_search import Stories, best_ahead
from ghostline.tactic_facts import AREAS
from ghostline.windows import MISSING, OBSERVED, Timeline

SIDES = {"B": 0, "R": 1} | {f"b{i}": 0 for i in range(5)} | {f"r{i}": 1 for i in range(5)}
LENGTH, PAD = 1000, config.load()["windows"]["pad_s"]
WITHIN = config.load()["story"]["within_s"]
PIT, HOME, MID = (0.66, 0.30), (0.05, 0.05), (0.5, 0.5)


def event(clock, kind, team=None, target="", gold=None):
    return {
        "clock_s": clock, "seq": 0, "kind": kind, "target_id": target, "team_id": team, "monster": None,
        "seconds": None, "type": kind, "blue_gold": gold, "red_gold": None if gold is None else 0,
    }  # fmt: skip


def world(events=(), later=(), walks=(), hidden=(), areas=None, places=None, fighting=None):
    """events are in game a, later ones in game b. A walk puts players somewhere: (game, side, players, from, to, spot).

    Everyone else stands in their own base. hidden is (game, from, to), when nobody is seen.
    """
    games = [
        {"game_id": g, "offset": i * (LENGTH + PAD), "duration_s": LENGTH - 1, "split": s}
        for i, (g, s) in enumerate(zip("ab", ("train", "validation")))
    ]
    rows = 2 * (LENGTH + PAD)
    states = gamestate.build(rows, games, {"a": list(events), "b": list(later)}, {"a": SIDES, "b": SIDES})
    uv, state = np.zeros((rows, 10, 2), np.float16), np.full((rows, 10), MISSING, np.uint8)
    uv[:, :5], uv[:, 5:] = HOME, mirror_uv(*HOME)
    offset = {g["game_id"]: g["offset"] for g in games}
    for first in offset.values():
        state[first : first + LENGTH] = OBSERVED
    for game, side, players, start, end, spot in walks:
        uv[offset[game] + start : offset[game] + end + 1, [5 * side + p for p in players]] = spot
    for game, start, end in hidden:
        state[offset[game] + start : offset[game] + end + 1] = MISSING
    timeline = Timeline(uv, state, np.ones((rows, 10), bool))
    return Stories(timeline, states, pl.DataFrame(games), areas, places, fighting)


def drawn(spot, who="us", players=3, seconds=10, says="at the pit", **rest):
    """A step in which some players stand somewhere."""
    path = [{"u": spot[0], "v": spot[1]}]
    return step(says=says, seconds=seconds, drawings=[{"players": [{"who": who, "role": None, "path": path}] * players}], **rest)


def step(**fields):
    return {"says": "step", "seconds": 0, "drawings": [], "taken": [], "fights": [], "state": [], "timers": [], "present": []} | fields


def took(kind, by="us", count=1, near=None, needed=True):
    return {"kind": kind, "by": by, "count": count, "near": near and {"u": near[0], "v": near[1]}, "needed": needed}


def has(measure, low, high=None, who="us"):
    return {"who": who, "measure": measure, "low": low, "high": high}


def tell(*steps, **limits):
    return st.Story.model_validate({"steps": list(steps), "from_minute": None, "to_minute": None, "ignored": []} | limits)


def find(stories, story, **options):
    return stories.find(story, story_rank.Distances(stories.timeline, stories.states), **options)


TRADE = step(says="the trade", taken=[took("dragon", "them"), took("baron")])
AT_PIT = ("a", 0, range(3), 300, 330, PIT)  # three blue players at dragon from 300 to 330


def test_the_event_may_come_long_after_the_movement():
    """Nothing is taken while they are at the pit, yet the play is found and opens there."""
    (play,) = find(world([event(420, "dragon", "B")], walks=[AT_PIT]), tell(drawn(PIT), step(taken=[took("dragon")])))
    assert play.view == 0 and 295 <= play.start <= 325 and play.end == 420
    assert play.steps[-2] == "7:00 · We took dragon"


def test_quiet_stretches_are_never_results_when_something_must_happen():
    assert not find(world(walks=[AT_PIT]), tell(drawn(PIT), step(taken=[took("dragon")])))


def test_a_wrong_fact_removes_the_play_and_a_poor_fit_only_ranks_it_lower():
    story = tell(drawn(PIT), TRADE)
    events = [event(380, "dragon", "R"), event(400, "baron", "B")]
    good, poor = find(world(events, events, walks=[AT_PIT]), story)
    assert (good.game, poor.game) == ("a", "b") and good.score > poor.score
    assert not find(world([event(380, "dragon", "B"), event(400, "baron", "B")], walks=[AT_PIT]), story)


def test_steps_in_the_wrong_order_rank_lower():
    events = [event(480, "dragon", "B")]
    right = [("a", 0, range(3), 400, 420, PIT), ("a", 0, range(3), 440, 460, MID)]
    wrong = [("b", 0, range(3), 400, 420, MID), ("b", 0, range(3), 440, 460, PIT)]
    first, second = find(world(events, events, walks=right + wrong), tell(drawn(PIT), drawn(MID, seconds=15), step(taken=[took("dragon")])))
    assert first.game == "a" and first.score > second.score + 0.1


def test_a_trade_counts_in_either_order_and_up_to_the_last_second():
    for first, second in (("dragon", "baron"), ("baron", "dragon")):
        team = {"dragon": "R", "baron": "B"}
        for gap, found in ((WITHIN, 1), (WITHIN + 1, 0)):
            events = [event(400, first, team[first]), event(400 + gap, second, team[second])]
            assert len(find(world(events), tell(TRADE))) == found


def test_swapping_sides_gives_the_same_play():
    events = lambda us, them: [event(380, "dragon", them), event(400, "baron", us)]
    (blue,) = find(world(events("B", "R"), walks=[AT_PIT]), tell(drawn(PIT), TRADE))
    (red,) = find(world(events("R", "B"), walks=[("a", 1, range(3), 300, 330, mirror_uv(*PIT))]), tell(drawn(PIT), TRADE))
    assert (blue.view, red.view) == (0, 1)
    assert (blue.start, blue.end) == (red.start, red.end) and blue.score == pytest.approx(red.score, abs=0.01)


def test_missing_positions_lower_the_fit_and_never_hide_the_play():
    events, story = [event(380, "dragon", "B")], tell(drawn(PIT), step(taken=[took("dragon")]))
    (seen,) = find(world(events, walks=[AT_PIT]), story)
    (unseen,) = find(world(events, walks=[AT_PIT], hidden=[("a", 200, 400)]), story)
    assert unseen.score < seen.score and unseen.seen == 0 and seen.seen == 1


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_our_kill_and_nobody_getting_one_contradict_in_any_order(order):
    kills = [took("kill"), took("kill", "neither")]
    stories = world([event(405, "kill", target="r1")], walks=[AT_PIT])
    assert find(stories, tell(step(taken=[took("kill")])))
    assert not find(stories, tell(step(taken=[kills[i] for i in order])))
    assert not find(stories, tell(drawn(PIT, taken=[kills[i] for i in order])))


def test_one_event_never_counts_for_two_requests():
    one, two = [event(310, "tower", target="red-1")], [event(310, "tower", target="red-1"), event(360, "tower", target="red-2")]
    twice = tell(step(taken=[took("tower")]), step(taken=[took("tower")]))
    during_then_after = tell(drawn(PIT, taken=[took("tower")]), step(taken=[took("tower")]))
    in_one_step = tell(step(taken=[took("tower"), took("tower", "either")]))
    for story in (twice, during_then_after, in_one_step, tell(step(taken=[took("tower", count=2)]))):
        assert not find(world(one, walks=[AT_PIT]), story)
        assert len(find(world(two, walks=[AT_PIT]), story)) == 1


def test_a_situation_that_already_holds_counts_from_the_first_minute_asked_for():
    stories = world([event(t, "gold", gold=500) for t in range(50, 990, 20)])
    (play,) = find(stories, tell(step(state=[has("gold_lead", 1)]), from_minute=10))
    assert play.start == 600


def test_the_state_is_read_when_the_play_starts():
    """Enemy ahead when it starts, behind once we have Baron."""
    gold = [event(t, "gold", gold=-800) for t in range(200, 400, 20)] + [event(t, "gold", gold=900) for t in range(400, 700, 20)]
    events = sorted([*gold, event(390, "dragon", "R"), event(400, "baron", "B")], key=lambda e: e["clock_s"])
    behind = lambda who: tell(drawn(PIT, state=[has("gold_lead", 1, who=who)]), TRADE)
    assert [p.view for p in find(world(events, walks=[AT_PIT]), behind("them"))] == [0]
    assert not find(world(events, walks=[AT_PIT]), behind("us"))


def test_a_step_that_is_something_taken_starts_just_before_it():
    """"We take Baron while it is up" must not look at the second in which Baron has already died."""
    up = {"monster": "baron", "low": 0, "high": 0}
    first = step(taken=[took("baron")], timers=[up], state=[has("barons", 0, 0)])
    events = [event(1, "spawn") | {"monster": "baron"}, event(430, "baron", "B"), event(700, "baron", "B")]
    stories = world(events)
    assert (stories.states.status[429:431, 1] == gamestate.ALIVE).tolist() == [True, False]
    assert [f.end for f in find(stories, tell(first))] == [430]


def test_nobody_took_it_covers_the_time_after_the_step_before():
    story = tell(drawn(PIT), step(taken=[took("dragon", "neither")]))
    best = lambda *events: find(world(events, walks=[AT_PIT]), story, k=1)[0]
    assert best().game == "a" and 295 <= best().start <= 325
    assert best(event(400, "dragon", "R")).score < best().score


def test_a_play_never_crosses_into_the_next_game():
    end = [("a", 0, range(3), LENGTH - 20, LENGTH - 1, PIT)]
    assert not find(world(later=[event(5, "dragon", "B")], walks=end), tell(drawn(PIT), step(taken=[took("dragon")])))


def test_a_kill_ranks_by_how_close_it_was_to_where_it_was_asked_for():
    places = pl.DataFrame([(400, "kill", 0, *PIT), (LENGTH + PAD + 400, "kill", 0, 0.1, 0.9)], orient="row",
                          schema={"row": pl.Int64, "kind": pl.String, "side": pl.Int64, "u": pl.Float64, "v": pl.Float64})  # fmt: skip
    kill = [event(400, "kill", target="r1")]
    near, far = find(world(kill, kill, places=places), tell(step(taken=[took("kill", near=PIT)])))
    assert (near.game, near.score) == ("a", 1) and (far.game, far.score) == ("b", 0)


def acts(*rows):
    """Deaths and ultimates, as (second in game a, or b when over 1000, kind, slot, place)."""
    return pl.DataFrame([(row, kind, slot, *spot) for row, kind, slot, spot in rows], orient="row",
                        schema={"row": pl.Int64, "kind": pl.String, "slot": pl.Int64, "u": pl.Float64, "v": pl.Float64})  # fmt: skip


def fight(happened, near=PIT):
    return {"near": {"u": near[0], "v": near[1]}, "happened": happened}


BARON, B = (0.34, 0.70), LENGTH + PAD
SWAP = [event(400, "dragon", "R"), event(430, "baron", "B")]
OBJECTIVES = [took("dragon", "them"), took("baron")]
ULTS = [(395, "ultimate", slot, PIT) for slot in (0, 1, 5, 6)]


@pytest.mark.parametrize("happened, what", [
    (False, []),
    (True, [(390, "kill", 1, PIT)]),
    (True, [(440, "kill", 6, BARON)]),  # also a fight over the other half of the trade
    (True, ULTS),  # nobody died, but two of each team used their ultimates
    (False, ULTS[:3]),  # two against one
    (False, [(395, "ultimate", 0, PIT)] * 9 + [(395, "ultimate", 5, PIT)] * 9),  # one player each, again and again
    (False, [(390, "kill", 1, HOME), *[(395, "ultimate", s, HOME) for s in range(10)]]),  # a fight somewhere else
    (False, [(300, "kill", 1, PIT)]),  # long before
])  # fmt: skip
def test_a_trade_has_no_fight_over_either_side_of_it(happened, what):
    stories = world(SWAP, fighting=acts(*what))
    assert len(find(stories, tell(step(taken=OBJECTIVES)))) == 1
    trades = find(stories, tell(step(taken=OBJECTIVES, fights=[fight(False), fight(False, BARON)])))
    assert len(trades) == (not happened)


def test_a_fight_is_searched_from_both_sides_and_bigger_ones_come_first():
    small, big = [(390, "kill", 1, PIT)], [(B + 390, "kill", s, PIT) for s in (1, 2, 6)] + [(B + r, k, s, p) for r, k, s, p in ULTS]
    story = tell(step(taken=[took("dragon", "either")], fights=[fight(True)]))
    dragon = [event(400, "dragon", "R")]
    first, second = find(world(dragon, dragon, fighting=acts(*small, *big)), story)
    assert (first.game, second.game) == ("b", "a") and first.score == pytest.approx(5 / 6) and second.score == pytest.approx(1 / 6)
    assert any("3 died, 2 of us and 2 of them used ultimates" in line for line in first.steps)
    flipped = acts(*[(r, k, (s + 5) % 10, mirror_uv(*p)) for r, k, s, p in small])
    (red,) = find(world([event(400, "dragon", "B")], fighting=flipped), tell(step(taken=[took("dragon", "them")], fights=[fight(True)])))
    assert red.view == 1


def test_the_pits_are_in_the_same_place_for_both_teams():
    """The map isn't quite symmetric, so a mirrored pit would be off by about 900 units."""
    edge = (BARON[0] + 0.19, BARON[1])  # inside the reach of the real pit, outside a mirrored one's
    swap = [event(400, "dragon", "B"), event(430, "baron", "R")]
    story = tell(step(taken=OBJECTIVES, fights=[fight(False), fight(False, BARON)]))
    assert [f.view for f in find(world(swap, fighting=acts()), story)] == [1]
    assert not find(world(swap, fighting=acts((429, "kill", 0, edge))), story)


def test_elder_is_not_just_any_dragon():
    drake = event(400, "dragon", "B") | {"type": "player-completed-slayCloudDrake"}
    elder = event(700, "dragon", "B") | {"type": "player-completed-slayElderDragon"}
    ends = lambda kind: sorted(f.end for f in find(world([drake, elder]), tell(step(taken=[took(kind)]))))  # noqa: E731
    assert ends("elder") == [700] and ends("dragon") == [400, 700]
    assert not find(world([drake]), tell(step(taken=[took("elder")])))
    late = tell(step(taken=[took("dragon")]), step(taken=[took("elder", "neither")]))
    assert [f.end for f in find(world([event(650, "dragon", "B") | {"type": "slayCloudDrake"}, elder]), late)] == [700]  # not the drake, as Elder follows it


def test_a_fight_for_elder_dragon():
    """What a coach asked for: a fight at the pit, then Elder. Not Elder taken alone, and not a fight over a drake."""
    elder = event(420, "dragon", "B") | {"type": "player-completed-slayElderDragon"}
    story = tell(drawn(PIT, fights=[fight(True)]), step(taken=[took("elder", "either")]))
    there = [(400, "kill", 6, PIT)]
    assert find(world([elder], walks=[AT_PIT], fighting=acts(*there)), story)
    assert not find(world([elder], walks=[AT_PIT], fighting=acts()), story)
    assert not find(world([event(420, "dragon", "B")], walks=[AT_PIT], fighting=acts(*there)), story)


def test_a_fight_needs_something_to_be_part_of_and_the_records_to_see_it():
    with pytest.raises(ValueError, match="needs a drawing"):
        st.tidy(tell(step(fights=[fight(True)])))
    with pytest.raises(ValueError, match="ghostline clean"):
        find(world(SWAP), tell(step(taken=OBJECTIVES, fights=[fight(False)])))
    told = st.describe(tell(step(taken=OBJECTIVES, fights=[fight(False), fight(True, BARON)])))
    assert "no fight near the dragon pit, a fight near the Baron and Herald pit" in told


def test_presence_only_ranks_and_unseen_counts_as_half():
    rows = 2 * (LENGTH + PAD)
    areas = np.full((rows, 10), AREAS.index("jungle"), np.int8)
    areas[:, 5:9] = AREAS.index("bot")
    areas[LENGTH + PAD :, 5:9] = AREAS.index("top")
    events = [event(400, "dragon", "B")]
    there = {"who": "them", "role": None, "area": "bot", "low": 2, "high": None}
    first, second = find(world(events, events, areas=areas), tell(step(taken=[took("dragon")], present=[there])))
    assert (first.game, first.score, second.score) == ("a", 1, 0)
    areas[LENGTH + PAD :, 5:9] = -1
    assert find(world(events, events, areas=areas), tell(step(taken=[took("dragon")], present=[there])))[1].score == 0.5
    assert tactics.UNKNOWN == -1


def test_starts_of_one_moment_are_one_result_and_games_can_be_limited():
    events, story = [event(420, "dragon", "B")], tell(drawn(PIT), step(taken=[took("dragon")]))
    stories = world(events, events, walks=[AT_PIT])
    assert len(find(stories, story)) == 2 and len(find(stories, story, k=1)) == 1
    assert [p.game for p in find(stories, story, split="validation")] == ["b"]


def test_a_spawn_timer_can_be_asked_for():
    countdown = event(300, "countdown") | {"monster": "infernalDrake", "seconds": 100}
    timer = lambda low, high: tell(step(timers=[{"monster": "dragon", "low": low, "high": high}]))
    stories = world([countdown])
    assert [p.start for p in find(stories, timer(10, 40), k=1)] == [360]
    assert [p.start for p in find(stories, timer(0, 0), k=1)] == [400]


@pytest.mark.parametrize("steps, words", [
    ([], "Nothing"), ([step()], "empty"), ([step(taken=[took("dragon", "neither")])], "can't begin"),
    ([drawn(PIT, seconds=40)], "5 to 30"), ([drawn(PIT, players=6)], "at most five"), ([drawn((1.2, 0.1))], "between 0 and 1"),
    ([step(taken=[took("dragon", near=PIT)])], "Only kills"), ([step(taken=[took("kill", count=0)])], "1 or more"),
    ([step(taken=[took("kill")])] * 7, "at most 6"),
])  # fmt: skip
def test_what_cannot_be_searched_says_why(steps, words):
    with pytest.raises(ValueError, match=words):
        find(world(), tell(*steps))


def test_the_fit_is_one_for_the_rarest_matches_and_zero_for_the_worst():
    reference = np.arange(10_000, dtype=np.float32)
    worst, middle, best = story_rank.value(np.array([-5, 9000, 20_000]), reference)
    assert worst == 0 and middle == pytest.approx(1 / 3, abs=0.01) and best == 1


def test_a_story_file_is_checked_without_quoting_it():
    with pytest.raises(ValueError, match="Invalid story at steps") as caught:
        st.parse(json.dumps({"steps": "secret", "from_minute": None, "to_minute": None, "ignored": []}))
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("path", sorted((Path(__file__).parents[1] / "stories").glob("*.json")), ids=lambda p: p.stem)
def test_the_stories_that_come_with_ghostline_can_be_searched(path):
    story = st.parse(path.read_text(encoding="utf-8"))
    assert st.tidy(story) and st.describe(story)


def test_distances_are_the_simple_search_at_the_speed_drawn():
    """Same costs as `ghostline search`, on random positions with gaps and deaths, from both sides."""
    rng, stories = np.random.default_rng(3), world()
    t = stories.timeline
    t.uv[:] = rng.random(t.uv.shape)
    t.state[:] = np.where(rng.random(t.state.shape) < 0.4, MISSING, OBSERVED)
    t.alive[:] = rng.random(t.alive.shape) < 0.9
    path = lambda *spots: [{"u": u, "v": v} for u, v in spots]
    players = [("us", None, path(PIT, MID)), ("us", "jungle", path(MID)), ("us", None, path(HOME, PIT)), ("them", None, path(PIT))]
    (sketch,) = st.sketches(st.Step.model_validate(step(seconds=20, drawings=[
        {"players": [{"who": who, "role": role, "path": p} for who, role, p in players]}])))  # fmt: skip
    rows, ranker = np.arange(50, 900, 5), story_rank.Distances(t, stories.states)
    simple = Baseline(t, Index(pl.DataFrame({"row": [0], "start_s": [0], "game_id": ["a"]})))
    for view, points in enumerate(simple.point_costs(sketch)):
        assert ranker._cost(sketch, rows, view) == pytest.approx(simple._play(sketch, points, 1.0).numpy()[rows], abs=1e-5)


@pytest.mark.parametrize("reach", [0, 1, 2, 6, 7, 8, 30, 500])
def test_the_best_ahead_matches_looking_at_every_value(reach):
    values = np.random.default_rng(1).integers(0, 40, 200).astype(np.float32)
    values[::7] = -np.inf
    best, at = best_ahead(values, reach)
    for i in range(len(values)):
        ahead = values[i : i + reach + 1]
        assert best[i] == ahead.max() and at[i] == i + ahead.argmax()
