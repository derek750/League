"""Evidence for the tactic tree, read from one made-up game with a visit to each pit."""

import numpy as np
import polars as pl
import pytest

from ghostline import config, gamestate, tactics
from ghostline.geometry import ZONES, from_uv, lane_zone, lane_zones, to_uv
from ghostline.roles import ROLES
from ghostline.tactic_facts import AREAS, COMPONENTS, DEAD, UNSEEN, areas, load
from ghostline.windows import MISSING, OBSERVED, Timeline

LENGTH = 200
DRAGON, BARON = (np.array(config.load()["approaches"][k]) for k in ("pit", "baron_pit"))
FAR = np.array([0.1, 0.9])
BLUE_VISIT, RED_VISIT = range(50, 81), range(120, 141)  # at dragon and at Baron


def where(second, slot):
    """Four of blue visit dragon, then four of red visit Baron. The fifth of each is always far away."""
    if slot < 4 and second in BLUE_VISIT:
        return DRAGON
    if 5 <= slot < 9 and second in RED_VISIT:
        return BARON
    return FAR


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "artifacts", lambda name: tmp_path / name)
    clean, data = tmp_path / "clean", tmp_path / "windows"
    for path in (clean, data, tmp_path / "behaviour"):
        path.mkdir()
    pl.DataFrame({"game_id": ["g"], "split": ["train"], "offset": [0], "duration_s": [LENGTH - 1]}).write_parquet(data / "games.parquet")
    pl.DataFrame({
        "game_id": ["g"] * 10, "player_id": [f"p{i}" for i in range(10)],
        "side": ["blue"] * 5 + ["red"] * 5, "role": [*ROLES] * 2,
    }).write_parquet(clean / "participants.parquet")
    rows = [
        ("g", f"p{slot}", second, *map(float, where(second, slot)), True, 0 if (second in BLUE_VISIT) == (second in RED_VISIT) else 1)
        for slot in range(10) for second in range(LENGTH)
        if not (slot == 9 and second == 60)  # one of red isn't seen just then
    ]  # fmt: skip
    schema = ["game_id", "player_id", "clock_s", "u", "v", "alive", "segment"]
    pl.DataFrame(rows, schema=schema, orient="row").write_parquet(clean / "positions.parquet")
    events(clean, [])
    states = gamestate.Situations.empty(LENGTH)
    states.alive[:] = 5
    states.status[:, :2] = gamestate.ALIVE
    states.save(data)
    return tmp_path


def events(clean, rows):
    """Each is (second, kind, who died, who acted, (u, v) of a death)."""
    pl.DataFrame(
        [("g", second, kind, target, actor, *(spot if spot is not None else (None, None))) for second, kind, target, actor, spot in rows],
        schema={"game_id": pl.String, "clock_s": pl.Int64, "kind": pl.String, "target_id": pl.String, "actor_id": pl.String, "u": pl.Float64, "v": pl.Float64},
        orient="row",
    ).write_parquet(clean / "events.parquet")


def change(files, **values):
    states = gamestate.Situations.load(files / "windows")
    for name, (rows, value) in values.items():
        getattr(states, name)[rows] = value
    states.save(files / "windows")


def at(index, second, place="dragon"):
    (row,) = index.filter(phase_s=second, place=place).to_dicts()
    return row


def test_each_objective_has_its_own_phases(files):
    index, values = load(None)
    spans = index.group_by("place", "side", maintain_order=True).agg(first=pl.col("phase_s").min(), last=pl.col("phase_s").max())
    assert spans.rows() == [("dragon", 0, 50, 80), ("baron", 1, 120, 140)]
    assert len(index) == len(values["pit"]) == 12 and (index["end_s"] - index["phase_s"]).unique().to_list() == [10]
    assert (values["start_distance"][:, :4] < 10).all() and (values["start_distance"][:, 4] > 4500).all()


def test_the_phase_in_which_it_is_taken_counts_and_later_ones_do_not(files):
    taken = np.zeros((8, 2), int)
    taken[gamestate.TAKEN.index("dragon"), 0] = 1
    change(files, taken=(slice(63, None), taken), status=((slice(63, None), 0), gamestate.UPCOMING), timer=((slice(63, None), 0), 300))
    index, _ = load(None)
    assert index.filter(place="dragon")["phase_s"].to_list() == [50, 55, 60]
    assert [at(index, s)["took"] for s in (50, 55, 60)] == [False, True, True]


def test_before_it_spawns(files):
    change(files, status=((slice(0, 65), 0), gamestate.UPCOMING), timer=((slice(0, 65), 0), 30))
    index, _ = load(None)
    assert not at(index, 60)["up"] and at(index, 65)["up"]


def test_an_unseen_opponent_is_counted_as_unseen(files):
    index, _ = load(None)
    assert at(index, 55)["enemy_seen"] == 5
    # The gap is one second long, so the position between its neighbours is filled in.
    assert at(index, 60)["enemy_seen"] == 5
    people = pl.read_parquet(files / "clean" / "positions.parquet")
    people.filter(~((pl.col("player_id") == "p9") & pl.col("clock_s").is_between(55, 65))).write_parquet(files / "clean" / "positions.parquet")
    index, _ = load(None)
    assert at(index, 60)["enemy_seen"] == 4 and at(index, 60)["enemy_alive"] == 5


def test_deaths_near_the_pit_during_or_just_before(files):
    events(files / "clean", [
        (52, "kill", "p0", "p5", DRAGON), (53, "kill", "p6", "p1", DRAGON), (75, "kill", "p2", "p5", FAR),
    ])  # fmt: skip
    index, _ = load(None)
    # The death at 0:52 is up to 10 s before the phases that start by 1:02.
    assert [at(index, s)["own_deaths"] for s in (50, 60, 65, 75)] == [1, 1, 0, 0]
    assert [at(index, s)["enemy_deaths"] for s in (50, 60, 65)] == [1, 1, 0]
    # Only a death by 5 s into the phase can be why they left.
    assert [at(index, s)["early_deaths"] for s in (50, 60, 65)] == [1, 1, 0]
    events(files / "clean", [(58, "kill", "p0", "p5", DRAGON)])
    index, _ = load(None)
    assert at(index, 50)["own_deaths"] == 1 and at(index, 50)["early_deaths"] == 0
    events(files / "clean", [(130, "kill", "p5", "p0", BARON)])
    index, _ = load(None)
    assert at(index, 120, "baron")["own_deaths"] == 1 and at(index, 120, "baron")["enemy_deaths"] == 0
    assert index.filter(place="dragon")["own_deaths"].sum() == 0


def test_only_ultimates_used_there_count(files):
    events(files / "clean", [
        (55, "ultimate", "", "p0", None), (56, "ultimate", "", "p4", None), (57, "ultimate", "", "p5", None),
    ])  # fmt: skip
    index, _ = load(None)
    row = at(index, 50)
    assert (row["ultimates"], row["ultimates_unplaced"]) == (1, 0)  # p4 was far away and p5 is an opponent
    assert at(index, 55)["ultimates"] == 0  # used at the very second it starts, so in the phase before


def test_predictions_join_the_same_dragon_phase(files):
    index, _ = load(None)
    assert index["model_source"].unique().to_list() == ["absent"] and set(index["model_pit"]) == {-1}
    one = index.filter(place="dragon", phase_s=60).select("game_id", "side", "phase_s")
    for name, source, value in (("geometry", "geometry_multitask", 1), ("comparison", "combined_multitask", 2)):
        path = files / "behaviour" / name / "sequence.parquet"
        path.parent.mkdir()
        rows = one.with_columns(*[pl.lit(value).alias(f"{source}_{k}") for k in COMPONENTS])
        rows.write_parquet(path)
        joined, _ = load(None)
        assert joined["model_source"].unique().to_list() == [source]
        assert at(joined, 60)["model_pit"] == value and at(joined, 65)["model_pit"] == -1
        assert set(joined.filter(place="baron")["model_enemy"]) == {-1}
    pl.concat([rows, rows]).write_parquet(path)
    with pytest.raises(ValueError, match="Duplicate"):
        load(None)
    rows.with_columns(phase_s=pl.lit(3, dtype=pl.Int64)).write_parquet(path)
    with pytest.raises(ValueError, match="behaviour-trial"):
        load(None)


def test_the_whole_step_writes_what_search_reads(files, capsys):
    Timeline(np.full((LENGTH, 10, 2), 0.5), np.full((LENGTH, 10), OBSERVED), np.ones((LENGTH, 10), bool)).save(files / "windows")
    (files / "tactics").mkdir()
    tactics.run(None)
    table = pl.read_parquet(files / "tactics" / "sequence.parquet")
    assert at(table, 55)["is_setup"] == tactics.YES and at(table, 125, "baron")["is_setup"] == tactics.YES
    assert np.load(files / "tactics" / "areas.npy").shape == (LENGTH, 10)
    assert "12 team phases" in capsys.readouterr().out


def test_missing_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "artifacts", lambda name: tmp_path / name)
    with pytest.raises(SystemExit, match="ghostline windows"):
        load("demo")


def test_every_player_is_in_one_area():
    spots = [DRAGON, BARON, to_uv(1000, 8000), to_uv(7400, 7400), to_uv(13800, 6000), to_uv(6500, 3000), to_uv(500, 500), to_uv(14500, 14500)]
    uv = np.array([[*spots, DRAGON, DRAGON]], float)
    state, alive = np.full((1, 10), OBSERVED), np.ones((1, 10), bool)
    state[0, 8], alive[0, 9] = MISSING, False
    (codes,) = areas(Timeline(uv, state, alive))
    assert [AREAS[c] for c in codes[:8]] == list(AREAS)
    assert codes[8] == UNSEEN and codes[9] == DEAD


def test_zones_for_arrays_match_the_one_for_a_single_spot():
    x, y = (a.ravel() for a in np.meshgrid(np.linspace(-200, 15000, 60), np.linspace(-200, 15000, 60)))
    assert [ZONES[i] for i in lane_zones(x, y)] == [lane_zone(*xy) for xy in zip(x, y)]
    assert from_uv(*to_uv(100, 200)) == pytest.approx((100, 200))
