"""The page to check back-offs by eye, on made-up moments."""

import json

import numpy as np
import polars as pl
import pytest

from ghostline import config, gamestate, tactic_review
from ghostline.tactic_review import compare, interval, moment, sample, write_page
from ghostline.windows import MISSING, OBSERVED, Timeline

BARON = np.array(config.load()["approaches"]["baron_pit"])
KEY = pl.DataFrame({"id": ["m01", "m02", "m03", "m04"], "back_off": [True, True, True, False]})


def index(games=20, **columns):
    """Two moments in every game: a back-off, then another contest."""
    rows = [
        {"game_id": f"g{g}", "split": "validation", "place": "dragon", "side": 0, "phase_s": s, "row": g * 100 + s,
         "is_contest": 1, "pit_known": 5, "enemy_known": 5, "is_back_off": flag}
        for g in range(games) for s, flag in ((40, 1), (60, 0))
    ]  # fmt: skip
    return pl.DataFrame(rows).with_columns(**{k: pl.lit(v) for k, v in columns.items()})


def test_back_offs_are_mixed_with_other_contests_from_other_games():
    picks = sample(index(), 6, 3, seed=1)
    assert picks["back_off"].sum() == 6 and len(picks) == 9 == picks["game_id"].n_unique()
    assert picks["id"].to_list() == [f"m{i:02}" for i in range(1, 10)]
    assert picks["back_off"].to_list() != sorted(picks["back_off"], reverse=True)
    assert picks.equals(sample(index(), 6, 3, seed=1)) and not picks.equals(sample(index(), 6, 3, seed=2))


@pytest.mark.parametrize("columns", [{"split": "train"}, {"is_contest": 0}, {"pit_known": 2}, {"enemy_known": 2}, {"phase_s": 5}])
def test_only_validation_contests_that_can_be_judged(columns):
    with pytest.raises(SystemExit, match="No contests"):
        sample(index(**columns), 6, 3, seed=1)


def test_an_unknown_back_off_is_not_shown_as_one():
    picks = sample(index(is_back_off=-1), 6, 3, seed=1)
    assert len(picks) == 3 and not picks["back_off"].any()


def world():
    """Red is at Baron from second 0 to 40. Their second player dies at 25 and they take Baron at 28."""
    timeline = Timeline(np.zeros((41, 10, 2)) + BARON, np.full((41, 10), OBSERVED), np.ones((41, 10), bool))
    timeline.uv[:, 0] += [0.1, 0]
    timeline.alive[25:, 6] = False
    timeline.state[:, 9] = MISSING
    state = gamestate.Situations.empty(41)
    state.status[:28, 1] = gamestate.ALIVE
    state.timer[28:, 1] = 360
    state.taken[28:, gamestate.TAKEN.index("baron"), 1] = 1
    state.second[:] = np.arange(41)
    state.gold[:] = 2000
    state.gold[21:] = 9000
    state.towers[:] = [3, 1]  # each side's own, now down
    state.barons[:] = [0, 1]
    state.barons[8:, 0] = 1
    kill = gamestate.TAKEN.index("kill")
    state.taken[:, kill] = [700, 800]  # from the games before this one
    state.taken[5:, kill, 1] += 1
    acts = pl.DataFrame({"kind": ["kill", "kill", "ultimate", "ultimate"], "row": [5, 25, 24, 22], "slot": [0, 6, 2, 2]})
    pick = {"id": "m01", "place": "baron", "side": 1, "row": 20, "game_id": "secret", "back_off": True}
    return pick, timeline, state, acts, [f"C{i}" for i in range(10)]


def test_a_moment_starts_ten_seconds_early_and_puts_our_team_first():
    shown = moment(*world())
    assert len(shown["frames"]) == len(shown["dead"]) == len(shown["timer"]) == 21
    assert shown["frames"][0][0][:2] == [0, 0] and shown["frames"][0][5][:2] == [1535, 0]
    assert shown["frames"][0][4] is None and shown["dead"][0] == []  # not seen isn't dead
    assert shown["frames"][15][1] is None and shown["dead"][14] == [] and shown["dead"][15] == [1]
    assert shown["timer"][17] == 0 and shown["timer"][18] == 360
    assert shown["events"] == [(5, "Our jungle died"), (8, "We took Baron")]  # the death at 5 is before the clip
    assert shown["ultimates"] == [(2, "Enemy mid used their ultimate")]  # cast twice, told once
    assert shown["champions"] == ["C5", "C6", "C7", "C8", "C9", "C0", "C1", "C2", "C3", "C4"]


def test_the_state_is_ours_first_and_from_before_the_part_to_judge():
    state = moment(*world())["state"]
    assert state["clock"] == 20 and state["gold"] == -2000  # blue is ahead and we are red. 9,000 comes later
    assert state["towers"] == [3, 1] and state["barons"] == [1, 1] and state["kills"] == [1, 0]
    assert state["recent"] == [[1, "Baron", 12]]
    assert state["alive"] == [None, None] and state["monsters"][1] == ["baron", "alive", -1]


def test_showing_more_keeps_answers_already_saved(tmp_path):
    shown, keys = moment(*world()), []
    for change in ({}, {"state": shown["state"] | {"gold": 5}, "more": 1}, {"events": []}):
        write_page(tmp_path / "index.html", [shown | change])
        keys.append((tmp_path / "index.html").read_text(encoding="utf-8").split("key='back-off-")[1][:16])
    assert keys[0] == keys[1] != keys[2]


def test_the_page_works_offline_and_keeps_our_label_out(tmp_path):
    shown = moment(*world())
    assert not {"back_off", "game_id", "row", "side"} & set(shown)
    write_page(tmp_path / "index.html", [shown | {"events": [(0, "</script>")]}])
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "http:" not in html and "https:" not in html and "secret" not in html
    assert not any(f"@{name}@" in html for name in ("KEY", "BEFORE", "ROLES", "GROUND", "DATA"))
    (back,) = json.loads(html.split('id="moments">')[1].split("</script>")[0])
    assert back["frames"] == shown["frames"] and back["events"] == [[0, "</script>"]]


def test_scores_split_back_offs_from_the_rest():
    report = compare({"m01": "yes", "m02": "no", "m03": "unsure", "m04": "yes"}, KEY)
    assert report["back_offs"]["share_yes"] == 0.5 and report["back_offs"]["unsure"] == 1
    assert report["back_offs"]["disagree"] == ["m02"] and report["others"]["disagree"] == ["m04"]
    undecided = compare({"m01": "yes", "m02": "ongoing", "m03": "unsure"}, KEY)["back_offs"]
    assert undecided["ongoing"] == 1 and undecided["share_yes"] == 1 and undecided["disagree"] == []
    part = compare({"m03": "unsure"}, KEY)
    assert part["answered"] == 1 and part["back_offs"]["share_yes"] is None and part["others"]["range"] is None


@pytest.mark.parametrize("answers", [{}, [], {"m99": "yes"}, {"m01": "maybe"}])
def test_answers_from_elsewhere_are_refused(answers):
    with pytest.raises(ValueError):
        compare(answers, KEY)


def test_the_range_is_wide_with_few_answers():
    assert interval(20, 30) == pytest.approx((0.488, 0.808), abs=0.001)
    assert interval(3, 3)[1] == pytest.approx(1) and interval(3, 3)[0] < 0.5 and interval(0, 3)[0] == pytest.approx(0, abs=1e-9)


def test_a_changed_rule_never_replaces_a_review_in_progress(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "artifacts", lambda name: tmp_path / name)
    for name in ("tactics", "windows", "clean"):
        (tmp_path / name).mkdir()
    pick, timeline, state, acts, _ = world()
    row = {k: pick[k] for k in ("game_id", "place", "side", "row")}
    facts = {"split": "validation", "phase_s": 20, "is_contest": 1, "pit_known": 5, "enemy_known": 5}
    pl.DataFrame([row | facts | {"is_back_off": 1}]).write_parquet(tmp_path / "tactics" / "sequence.parquet")
    pl.DataFrame({"game_id": ["secret"], "offset": [0], "duration_s": [40]}).write_parquet(tmp_path / "windows" / "games.parquet")
    timeline.save(tmp_path / "windows")
    state.save(tmp_path / "windows")
    monkeypatch.setattr(tactic_review, "_events", lambda *_: acts)
    people = {"game_id": ["secret"] * 2, "side": ["blue", "red"], "role": ["top", "mid"], "champion": ["Blue top", "Red mid"]}
    pl.DataFrame(people).write_parquet(tmp_path / "clean" / "participants.parquet")
    tactic_review.pack(None)
    tactic_review.pack(None)  # the same moments, so the page can be written again
    html = (tmp_path / "tactic_review" / "index.html").read_text(encoding="utf-8")
    assert '"champions":[null,null,"Red mid",null,null,"Blue top",null,null,null,null]' in html
    (tmp_path / "answers.json").write_text('{"m01": "no"}')
    tactic_review.grade(None, tmp_path / "answers.json")
    assert "you disagreed with the rule on 1" in capsys.readouterr().out
    assert json.loads((tmp_path / "tactic_review" / "answers.json").read_text()) == {"m01": "no"}
    pl.DataFrame([row | facts | {"is_back_off": 0}]).write_parquet(tmp_path / "tactics" / "sequence.parquet")
    with pytest.raises(SystemExit, match="The tactics changed"):
        tactic_review.pack(None)
