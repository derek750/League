"""Invented decisions and recorded actions; no licensed match excerpts."""

from dataclasses import replace
from types import SimpleNamespace
import threading

import numpy as np
import polars as pl
import pytest
from fastapi.testclient import TestClient

from ghostline import ask, config, story_rank, story_ask
from ghostline.api.app import create_app
from ghostline.api.context_search import ContextRanker
from ghostline.api.finder import Finder
from ghostline.api.library import Library
from ghostline.api.scenes import SceneStore
from ghostline.api.schemas import GameSummary, SearchFromHereRequest
from ghostline.geometry import mirror_uv
from ghostline.windows import OBSERVED, MISSING
from test_story import PIT, TRADE, event, find, step, tell, took, world


def fictional_finder(stories):
    games = {g["game_id"]: g for g in stories.games.to_dicts()}
    library = SimpleNamespace(
        timeline=stories.timeline,
        offset=lambda game: games[game]["offset"],
        summary=lambda game: GameSummary(id=game, event="Invented cup", league="Invented", date="2026-01-01", patch="16.1", game_number=1,
                                         duration_s=999, blue="Blue", red="Red", winner_side=None),
        events=pl.DataFrame(schema={"game_id": pl.String, "kind": pl.String, "clock_s": pl.Int64, "seq": pl.Int64}),
    )
    finder = Finder.__new__(Finder)
    finder.library = library
    finder.plays = SimpleNamespace(states=stories.states)
    finder._stories = stories, story_rank.Distances(stories.timeline, stories.states)
    finder._one_at_a_time = threading.Lock()
    return finder


def request(**overrides):
    return SearchFromHereRequest(game_id="a", decision_second=200, text="we take Baron while they take dragon", **overrides)


def three_candidates():
    events = [event(300, "dragon", "R"), event(305, "baron", "B"),
              event(600, "dragon", "R"), event(605, "baron", "B"),
              event(900, "dragon", "B"), event(905, "baron", "B")]
    walks = [(g, side, range(5), start, end, PIT) for g, start, end in [("a", 190, 210), ("b", 290, 310), ("b", 890, 910)] for side in (0, 1)]
    return world(events, events, walks=walks)


def test_close_start_wins_and_missing_required_action_is_rejected():
    finder = fictional_finder(three_candidates())
    answer = finder.from_here(request(), tell(TRADE))
    assert len(answer.matches) == 2  # third candidate starts close, but wrong side took dragon
    close, far = answer.matches
    assert close.replay.game.id == far.replay.game.id == "b"
    assert close.first_action_second == 300 and far.first_action_second == 600
    assert close.starting_fit > far.starting_fit
    assert close.action_fit == far.action_fit == 1
    assert close.replay.start < close.decision_second <= close.first_action_second
    assert close.anchor_offset_s == close.first_action_second - close.decision_second <= 10
    assert close.duration_s == 60


def test_excluding_the_source_happens_before_the_candidate_cap():
    stories = three_candidates()
    results = stories.find(tell(TRADE), story_rank.Distances(stories.timeline, stories.states), 1, exclude_game="a")
    assert len(results) == 1 and results[0].game == "b"


def test_mirroring_preserves_roles_gold_objectives_and_lane_turrets():
    stories = world([event(300, "baron", "B")])
    finder = fictional_finder(stories)
    ranker = ContextRanker(finder.library, stories, tell(TRADE))
    row_a, row_b = 200, finder.library.offset("b") + 200
    original = np.linspace(0.1, 0.8, 20).reshape(10, 2)
    stories.timeline.uv[row_a] = original
    stories.timeline.uv[row_b, :5] = np.array(mirror_uv(*original[5:].T)).T
    stories.timeline.uv[row_b, 5:] = np.array(mirror_uv(*original[:5].T)).T
    stories.states.gold[row_a], stories.states.gold[row_b] = 1200, -1200
    stories.states.status[[row_a, row_b]] = 0
    stories.states.timer[[row_a, row_b]] = 0
    source, mirror = ranker.frame("a", 200, 0), ranker.frame("b", 200, 1)
    assert source.gold == mirror.gold
    assert {k: v[2] for k, v in source.towers.items()} == {k: v[2] for k, v in mirror.towers.items()}
    assert np.allclose(source.positions, mirror.positions, atol=0.001)
    assert ranker.compare(source, mirror)[0] == pytest.approx(1, abs=0.002)


def test_future_sightings_never_locate_a_missing_player_and_age_is_visible():
    stories = world()
    finder = fictional_finder(stories)
    ranker = ContextRanker(finder.library, stories, tell(TRADE))
    stories.timeline.state[195:201] = MISSING
    stories.timeline.state[201] = OBSERVED
    missing = ranker.frame("a", 200, 0)
    assert np.isinf(missing.age).all()
    assert ranker.compare(missing, missing) is None
    stories.timeline.state[198] = OBSERVED
    old = ranker.frame("a", 200, 0)
    assert (old.age == 2).all()
    result = ranker.compare(old, old)
    assert result[1] < 1 and "2s old" in result[2][0].detail
    with pytest.raises(ValueError, match="Too few"):
        stories.timeline.state[195:201] = MISSING
        finder.from_here(request(), tell(TRADE))


def test_missing_roles_reduce_fit_and_too_few_involved_roles_are_rejected():
    stories = world()
    finder = fictional_finder(stories)
    ranker = ContextRanker(finder.library, stories, tell(TRADE))
    complete = ranker.frame("a", 200, 0)
    partial = replace(complete, age=np.array([0] * 5 + [np.inf] * 5))
    assert ranker.compare(complete, partial)[0] < ranker.compare(complete, complete)[0]
    ranker.roles = {6, 7, 8}
    assert ranker.compare(complete, partial) is None


def test_anchor_cannot_move_past_the_configured_bound_and_stops_at_shared_end():
    finder = fictional_finder(three_candidates())
    answer = finder.from_here(SearchFromHereRequest(game_id="a", decision_second=995, text="trade"), tell(TRADE))
    assert answer.matches and all(m.duration_s == 4 for m in answer.matches)
    assert all(0 <= m.anchor_offset_s <= config.load()["search_from_here"]["anchor_back_s"] for m in answer.matches)


def test_plate_count_uses_recorded_events_with_the_right_side_even_without_positions():
    places = pl.DataFrame({"row": [300, 310], "kind": ["plate", "plate"], "side": [0, 0], "u": [None, None], "v": [None, None], "name": ["", ""]},
                          schema_overrides={"u": pl.Float64, "v": pl.Float64})
    stories = world(places=places)
    two = tell(step(taken=[took("plate", count=2)]))
    (hit,) = find(stories, two)
    assert hit.start == 300 and hit.end == 310 and hit.view == 0
    assert not find(stories, tell(step(taken=[took("plate", count=3)])))
    assert not find(stories, tell(step(taken=[took("plate", count=2), took("dragon", "them")])))


def test_endpoint_only_sends_sentence_to_provider_and_retains_raw_anchors(demo_games, monkeypatch, tmp_path):
    library = Library("demo")
    finder = Finder(library)
    def send(body, form, timeout):
        assert body["messages"] == [
            {"role": "system", "content": story_ask.CONTEXT_INSTRUCTIONS},
            {"role": "user", "content": "What if we took dragon?"},
        ]
        return tell(step(taken=[took("dragon")]))
    story_ask._read_context.cache_clear()
    monkeypatch.setattr(ask, "send", send)
    client = TestClient(create_app(library, finder, SceneStore(tmp_path)), base_url="http://127.0.0.1")
    response = client.post("/api/search-from-here", json={"game_id": "demo-game-0", "decision_second": 300,
        "text": "What if we took dragon?", "pin": {"u": .7, "v": .3}})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["decision_second"] == 300 and result["matches"]
    assert all(m["replay"]["game"]["id"] != "demo-game-0" for m in result["matches"])
    assert client.post("/api/search-from-here", json={"game_id": "missing", "decision_second": 0, "text": "x"}).status_code == 404
    assert client.post("/api/search-from-here", json={"game_id": "demo-game-0", "decision_second": 9999, "text": "x"}).status_code == 422
    assert client.post("/api/search-from-here", json={"game_id": "demo-game-0", "decision_second": -1, "text": "x"}).status_code == 422


def test_cross_patch_results_explain_changed_objective_schedule():
    stories = world()
    finder = fictional_finder(stories)
    ranker = ContextRanker(finder.library, stories, tell(TRADE))
    source = ranker.frame("a", 200, 0)
    cross_patch = replace(source, patch="15.9")
    compared = ranker.compare(source, cross_patch)
    assert "baron first spawn 1200s → 1500s" in compared[3][0]
    assert "plate rewards" in compared[3][0]
    assert compared[0] < ranker.compare(source, source)[0]


def test_no_results_and_partial_wording_stay_explicit():
    finder = fictional_finder(world())
    typed = tell(step(taken=[took("baron")]), ignored=["precise HP", "how much gold did they get?"])
    answer = finder.from_here(request(), typed)
    assert not answer.matches and "relax a requested action" in answer.message
    assert answer.ignored == typed.ignored


def test_death_or_respawn_invalidates_an_old_sighting():
    stories = world()
    finder = fictional_finder(stories)
    ranker = ContextRanker(finder.library, stories, tell(TRADE))
    stories.timeline.state[199:201, 0] = MISSING
    stories.alive[199, 0] = False
    assert np.isinf(ranker.frame("a", 200, 0).age[0])



def test_unspecified_team_searches_both_colors():
    stories = world(later=[event(300, "baron", "B"), event(600, "baron", "R")])
    finder = fictional_finder(stories)
    assert request().view is None
    answer = finder.from_here(request(), tell(step(taken=[took("baron")])))
    assert answer.view is None
    assert {m.replay.view for m in answer.matches} == {0, 1}


@pytest.mark.parametrize("side, view", [("blue", 0), ("red", 1)])
def test_named_team_limits_source_and_recorded_results(side, view):
    stories = world(later=[event(300, "baron", "B"), event(600, "baron", "R")])
    finder = fictional_finder(stories)
    typed = story_ask.ContextStory(**tell(step(taken=[took("baron")])).model_dump(), side=side)
    # Explicit language wins over a legacy client supplying the other perspective.
    answer = finder.from_here(request(view=1-view), typed)
    assert answer.view == view and answer.matches
    assert all(m.replay.view == m.source_view == view for m in answer.matches)


def test_either_team_can_select_the_red_source_for_a_blue_recorded_play():
    walks = [("a", 1, range(5), 190, 210, PIT), ("b", 0, range(5), 290, 310, mirror_uv(*PIT))]
    stories = world(later=[event(300, "baron", "B")], walks=walks)
    finder = fictional_finder(stories)
    (match,) = finder.from_here(request(), tell(step(taken=[took("baron")]))).matches
    assert match.source_view == 1 and match.replay.view == 0


def test_team_filter_is_applied_before_the_candidate_cap():
    stories = world(later=[event(300, "baron", "R"), event(600, "baron", "B")])
    typed = tell(step(taken=[took("baron")]))
    ranker = story_rank.Distances(stories.timeline, stories.states)
    (unfiltered,) = stories.find(typed, ranker, 1, exclude_game="a")
    assert unfiltered.view == 0
    (red,) = stories.find(typed, ranker, 1, exclude_game="a", view=1)
    assert red.view == 1 and red.start == 300
