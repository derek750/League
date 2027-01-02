import json

import polars as pl
import pytest

from ghostline import art
from ghostline.api import library as library_module, rules
from ghostline.api.library import Library, UnknownGame, _countdowns, _hud
from ghostline.api.schemas import ClipEvent

GAME = "demo-game-0"
BLUE_BOT, RED_BOT = 3, 8  # slots when blue is us


@pytest.fixture
def library(demo_games, tmp_path, monkeypatch):
    monkeypatch.setattr(art, "folder", lambda: tmp_path)
    return Library("demo")


def test_games_are_newest_first_and_can_be_searched(library):
    assert [g.id for g in library.summaries()] == ["demo-game-1", "demo-game-0"]
    assert [g.id for g in library.summaries("demo blue 2026-04-01")] == [GAME]
    assert library.summaries("nobody") == []


def test_catalog_includes_both_lineups_in_replay_order(library):
    games = library.catalog()
    assert [g.id for g in games] == ["demo-game-1", GAME]
    for game in games:
        players = library.clip(game.id, 0, 1).players
        assert [(p.player, p.champion, p.role) for p in game.blue_picks + game.red_picks] == [
            (p.name, p.champion, p.role) for p in players
        ]


def test_patch_search_is_exact_across_match_and_riot_names(library):
    assert library.summaries("patch 26.4") == library.summaries("16.4") == library.summaries()
    library._rows[GAME]["patch"] = "16.14"
    assert [g.id for g in library.summaries("26.1")] == []
    assert [g.id for g in library.summaries("demo 26.14")] == [GAME]
    assert library.clip(GAME, 0, 30).timer_patch == "16.1"


def test_a_clip_covers_exactly_the_seconds_asked_for(library):
    clip = library.clip(GAME, 415, 445)
    assert (clip.start, clip.end) == (415, 445)
    assert {len(t.u) for t in clip.tracks} == {31}
    assert [(e.t, e.kind) for e in clip.events] == [(424, "kill"), (428, "kill"), (445, "tower")]


def test_an_unknown_position_is_never_filled_in(library):
    clip = library.clip(GAME, 170, 205)  # the demo games are blind from 180 to 194
    for track in clip.tracks:
        assert 0 in track.source
        for u, source, alive, joins in zip(track.u, track.source, track.alive, track.joins):
            assert (u is None) == (source == 0) == (alive is None)
            assert not (joins and source == 0)


def test_a_clip_says_how_far_a_player_can_walk_unseen(library):
    walk = library.clip(library.summaries()[0].id, end=10).walk
    assert 0.03 < walk.speed < 0.05 and 0.05 < walk.slack < 0.08 and walk.gap_s == 10


def test_no_line_joins_a_death_to_the_life_after_it(library):
    track = library.clip(GAME, 415, 470).tracks[RED_BOT]
    assert False in track.alive
    assert not any(j and False in (a, b) for j, a, b in zip(track.joins, track.alive, track.alive[1:]))


def test_a_track_says_when_its_player_respawned(library):
    tracks = library.clip(GAME, 415, 470).tracks  # their bot laner dies at 424 and is back 25 s later
    assert (tracks[RED_BOT].respawns, tracks[BLUE_BOT].respawns) == ([34], [])


def test_the_score_already_counts_what_happened_before_the_clip(library):
    before, first, *_ = library.clip(GAME, 420, 430).hud
    assert (before.t, before.us.kills, before.us.dragons) == (420, 0, ["dragon"])
    assert (first.t, first.us.kills, first.players[BLUE_BOT].kills, first.players[RED_BOT].deaths) == (424, 1, 1, 1)


def test_red_as_us_swaps_the_teams_and_mirrors_the_map(library):
    blue, red = library.clip(GAME, 415, 445), library.clip(GAME, 415, 445, view=1)
    assert (red.us.name, red.us.side, red.them.name) == ("Demo Red", "red", "Demo Blue")
    assert red.players[0].team == "us" and red.players[0].name == blue.players[5].name
    u, v = blue.tracks[BLUE_BOT].u[9], blue.tracks[BLUE_BOT].v[9]
    assert (red.tracks[8].u[9], red.tracks[8].v[9]) == pytest.approx((1 - v, 1 - u), abs=1e-3)
    assert (red.events[0].team, red.hud[-1].them.kills) == ("them", 2)


def test_a_destroyed_tower_stays_down_and_an_inhibitor_comes_back(library):
    down = {b.id: [(o.start, o.end) for o in b.down] for b in library.clip(GAME).buildings}
    assert down["red-tower-bot-outer"] == [(445, None)]
    assert down["red-inhibitor-mid"] == [(1400, 1700)]
    assert down["blue-tower-mid-outer"] == []


def test_countdowns_follow_the_rules_and_the_kills(library):
    found = {(c.kind, c.start, c.spawns) for c in library.clip(GAME).countdowns}
    assert {("dragon", 0, 300), ("dragon", 310, 610), ("baron", 0, 1200), ("baron", 1210, 1570), ("herald", 0, 900)} <= found


def test_a_scuttle_kill_starts_its_respawn_and_stays_out_of_the_feed():
    kill = {"type": "player-completed-slayRiftScuttlerTop", "kind": "scuttle", "clock_s": 220, "team_id": "1",
            "actor_id": None, "target_id": None, "assist_ids": [], "u": None, "v": None}  # fmt: skip
    event = library_module._event(kill, {"1": "us"}, {}, 0)
    assert event.detail == "top"
    (timer,) = library_module._scuttles([event], rules.for_patch("16.2"))
    assert (timer.kind, timer.start, timer.spawns) == ("top", 220, 370)


def test_camp_times_depend_on_the_patch():
    assert rules.for_patch("15.3")["camps"]["first"]["blue"] == 90
    assert rules.for_patch("16.2")["camps"]["first"]["blue"] == 55
    for patch, first, late, scuttle in [("25.1", 90, 102, 210), ("26.1", 55, 67, 175), ("26.17", 55, 67, 175)]:
        camps = rules.for_patch(patch)["camps"]
        assert camps["first"] == dict(blue=first, red=first, wolves=first, raptors=first, gromp=late, krugs=late, scuttle=scuttle)
        assert camps["again"] == dict(blue=300, red=300, wolves=135, raptors=135, gromp=135, krugs=135, scuttle=150)


def test_rules_depend_on_the_patch():
    assert rules.for_patch("15.3")["first"]["grub"] == 360
    assert rules.for_patch("25.10")["first"]["grub"] == 480
    assert rules.for_patch("26.2")["first"]["baron"] == rules.for_patch("16.2")["first"]["baron"] == 1200
    assert rules.for_patch("25.08")["first"]["atakhan"] == 1200
    assert rules.for_patch("25.9")["first"]["baron"] == 1500
    assert "atakhan" not in rules.for_patch("26.1")["first"]
    assert rules.for_patch("17.1") is None
    assert rules.for_patch("14.1") is None and rules.for_patch(None) is None


def test_an_unknown_game_is_an_error(library):
    with pytest.raises(UnknownGame):
        library.clip("nope")


def test_the_hud_follows_each_players_level_and_last_ultimate():
    def event(t, kind):
        return ClipEvent(t=t, kind=kind, team="us", actor=2, target=None, assists=[], detail=None, u=None, v=None)

    hud = _hud([event(90, "level"), event(100, "level"), event(400, "ultimate"), event(520, "ultimate")], 0, 600)
    assert [(h.t, h.players[2].level, h.players[2].ult_at) for h in hud] == [(0, 1, None), (90, 2, None), (100, 3, None), (400, 3, 400), (520, 3, 520)]
    assert hud[-1].players[0].level == 1


def test_players_carry_their_ultimates_base_cooldowns_once_art_is_fetched(demo_games):
    champion = Library("demo").clip(GAME, end=10).players[0].champion
    kept = art.folder() / "ults.json"
    kept.write_text(json.dumps({art.slug(champion): [120, 100, 80]}))
    try:
        players = Library("demo").clip(GAME, end=10).players
    finally:
        kept.unlink()
    assert players[0].ult_cooldowns == [120, 100, 80]
    assert players[1].ult_cooldowns == []


def test_a_clip_carries_gold_and_items_up_to_each_second(library):
    clip = library.clip(GAME, 415, 445)
    purse = clip.purses[BLUE_BOT]
    assert (purse.t, purse.earned) == ([410, 420, 430, 440], [2960, 3020, 3080, 3140])
    assert clip.bags == []  # recipes come from `ghostline art`, which the tests go without


def test_an_item_that_is_gone_leaves_the_bag(library):
    library.stats = {"16.4": {"champions": {}, "items": {"Boots": {"gold": 300, "stats": {}, "from": []}}}}
    library.items = library.items.clear().vstack(pl.DataFrame(
        [("s", 1, GAME, "demo-blue-bot", t, "id", "Boots", a, q) for t, a, q in ((10, "purchased", 1), (20, "sold", 0))],
        schema=library.items.schema, orient="row",
    ))  # fmt: skip
    assert [(b.t, b.items) for b in library.clip(GAME, 0, 30).bags[BLUE_BOT]] == [(10, ["Boots"]), (20, [])]


def test_tables_cleaned_before_gold_still_load(library):
    library.gold = library.items = None
    clip = library.clip(GAME, 0, 30)
    assert (clip.purses, clip.bags) == ([], [])

def test_herald_lifetime_is_available_even_after_the_kill_leaves_the_clip():
    rule = rules.for_patch("16.1")
    herald = ClipEvent(t=1005, kind="herald", team="us", actor=None, target=None, assists=[], detail=None, u=None, v=None)
    countdowns = _countdowns([herald], rule)
    assert next(c for c in countdowns if c.kind == "herald").ends == 1005
    assert next(c for c in _countdowns([], rule) if c.kind == "herald").ends == 1185
