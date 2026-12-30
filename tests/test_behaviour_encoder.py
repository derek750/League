import numpy as np
import polars as pl
import pytest
import torch

from ghostline import config, trials
from ghostline.behaviour_encoder import _check_windows, checkpoint_path, encode
from ghostline.encoder import Encoder
from ghostline.tokens import Tokenizer
from ghostline.windows import MISSING, OBSERVED, Timeline


def test_each_window_must_fit_in_one_game():
    games = pl.DataFrame({"offset": [51, 0], "duration_s": [50, 50]})
    _check_windows(games, np.array([71, 51, 0, 20]), 30)
    for row in [-1, 21, 50, 72]:
        with pytest.raises(ValueError):
            _check_windows(games, np.array([row]), 30)


def test_encode_matches_search_views_and_masks_players_without_observations(tmp_path, monkeypatch):
    options = trials.versions()[config.load()["trials"]["chosen"]]
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr("ghostline.encoder.device", lambda: torch.device("cpu"))
    model = Encoder(options).eval()
    checkpoint = checkpoint_path(20)
    checkpoint.parent.mkdir()
    torch.save(model.state_dict(), checkpoint)

    pl.DataFrame({"offset": [0], "duration_s": [50]}).write_parquet(tmp_path / "games.parquet")
    uv = np.random.default_rng(5).random((51, 10, 2), dtype=np.float32)
    state = np.full((51, 10), OBSERVED, np.uint8)
    state[:, 2] = MISSING
    state[10:41, 8] = MISSING
    state[30:41, 9] = MISSING
    timeline = Timeline(uv, state, np.ones((51, 10), bool))
    timeline.save(tmp_path)
    rows, sides = np.array([10, 10]), np.array([0, 1])
    z = encode(tmp_path, rows, sides, checkpoint)
    assert z.shape == (2, 10, options["width"])
    assert not z[0, [2, 8]].any() and not z[1, [7, 3]].any()
    tok = Tokenizer(timeline, torch.device("cpu"), options)
    expected = model(tok.windows(torch.from_numpy(rows), torch.from_numpy(sides)), False).detach().numpy()
    for i, missing in enumerate(([2, 8], [7, 3])):
        expected[i, missing] = 0
    np.testing.assert_allclose(z, expected, atol=1e-6)

    timeline.uv[41:] = 0
    timeline.state[41:] = MISSING
    timeline.save(tmp_path)
    np.testing.assert_array_equal(encode(tmp_path, rows, sides, checkpoint), z)
