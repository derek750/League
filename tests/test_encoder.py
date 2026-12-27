import math

import numpy as np
import pytest
import torch

from ghostline.encoder import Encoder, contrastive_loss, not_negatives
from ghostline.geometry import mirror_uv
from ghostline.tokens import NO_ROLE, Tokenizer, Tokens, from_sketch, to_sketches
from ghostline.windows import MISSING, OBSERVED, Timeline

CPU = torch.device("cpu")


def timeline(rows=200, every=2, seed=0):
    rng = np.random.default_rng(seed)
    state = np.full((rows, 10), MISSING, np.uint8)
    state[::every] = OBSERVED
    return Timeline(rng.uniform(0, 1, (rows, 10, 2)).astype(np.float16), state, np.ones((rows, 10), bool))


def one(x):
    return torch.tensor([x])


def test_padding_cannot_change_the_answer():
    torch.manual_seed(0)
    model, t = Encoder().eval(), Tokenizer(timeline(), CPU).windows(one(50), one(0))
    t.real[0, 30:] = False
    before = model(t, False)
    t.uv[0, 30:], t.role[0, 30:], t.time[0, 30:] = 0.123, 4, 29.0
    assert torch.allclose(before, model(t, False), atol=1e-6)


def test_order_of_observations_does_not_matter_and_output_is_a_unit_vector():
    torch.manual_seed(0)
    model, t = Encoder().eval(), Tokenizer(timeline(), CPU).windows(one(50), one(0))
    mix = torch.randperm(t.role.shape[1])
    shuffled = Tokens(*(getattr(t, f)[:, mix] for f in ("role", "team", "uv", "time", "life", "real")))
    z = model(t, False)
    assert torch.allclose(z, model(shuffled, False), atol=1e-5)
    assert z.norm().item() == pytest.approx(1, abs=1e-5) and z.shape == (1, 128)


def test_model_is_under_a_million_parameters():
    assert sum(p.numel() for p in Encoder().parameters()) < 1_000_000


def test_busy_and_quiet_windows_show_the_same_number_of_snapshots():
    counts = [int(Tokenizer(timeline(every=e), CPU).windows(one(50), one(0)).real.sum()) for e in (1, 2, 4)]
    assert counts == [60, 60, 60]


def test_window_tokens_never_leave_the_window_or_use_unseen_seconds():
    t = timeline(every=7)
    for row in range(40, 60):
        tokens = Tokenizer(t, CPU).windows(one(row), one(0))
        times = tokens.time[tokens.real]
        assert len(times) and times.min() >= 0 and times.max() <= 30
        assert all((row + int(s)) % 7 == 0 for s in times)


def test_the_red_view_is_the_mirrored_game_with_teams_swapped():
    t = timeline()
    red = Tokenizer(t, CPU).windows(one(50), one(1))
    assert red.team[0, :10].tolist() == [0] * 5 + [1] * 5
    second = 50 + int(red.time[0, 0])
    assert red.uv[0, 0].tolist() == pytest.approx(mirror_uv(*t.uv[second, 5].astype(float)), abs=1e-3)


def test_near_windows_of_one_game_are_never_negatives():
    skip = not_negatives(torch.tensor([1, 1, 1, 2]), torch.tensor([0, 59, 60, 0]))
    assert skip.tolist() == [[False, True, False, False], [True, False, True, False], [False, True, False, False], [False] * 4]


def test_loss_ignores_skipped_pairs():
    z = torch.nn.functional.normalize(torch.tensor([[1.0, 0], [1.0, 0], [0, 1.0]]), dim=1)
    skip = torch.zeros(3, 3, dtype=torch.bool)
    usable = torch.tensor([True, False, False])
    assert contrastive_loss(z, z, skip, usable).item() == pytest.approx(math.log(2), abs=1e-3)
    skip[0, 1] = True
    assert contrastive_loss(z, z, skip, usable).item() == pytest.approx(0, abs=1e-3)


def test_simulated_sketches_only_use_living_players_who_were_seen():
    t = timeline(every=1)
    t.state[:, :4] = MISSING
    t.alive[:, 4] = False  # leaves only the five red players
    rng = torch.Generator().manual_seed(0)
    for view in (0, 1):
        row = torch.full((200,), 100)
        tokens, plays, usable = Tokenizer(t, CPU).simulate(row, torch.full((200,), view), rng)
        assert usable.all()
        assert set(tokens.team[tokens.real].tolist()) == {1 - view}
        assert plays.min() >= 100 and plays.max() <= 130 and ((plays[:, 1] - plays[:, 0]) >= 10).all()
        assert set((tokens.real.sum(1) // 2).tolist()) == {2, 3, 4, 5}
        unlabelled = (tokens.role[:, 0] == NO_ROLE).float().mean().item()
        assert 0.3 < unlabelled < 0.7


def test_a_sketch_survives_the_trip_to_tokens_and_back():
    tok = Tokenizer(timeline(every=1), CPU)
    tokens, plays, _ = tok.simulate(torch.full((5,), 100), torch.zeros(5, dtype=torch.long), torch.Generator().manual_seed(1))
    for i, s in enumerate(to_sketches(tokens, plays)):
        again = from_sketch(s)
        assert torch.allclose(again.uv[0], tokens.uv[i][tokens.real[i]])
        assert again.role[0].tolist() == tokens.role[i][tokens.real[i]].tolist()


def test_training_never_draws_from_another_split():
    import polars as pl

    from ghostline.encoder import Batches
    from ghostline.search import Index

    split = ["train"] * 6 + ["test"] * 6
    windows = pl.DataFrame({
        "row": range(12), "start_s": range(12), "split": split,
        "game_id": [f"g{i // 3}" for i in range(12)], "contains": [[]] * 12,
    })  # fmt: skip
    index = Index(windows)
    drawn = Batches(index, (windows["split"] == "train").to_numpy(), CPU).draw(50, 8, torch.Generator().manual_seed(0))
    assert set(drawn.tolist()) == set(range(6))
    assert windows.group_by("game_id").agg(pl.col("split").n_unique())["split"].max() == 1
