import polars as pl

from ghostline.gamestate import Situations
from ghostline.windows import folder


def test_demo_games_go_through_the_normal_windows_step(demo_games):
    games = pl.read_parquet(folder("demo", "windows") / "games.parquet")
    windows = pl.read_parquet(folder("demo", "windows") / "windows.parquet")
    assert games["game_id"].to_list() == ["demo-game-0", "demo-game-1"]
    assert {"kill", "dragon", "baron", "tower"} <= set(windows["ended_by"].drop_nulls())


def test_demo_games_have_gaps_like_the_real_ones(demo_games):
    coverage = pl.read_parquet(folder("demo", "windows") / "windows.parquet")["coverage"]
    assert coverage.min() < 0.8 < coverage.max()


def test_demo_buildings_count_against_the_side_that_lost_them(demo_games):
    out = folder("demo", "windows")
    game = pl.read_parquet(out / "games.parquet").row(0, named=True)
    end = Situations.load(out).read(game["offset"] + game["duration_s"])
    assert (end["towers"], end["inhibitors"]) == ([0, 2], [0, 1])  # blue took two towers and an inhibitor
