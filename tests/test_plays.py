"""Searching for plays described in steps, on two made-up games."""

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from ghostline import config, gamestate, tactics
from ghostline.behaviour_data import NAMES
from ghostline.plays import MEASURES, TACTICS, WHERE, Plays, Query, describe, load_tactics
from ghostline.roles import ROLES
from ghostline.sketch import COUNTS, LEADS, TAKERS
from ghostline.tactic_facts import AREAS, DEAD, PLACES, UNSEEN

SIDES = {"B": 0, "R": 1} | {f"b{i}": 0 for i in range(5)} | {f"r{i}": 1 for i in range(5)}
LENGTH = 1000  # rows per game
WITHIN = config.load()["ask"]["within_s"]
UNCLEAR, HOLD, TURN, BACK_OFF, SPLIT = range(-1, 4)


def event(clock, kind, team=None, target=""):
    return {
        "clock_s": clock, "seq": 0, "kind": kind, "target_id": target, "team_id": team, "monster": None,
        "seconds": None, "type": kind, "blue_gold": None, "red_gold": None,
    }  # fmt: skip


def world(events=(), visits=(), later=()):
    """events happen in game a, later ones in game b. A visit is (game, side, first second, tactic of each phase)."""
    games = [
        {"game_id": g, "offset": i * LENGTH, "duration_s": LENGTH - 1, "split": "train"} for i, g in enumerate("ab")
    ]
    states = gamestate.build(2 * LENGTH, games, {"a": list(events), "b": list(later)}, {"a": SIDES, "b": SIDES})
    rows = [
        (game, side, "train", number, first + 5 * i, tactic)
        for number, (game, side, first, tactics) in enumerate(visits) for i, tactic in enumerate(tactics)
    ]  # fmt: skip
    columns = {"game_id": pl.String, "side": pl.Int32, "split": pl.String, "approach": pl.Int32, "phase_s": pl.Int64, "tactic": pl.Int8}
    return Plays(states, pl.DataFrame(games), pl.DataFrame(rows, schema=columns, orient="row"))


def did(tactic, who="us", at="dragon"):
    return {"who": who, "did": tactic, "at": at}


def took(kind, by="us"):
    return {"kind": kind, "by": by}


def during(take):
    return {"meanwhile": take}


def there(area, low, high=None, who="us", role=None):
    return {"who": who, "role": role, "area": area, "low": low, "high": high}


def has(measure, low, high=None, who="us"):
    return {"who": who, "measure": measure, "low": low, "high": high}


def ask(*steps, state=(), **limits):
    """Each step is a list of what happens in it. Things that hold meanwhile are wrapped by during()."""
    steps = [
        {
            "actions": [x for x in s if "did" in x], "taken": [x for x in s if "kind" in x],
            "meanwhile": [x["meanwhile"] for x in s if "meanwhile" in x],
            "state": [x for x in s if "measure" in x], "present": [x for x in s if "area" in x],
        }
        for s in steps
    ]  # fmt: skip
    return Query.model_validate({"steps": steps, "state": list(state), "from_minute": None, "to_minute": None, "ignored": []} | limits)


TRADE = ask([did("back_off")], [took("baron"), took("dragon", "them")])
LEFT = ("a", 0, 100, [HOLD, BACK_OFF])  # blue backs off from 105 to 115


def test_the_example_is_found_and_told_step_by_step():
    (play,) = world([event(140, "dragon", "R"), event(170, "baron", "B")], [LEFT]).find(TRADE)
    assert (play.game, play.view, play.start, play.end, play.sure) == ("a", 0, 105, 170, True)
    assert play.steps == ["1:45 · We backed off from dragon", "2:20 · They took dragon", "2:50 · We took Baron"]


def test_a_trade_happens_in_either_order():
    assert world([event(140, "baron", "B"), event(170, "dragon", "R")], [LEFT]).find(TRADE)


@pytest.mark.parametrize("events", [
    [event(140, "baron", "B")],  # they took nothing
    [event(140, "dragon", "B"), event(170, "baron", "B")],  # we took both
    [event(140, "dragon", "R"), event(170, "baron", "R")],  # they took both
    [event(90, "baron", "B"), event(140, "dragon", "R")],  # Baron came first
    [event(140, "dragon", "R"), event(115 + WITHIN + 1, "baron", "B")],  # too late
])  # fmt: skip
def test_what_is_not_the_example(events):
    assert not world(events, [LEFT]).find(TRADE)


def test_the_time_limit_includes_its_last_second():
    assert world([event(140, "dragon", "R"), event(115 + WITHIN, "baron", "B")], [LEFT]).find(TRADE)


def test_red_can_be_us():
    (play,) = world([event(140, "dragon", "B"), event(170, "baron", "R")], [("a", 1, 100, [BACK_OFF])]).find(TRADE)
    assert play.view == 1 and play.steps[-1].endswith("We took Baron")


def test_the_other_team_can_be_the_one_backing_off():
    (play,) = world([event(140, "dragon", "R")], [LEFT]).find(ask([did("back_off", "them")], [took("dragon")]))
    assert play.view == 1  # red took it, so red is us


def test_an_unclear_visit_is_only_possible_and_says_why():
    (play,) = world([event(140, "dragon", "R"), event(170, "baron", "B")], [("a", 0, 100, [HOLD, UNCLEAR])]).find(TRADE)
    assert not play.sure
    assert play.steps[0] == "1:45 · We were at dragon. Too few positions to tell what we did"


@pytest.mark.parametrize("tactic", [HOLD, TURN, SPLIT])
def test_a_visit_that_ended_another_way_is_not_even_possible(tactic):
    assert not world([event(140, "dragon", "R"), event(170, "baron", "B")], [("a", 0, 100, [UNCLEAR, tactic])]).find(TRADE)


def test_an_unclear_visit_with_nothing_else_confirmed_is_left_out():
    assert not world(visits=[("a", 0, 100, [UNCLEAR])]).find(ask([did("back_off")]))


def test_one_unclear_visit_never_fills_two_steps():
    turned_then_left = ask([did("turn")], [did("back_off")], [took("baron")])
    events = [event(170, "baron", "B")]
    assert not world(events, [("a", 0, 100, [UNCLEAR, UNCLEAR, UNCLEAR])]).find(turned_then_left)
    (play,) = world(events, [("a", 0, 100, [TURN, BACK_OFF])]).find(turned_then_left)
    assert play.sure
    assert not world(events, [("a", 0, 100, [BACK_OFF, TURN])]).find(turned_then_left)


def test_a_gap_in_positions_does_not_split_what_a_team_did():
    (play,) = world(visits=[("a", 0, 100, [HOLD, UNCLEAR, HOLD])]).find(ask([did("hold")]))
    assert (play.start, play.end) == (100, 120)


def test_two_starts_with_one_ending_count_once_from_the_later_one():
    visits = [("a", 0, 40, [BACK_OFF]), ("a", 0, 110, [BACK_OFF])]
    (play,) = world([event(140, "dragon", "R"), event(150, "baron", "B")], visits).find(TRADE)
    assert play.start == 110


def test_a_confirmed_start_beats_a_later_unclear_one():
    visits = [("a", 0, 40, [BACK_OFF]), ("a", 0, 110, [UNCLEAR])]
    (play,) = world([event(140, "dragon", "R"), event(150, "baron", "B")], visits).find(TRADE)
    assert play.sure and play.start == 40


def test_a_play_never_runs_into_the_next_game():
    visits = [("a", 0, LENGTH - 20, [BACK_OFF])]
    assert not world([event(995, "dragon", "R")], visits, later=[event(20, "baron", "B")]).find(TRADE)


def test_nobody_taking_it():
    left_alone = ask([did("back_off")], [took("dragon", "neither")])
    (play,) = world(visits=[LEFT]).find(left_alone)
    assert play.steps[-1] == f"1:55 · Nobody took dragon within {WITHIN}s"
    assert not world([event(140, "dragon", "R")], [LEFT]).find(left_alone)
    assert world([event(116 + WITHIN, "dragon", "R")], [LEFT]).find(left_alone)


def test_two_kills_need_two_kills():
    double = ask([took("kill"), took("kill")])
    assert not world([event(100, "kill", target="r1")]).find(double)
    assert world([event(100, "kill", target="r1"), event(110, "kill", target="r2")]).find(double)
    in_turn = ask([took("kill")], [took("kill")])
    assert not world([event(100, "kill", target="r1")]).find(in_turn)


def test_newest_games_come_first():
    one = event(100, "baron", "B")
    assert [p.game for p in world([one], later=[one]).find(ask([took("baron")]))] == ["b", "a"]


def test_the_state_is_read_when_the_play_starts():
    one = [{"who": "them", "measure": "elemental_drakes", "low": 1, "high": 1}]
    query = ask([took("baron")], state=one)
    assert world([event(50, "dragon", "R"), event(100, "baron", "B")]).find(query)
    assert not world([event(100, "baron", "B"), event(150, "dragon", "R")]).find(query)


def test_a_state_alone_finds_when_it_begins():
    query = ask(state=[{"who": "them", "measure": "barons", "low": 1, "high": None}])
    (play,) = [p for p in world([event(300, "baron", "R")]).find(query) if p.game == "a"]
    assert (play.view, play.start, play.steps) == (0, 300, ["5:00 · Their Barons: 1 or more"])


def test_minutes_limit_the_start():
    w = world([event(100, "baron", "B"), event(700, "baron", "B")])
    assert [p.start for p in w.find(ask([took("baron")], from_minute=5))] == [700]
    assert [p.start for p in w.find(ask([took("baron")], to_minute=5))] == [100]


@pytest.mark.parametrize("query, words", [
    (ask([did("back_off", at="baron")]), "at Baron isn't worked out here yet"),
    (ask([took("baron"), there("bot", 2)]), "Where players were"),
    (ask(), "Nothing in that can be searched"),
    (ask([]), "empty"),
    (ask([took("dragon", "neither")]), "can't begin with nobody"),
    (ask([took("baron")], state=[{"who": "us", "measure": "barons", "low": 3, "high": 1}]), "lowest"),
    (ask([took("baron")], state=[{"who": "us", "measure": "barons", "low": x, "high": x} for x in (1, 2)]), "twice"),
])  # fmt: skip
def test_what_cannot_be_searched_says_so(query, words):
    with pytest.raises(ValueError, match=words):
        world(visits=[LEFT]).find(query)


def test_without_labels_only_plays_that_need_them_are_refused():
    w = world([event(100, "baron", "B")])
    w.tactics = None
    assert w.find(ask([took("baron")])) and w.without_tactics(TRADE) == 0
    with pytest.raises(ValueError, match="behaviour-trial"):
        w.find(TRADE)


def test_games_nobody_has_labelled_are_counted():
    w = world(visits=[LEFT])
    w.games[1]["split"] = "test"
    assert w.without_tactics(TRADE) == 1 and w.without_tactics(ask([took("baron")])) == 0


def test_the_query_in_words():
    assert describe(TRADE) == "we backed off from dragon → we took Baron and they took dragon"
    behind = {"who": "us", "measure": "gold_lead", "low": None, "high": -2000}
    assert describe(ask([took("tower", "either")], state=[behind], to_minute=20)) == (
        "either team destroyed a tower, when our gold lead: -2000 or less, from 0:00 to 20:00"
    )


def test_the_query_allows_exactly_what_can_be_searched():
    """The names are written out for the language model. They must not drift from the ones used elsewhere."""
    defs = Query.model_json_schema()["$defs"]
    values = lambda model, field: defs[model]["properties"][field]["enum"]
    assert values("Action", "did") == list(TACTICS)
    assert set(NAMES["tactic"]).issubset(TACTICS)
    assert values("Take", "kind") == list(gamestate.TAKEN) and values("Take", "by") == list(TAKERS)
    assert set(values("Condition", "measure")) == {*COUNTS, *LEADS} == set(MEASURES)
    assert values("Action", "at") == list(PLACES)
    assert set(values("Presence", "area")) == set(WHERE) == {a for a in AREAS if "base" not in a} | {"own_base", "enemy_base"}
    assert defs["Presence"]["properties"]["role"]["anyOf"][0]["enum"] == list(ROLES)


def test_every_object_the_model_fills_in_is_strict():
    schema = Query.model_json_schema()
    for part in (schema, *schema["$defs"].values()):
        assert part["additionalProperties"] is False and set(part["required"]) == set(part["properties"])


def test_labels_are_read_from_the_chosen_column(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "artifacts", lambda *parts: tmp_path)
    assert load_tactics(None) is None
    s = config.load()["ask"]
    (tmp_path / s["tactics_from"]).mkdir()
    row = {"game_id": ["g"], "side": [0], "split": ["train"], "approach": [3], "phase_s": [50], "other": [1]}
    pl.DataFrame(row | {s["tactics"]: [BACK_OFF]}).write_parquet(tmp_path / s["tactics_from"] / "sequence.parquet")
    assert load_tactics(None)["tactic"].to_list() == [BACK_OFF]


def tree_world(movement, events=(), side=0, place="dragon", **columns):
    """Each entry describes a regular phase starting at 1:40, then 1:45, etc."""
    w = world(events)
    count = len(movement)
    index = pl.DataFrame({
        "game_id": ["a"] * count, "split": ["train"] * count, "side": [side] * count,
        "phase_s": np.arange(count) * 5 + 100, "alive_count": [5] * count,
        "enemy_alive": [5] * count, "enemy_near": [3] * count, "enemy_seen": [5] * count, "place": [place] * count,
        "up": [True] * count, "took": [False] * count, "own_deaths": [0] * count, "early_deaths": [0] * count, "enemy_deaths": [0] * count,
        "ultimates": [0] * count, "ultimates_unplaced": [0] * count,
    } | columns)
    enemy, cohesion = np.array(movement, dtype=float).transpose(1, 0, 2)
    v = dict(start_distance=np.full_like(enemy, 1500), end_distance=np.full_like(enemy, 1500),
             pit=np.zeros_like(enemy), involved=np.ones_like(enemy, bool), enemy=enemy,
             displacement=abs(enemy), cohesion=cohesion, spread=np.full_like(enemy, 1000))
    w.tactics = tactics.evaluate(index, v)
    return w


def test_components_must_overlap_and_respect_perspective():
    query = ask([did("closing", "them"), did("grouping", "them")])
    still, moving = [0] * 5, [1000] * 5
    assert not tree_world([(moving, still), (still, moving)]).find(query)
    (play,) = tree_world([(moving, moving)]).find(query)
    assert play.view == 1 and "They" in play.steps[0] and "5/5 tracked closing" in play.steps[0]
    with pytest.raises(ValueError, match="contradictory"):
        tree_world([(still, still)]).find(ask([did("closing"), did("withdrawing")]))


def test_partial_turn_and_parent_can_find_same_movement():
    w = tree_world([([800, 800, 0, 0, 0], [0] * 5)])
    for tactic in ("partial_turn", "turn", "engage", "maintain_control"):
        (play,) = w.find(ask([did(tactic)]))
        assert play.sure and (play.start, play.end) == (100, 110)
    assert not w.find(ask([did("full_turn")]))
    with pytest.raises(ValueError, match="component tree"):
        world(visits=[LEFT]).find(ask([did("partial_turn")]))


@pytest.mark.parametrize("reverse", [True, False])
def test_drake_state_contest_disengage_and_trade(reverse):
    query = Query.model_validate_json((Path(__file__).parents[1] / "queries/contest_disengage_trade.json").read_text())
    first = [event(i, "dragon", "B") for i in (10, 30, 60)]
    dragon, baron = (140, 235) if reverse else (235, 140)
    events = first + [event(dragon, "dragon", "B"), event(baron, "baron", "R")]
    movement = [([0] * 5, [0] * 5), ([-900] * 5, [0] * 5)]
    (play,) = tree_world(movement, events, side=1).find(query)
    assert play.sure and play.view == 1 and len(play.steps) == 4
    assert "their elemental drakes 3" in play.steps[0]
    assert play.start == 100 and play.end == 235
    assert not tree_world(movement, events[1:], side=1).find(query)
    assert not tree_world(movement, first + [event(140, "dragon", "B"), event(236, "baron", "R")], side=1).find(query)
    assert not tree_world(movement[:1], events, side=1).find(query)
    movement[1] = ([np.nan] * 5, [0] * 5)
    (uncertain,) = tree_world(movement, events, side=1).find(query)
    assert not uncertain.sure and "insufficient evidence" in uncertain.steps[1]
    movement[1] = ([900] * 5, [0] * 5)
    assert not tree_world(movement, events, side=1).find(query)


def test_start_constraints_apply_before_duplicate_endings_are_merged():
    query = ask([did("back_off")], [took("baron")], to_minute=1)
    visits = [("a", 0, 40, [BACK_OFF]), ("a", 0, 110, [BACK_OFF])]
    (play,) = world([event(140, "baron", "B")], visits).find(query)
    assert play.start == 40


def test_cross_map_recipes_are_valid_steps():
    for raw in tactics.catalogue()["cross_map_response"].values():
        assert ask(raw["taken"]).steps[0].model_dump() == raw


def test_unknown_phases_do_not_create_a_transition_by_themselves():
    visit = [([np.nan] * 5, [np.nan] * 5)] * 3
    w = tree_world(visit, [event(150, "baron", "B")])
    assert not w.find(ask([did("turn")], [did("disengage")], [took("baron")]))


STILL, LEAVING, CLOSING = ([0] * 5, [0] * 5), ([-900] * 5, [0] * 5), ([900] * 5, [0] * 5)


@pytest.mark.parametrize("second, found", [(94, False), (95, True), (104, True), (115, True), (116, False), (140, False)])
def test_while_means_during_the_movement_and_not_after_it(second, found):
    """The movement runs from 100 to 110, and may be up to 5 s off either way."""
    query = ask([did("back_off"), during(took("tower", "them"))])
    assert bool(tree_world([LEAVING], [event(second, "tower", target="blue-turret-mid-1")]).find(query)) is found


def test_giving_ground_is_followed_to_the_end_of_the_fight():
    """A clip lasts 10 s and a new one starts every 5 s, so the clip two later is the first that doesn't overlap."""
    back_off = ask([did("back_off")])
    (left,) = tree_world([STILL, LEAVING], took=[False] * 2).find(back_off)
    assert "didn't go back in" in left.steps[0]
    (back,) = tree_world([LEAVING, STILL, CLOSING]).find(back_off)
    assert "but went back in later" in back.steps[0]  # still shown, and it says so
    for between in (1, 14):  # also when the fight goes on for longer than a minute
        (later,) = tree_world([LEAVING, *[CLOSING] * between, STILL, LEAVING]).find(back_off)
        assert later.start == 110 + 5 * between and "didn't go back in" in later.steps[0]  # the one that lasted
    w = tree_world([LEAVING, STILL, STILL])
    w.tactics = w.tactics.with_columns(is_hold=pl.lit(tactics.UNKNOWN))
    (unclear,) = w.find(back_off)
    assert unclear.sure and "too few positions to tell if they went back in" in unclear.steps[0]


def test_a_play_told_by_giving_ground_that_lasted_is_preferred():
    query, events = ask([did("back_off")], [took("dragon", "them")]), [event(160, "dragon", "R")]
    (play,) = tree_world([LEAVING, CLOSING, STILL, LEAVING], events).find(query)
    assert play.start == 115 and "didn't go back in" in play.steps[0]


def test_going_back_in_is_found_when_asked_for():
    fight, events = [LEAVING, STILL, CLOSING], [event(130, "dragon", "B")]
    for steps in ([[did("back_off")], [did("turn")]], [[did("back_off")], [took("dragon")]], [[did("withdrawing")]]):
        (play,) = tree_world(fight, events).find(ask(*steps))
        assert "went back in" not in play.steps[0]  # asked for, or only a movement


def test_while_nobody_died():
    query = ask([did("back_off"), during(took("kill", "neither"))])
    assert tree_world([LEAVING], [event(140, "kill", target="b1")]).find(query)
    assert not tree_world([LEAVING], [event(105, "kill", target="b1")]).find(query)


def test_one_thing_taken_meanwhile_is_not_counted_twice():
    both = ask([did("back_off"), during(took("kill", "either")), during(took("kill", "us"))])
    one = event(105, "kill", target="r1")
    assert not tree_world([LEAVING], [one]).find(both)
    assert tree_world([LEAVING], [one, event(106, "kill", target="b1")]).find(both)


def test_state_of_a_later_step_is_read_when_that_step_starts():
    up = has("elemental_drakes", 1)
    query = ask([did("back_off")], [took("baron"), up])
    before, after = event(120, "dragon", "B"), event(150, "dragon", "B")
    (play,) = tree_world([LEAVING], [before, event(140, "baron", "B")]).find(query)
    assert play.sure and any("our elemental drakes 1" in s for s in play.steps)
    assert not tree_world([LEAVING], [event(140, "baron", "B"), after]).find(query)
    # The same condition on the whole play is read at its start instead.
    assert not tree_world([LEAVING], [before, event(140, "baron", "B")]).find(ask([did("back_off")], [took("baron")], state=[up]))


def test_a_player_up():
    query = ask([took("baron"), has("alive_lead", 1)])
    assert world([event(90, "kill", target="r1"), event(100, "baron", "B")]).find(query)
    assert not world([event(100, "baron", "B")]).find(query)
    assert not world([event(90, "kill", target="b1"), event(100, "baron", "B")]).find(query)


def test_actions_at_baron_are_apart_from_actions_at_dragon():
    w = tree_world([LEAVING], place="baron")
    (play,) = w.find(ask([did("back_off", at="baron")]))
    assert play.steps[0].startswith("1:40 · We backed off from Baron")
    assert not w.find(ask([did("back_off")]))
    with pytest.raises(ValueError, match="dragon and Baron in the same step"):
        w.find(ask([did("setup"), did("hold", at="baron")]))


def test_each_team_can_be_at_its_own_objective_at_once():
    w = tree_world([LEAVING])
    w.tactics = pl.concat([w.tactics, tree_world([STILL], side=1, place="baron").tactics])
    assert w.find(ask([did("back_off"), did("setup", "them", "baron")]))
    assert not w.find(ask([did("back_off", "them"), did("setup", at="dragon")]))


def spots(w, where):
    """where maps a slot to its area for the whole of both games. Everyone else is in the jungle."""
    w.areas = np.full((2 * LENGTH, 10), AREAS.index("jungle"), np.int8)
    for slot, area in where.items():
        w.areas[:, slot] = AREAS.index(area) if isinstance(area, str) else area
    return w


@pytest.mark.parametrize("where, sure", [
    ({5: "bot", 6: "bot"}, True), ({5: "bot"}, None), ({5: "bot", 6: UNSEEN}, False), ({5: "bot", 6: DEAD}, None),
])  # fmt: skip
def test_two_of_them_bot(where, sure):
    """Someone who isn't seen could be there. Someone dead can't."""
    found = spots(world([event(100, "baron", "B")]), where).find(ask([took("baron"), there("bot", 2, who="them")]))
    assert [p.sure for p in found] == ([] if sure is None else [sure])


def test_exactly_three_needs_everyone_else_seen_elsewhere():
    query = ask([took("baron"), there("baron", 3, 3)])
    three = {0: "baron", 1: "baron", 2: "baron"}
    one = [event(100, "baron", "B")]
    (play,) = spots(world(one), three).find(query)
    assert play.sure and "1:40 · 3 of us are at Baron" in play.steps
    assert not spots(world(one), three | {3: UNSEEN}).find(query)[0].sure
    assert not spots(world(one), three | {3: "baron"}).find(query)


def test_one_player_there_or_not_there():
    missing = ask([took("baron"), there("baron", 0, 0, "them", "jungle")])
    one = [event(100, "baron", "B")]
    (play,) = spots(world(one), {6: "top"}).find(missing)
    assert play.sure and "Their jungler is not at Baron" in play.steps[0] + play.steps[1]
    assert not spots(world(one), {6: "baron"}).find(missing)
    assert not spots(world(one), {6: UNSEEN}).find(missing)[0].sure


def test_bases_follow_the_side():
    query = ask([took("baron"), there("own_base", 1)])
    assert spots(world([event(100, "baron", "B")]), {0: "blue_base"}).find(query)
    assert not spots(world([event(100, "baron", "B")]), {0: "red_base"}).find(query)
    assert spots(world([event(100, "baron", "R")]), {5: "red_base"}).find(query)


def test_a_step_can_be_only_where_players_are():
    query = ask([there("mid", 4)], [took("tower")])
    w = spots(world([event(150, "tower", target="red-turret-mid-1")]), {})
    w.areas[100:130, :4] = AREAS.index("mid")
    w.areas[110:115, 0] = UNSEEN  # a gap is not a second start
    (play,) = w.find(query)
    assert (play.start, play.end) == (100, 150) and play.steps == ["1:40 · 4 of us are mid", "2:30 · We destroyed a tower"]
    later = ask([took("tower")], [there("mid", 4)])
    assert not w.find(later)
    w.areas[160:170, :4] = AREAS.index("mid")
    (play,) = w.find(later)
    assert (play.start, play.end) == (150, 160)


def test_context_alone_never_confirms_an_unreadable_movement():
    unreadable = ([np.nan] * 5, [np.nan] * 5)
    query = ask([did("back_off"), there("bot", 1, who="them"), has("alive_lead", 0)])
    assert not spots(tree_world([unreadable]), {5: "bot"}).find(query)
    assert spots(tree_world([LEAVING]), {5: "bot"}).find(query)[0].sure


@pytest.mark.parametrize("query, words", [
    (ask([took("dragon"), during(took("tower"))]), "needs a movement"),
    (ask([took("dragon"), there("bot", 3, 1)]), "lowest first"),
    (ask([took("dragon"), there("bot", None)]), "lowest or highest"),
    (ask([did("lost_player"), did("no_losses")]), "contradictory"),
    (ask([took("dragon"), has("barons", 1), has("barons", 2)]), "twice"),
])  # fmt: skip
def test_components_that_make_no_sense_are_refused(query, words):
    with pytest.raises(ValueError, match=words):
        spots(tree_world([STILL]), {}).find(query)


def test_everything_in_a_step_is_said_back():
    query = ask([did("back_off"), during(took("tower", "them")), there("bot", 2, who="them")], [took("baron"), has("gold_lead", 2000)])
    assert describe(query) == (
        "we backed off from dragon while they destroyed a tower and 2 or more of them are bot"
        " → we took Baron while our gold lead: 2000 or more"
    )


def test_saved_queries_can_all_be_searched():
    for path in (Path(__file__).parents[1] / "queries").glob("*.json"):
        spots(tree_world([STILL]), {}).find(Query.model_validate_json(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_our_kill_and_nobody_getting_one_contradict_in_any_order(order):
    kills = [during(took("kill")), during(took("kill", "neither"))]
    stories = world([event(108, "kill", target="r1")], [LEFT])
    assert stories.find(ask([did("back_off"), kills[0]]))
    assert not stories.find(ask([did("back_off"), *(kills[i] for i in order)]))


def test_a_state_that_already_holds_counts_from_the_first_minute_asked_for():
    gold = [event(t, "gold") | {"blue_gold": 500, "red_gold": 0} for t in range(50, 990, 20)]
    (play,) = world(gold).find(ask([has("gold_lead", 1)], from_minute=10))
    assert play.start == 600
