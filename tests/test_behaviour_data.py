import numpy as np
import polars as pl

from ghostline import config, gamestate
from ghostline.behaviour_data import labels, select_windows, stability
from ghostline.windows import Timeline


def test_majority_and_independent_tactic_votes():
    end = np.array([
        [2200]*5, [4000]*5, [4000]*5, [2100, 2100, 4100, 4100, 2200], [4000]*5, [4000]*5
    ])
    pit = 2000. - end
    pit[-1, 2:] = np.nan
    result = labels(dict(
        start_distance=np.full_like(end, 2000), end_distance=end, involved=np.ones_like(end, bool),
        pit=pit, enemy=np.repeat([[0], [800], [-900], [0], [np.nan], [1000]], 5, axis=1),
        cohesion=np.zeros_like(end),
    ), config.load()["behaviour"])
    assert result["tactic"].tolist() == [0, 1, 2, 3, -1, -1]
    assert result["pit"].tolist() == [1, 0, 0, 1, 0, -1]
    assert result["enemy"].tolist() == [1, 2, 0, 1, -1, 2]


def test_interval_can_capture_exit_but_never_post_take():
    settings = config.load()["behaviour"]
    state = gamestate.Situations.empty(40)
    state.status[:31, 0] = gamestate.ALIVE
    state.status[31:, 0] = gamestate.GONE
    near = np.zeros((40, 10, 2))
    near[:12, 5:] = config.load()["approaches"]["pit"]
    t = Timeline(near, np.ones((40, 10)), np.ones((40, 10), bool))
    games = pl.DataFrame(dict(game_id=["g"], offset=[0], duration_s=[39], split=["train"]))
    catalog = pl.DataFrame(dict(
        window=[12, 13, 14], game_id=["g"]*3, start_s=[0, 5, 1], end_s=[30, 35, 31],
        row=[0, 5, 1], split=["train"]*3, ended_by=[None, None, "kill"],
    ))
    count, index = select_windows(games, catalog, t, state, settings)
    assert count == 1
    assert index.select("window", "side", "start_s").rows() == [(12, 1, 0)]
    assert index["visits"].to_numpy().tolist() == [[0, 0, -1]]


def test_hiding_reports_lost_separately():
    summary = stability(np.array([0, 0, 0, -1]), np.array([0, -1, 1, 0]), ["hold", "turn"])
    assert summary["hold"] == {"total": 3, "changed": 1, "lost": 1}
