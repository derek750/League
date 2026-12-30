"""Frozen player embeddings for retrospective behaviour in search windows."""

from pathlib import Path

import numpy as np
import polars as pl
import torch

from ghostline import config, encoder, trials
from ghostline.tokens import Tokenizer
from ghostline.windows import Timeline, folder


def checkpoint_path(n: int | None) -> Path:
    return folder(n, "trials") / config.load()["trials"]["chosen"] / "model.pt"


def _check_windows(games: pl.DataFrame, rows: np.ndarray, length: int) -> None:
    """Each start and its final second must belong to the same game."""
    games = games.sort("offset")
    offsets = games["offset"].to_numpy().astype(np.int64)
    game = np.searchsorted(offsets, rows, side="right") - 1
    if (game < 0).any():
        raise ValueError("Window starts before the first game")
    last = offsets[game] + games["duration_s"].to_numpy()[game]
    if (rows > last - length).any():
        raise ValueError("Window crosses a game boundary")


@torch.inference_mode()
def encode(windows: Path, rows: np.ndarray, sides: np.ndarray, checkpoint: Path) -> np.ndarray:
    """Return [window, player, width] in role order, our five then their five.

    Rows are global start seconds from the search index. A zero vector means
    the encoder sampled no position for this player in the whole window.
    """
    rows, sides = np.asarray(rows), np.asarray(sides)
    if rows.ndim != 1 or rows.shape != sides.shape or not np.isin(sides, [0, 1]).all():
        raise ValueError("Expected one side (0 or 1) per window start")
    if rows.size and not np.issubdtype(rows.dtype, np.integer):
        raise ValueError("Expected whole-second window starts")
    options = trials.versions()[config.load()["trials"]["chosen"]]
    if not options["per_player"]:
        raise ValueError("Behaviour needs a per-player encoder")
    result = np.empty((len(rows), 10, options["width"]), dtype=np.float32)
    if not len(rows):
        return result
    games = pl.read_parquet(windows / "games.parquet", columns=["offset", "duration_s"])
    rows = rows.astype(np.int64)
    _check_windows(games, rows, config.load()["windows"]["length_s"])
    model = encoder.read_model(checkpoint, options)
    tok = Tokenizer(Timeline.load(windows), model.head.weight.device, options)
    # Use the search encoder's own sampling and mirroring. Its fallback for a
    # missing player is a summary of everyone else, so mask it before pooling.
    batch = options["batch_games"] * options["windows_per_game"]
    for i in range(0, len(rows), batch):
        cut = slice(i, i + batch)
        start = torch.as_tensor(rows[cut], device=tok.device, dtype=torch.long)
        view = torch.tensor(sides[cut], device=tok.device, dtype=torch.long)
        tokens = tok.windows(start, view)
        seen = tokens.real.reshape(len(start), -1, 10).any(1)
        z = model(tokens, is_sketch=False)
        result[cut] = z.masked_fill(~seen[..., None], 0).cpu().numpy()
    return result
