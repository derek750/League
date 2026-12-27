import polars as pl
import pytest

from ghostline import config, demo
from ghostline.windows import folder


@pytest.fixture(scope="module", autouse=True)
def elsewhere(tmp_path_factory):
    """Keep the test's files out of the real artifacts folder."""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(config, "ROOT", _root(tmp_path_factory.mktemp("demo")))
        demo.run(games=2)
        yield


def _root(path):
    (path / "config.toml").write_text((config.ROOT / "config.toml").read_text())
    return path


def test_demo_games_go_through_the_normal_windows_step():
    games = pl.read_parquet(folder("demo", "windows") / "games.parquet")
    windows = pl.read_parquet(folder("demo", "windows") / "windows.parquet")
    assert games["game_id"].to_list() == ["demo-game-0", "demo-game-1"]
    assert {"kill", "dragon", "baron", "tower"} <= set(windows["ended_by"].drop_nulls())


def test_demo_games_have_gaps_like_the_real_ones():
    coverage = pl.read_parquet(folder("demo", "windows") / "windows.parquet")["coverage"]
    assert coverage.min() < 0.8 < coverage.max()
