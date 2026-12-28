import math
from dataclasses import fields

import numpy as np
import polars as pl
import pytest
import torch

from ghostline import config, teacher
from ghostline.encoder import Batches, Encoder, Pool, contrastive_loss, encode_sketches, match, not_negatives, wrong_length
from ghostline.geometry import mirror_uv
from ghostline.search import Baseline, Index
from ghostline.sketch import parse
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
    shuffled = Tokens(*(getattr(t, f.name)[:, mix] for f in fields(t)))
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
    assert contrastive_loss(z @ z.T * 20, skip, usable).item() == pytest.approx(math.log(2), abs=1e-3)
    skip[0, 1] = True
    assert contrastive_loss(z @ z.T * 20, skip, usable).item() == pytest.approx(0, abs=1e-3)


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
    split = ["train"] * 6 + ["test"] * 6
    windows = pl.DataFrame({
        "row": range(12), "start_s": range(12), "split": split,
        "game_id": [f"g{i // 3}" for i in range(12)], "contains": [[]] * 12,
    })  # fmt: skip
    index = Index(windows)
    drawn = Batches(index, (windows["split"] == "train").to_numpy(), CPU).draw(50, 8, torch.Generator().manual_seed(0))
    assert set(drawn.tolist()) == set(range(6))
    assert windows.group_by("game_id").agg(pl.col("split").n_unique())["split"].max() == 1


# The techniques in docs/encoder_trials.md.

EVERYTHING = {"all_known": True, "starts_s": [0, 5, 10, 15, 20], "movement": True, "per_player": True}


def options(**changes):
    return config.load()["encoder"] | changes


def test_every_known_second_is_read_and_unknown_ones_change_nothing():
    torch.manual_seed(0)
    o = options(**EVERYTHING)
    t = timeline(every=3)
    model, tok = Encoder(o).eval(), Tokenizer(t, CPU, o)
    tokens = tok.windows(one(48), one(0))
    assert int(tokens.real.sum()) == 11 * 10
    before = model(tokens, False)
    assert before.shape == (1, 10, 128)
    tokens.uv[~tokens.real] = 0.7
    assert torch.allclose(before, model(tokens, False), atol=1e-6)


def test_movement_points_where_the_player_goes():
    s = parse({"seconds": 10, "us": [{"path": [[0.2, 0.5], [0.4, 0.5]]}, {"path": [[0.3, 0.3]]}]})
    move = from_sketch(s).move[0]
    assert move[0].tolist() == pytest.approx([0.6, 0, 0, 0]) and move[1].tolist() == pytest.approx([0, 0, 0.6, 0])
    assert move[2:].abs().max() == 0


def test_drawn_players_only_match_their_own_team_and_role():
    torch.manual_seed(0)
    model = Encoder(options(**EVERYTHING)).eval()
    s = parse({"seconds": 10, "us": [{"role": "jungle", "path": [[0.2, 0.5], [0.4, 0.5]]}], "them": [{"path": [[0.3, 0.3]]}]})
    q = encode_sketches(model, from_sketch(s), torch.tensor([s.seconds]))
    assert q.fits[0, 0].nonzero()[:, 0].tolist() == [1] and q.fits[0, 1].nonzero()[:, 0].tolist() == [5, 6, 7, 8, 9]
    window = torch.nn.functional.normalize(torch.randn(1, 10, 128), dim=-1)
    window[0, 1] = q.z[0, 2, 0]  # our jungler is a perfect match at the third start
    window[0, 7] = q.z[0, 2, 1]
    assert match(q, window).item() == pytest.approx(1, abs=1e-5)


def test_plays_never_start_so_late_that_they_leave_the_window():
    model = Encoder(options(starts_s=[0, 5, 10, 15, 20])).eval()
    s = parse({"seconds": 10, "us": [{"path": [[0.2, 0.5], [0.4, 0.5]]}]})
    assert encode_sketches(model, from_sketch(s), torch.tensor([17.0])).starts[0].tolist() == [True] * 3 + [False] * 2
    assert encode_sketches(model, from_sketch(s), torch.tensor([45.0])).starts[0].tolist() == [True] + [False] * 4


def test_the_teacher_agrees_with_the_simple_search(monkeypatch):
    monkeypatch.setattr("ghostline.search.device", lambda: CPU)
    t = timeline(rows=300, every=3)
    t.alive[100:140, 2] = False
    rng, tok = torch.Generator().manual_seed(0), Tokenizer(t, CPU)
    row, views = torch.randint(30, 220, (40,), generator=rng), torch.randint(2, (40,), generator=rng)
    sketch, plays, usable = tok.simulate(row, views, rng)
    seconds = plays[:, 1] - plays[:, 0]
    fast = teacher.costs(tok, sketch, seconds, row, views, every=1)
    windows = pl.DataFrame({"row": row.numpy(), "start_s": row.numpy(), "game_id": ["g"] * 40, "contains": [[]] * 40})
    exact = Baseline(t, Index(windows))
    exact.s = exact.s | {"speeds": [1.0]}
    checked = 0
    for i, s in enumerate(to_sketches(sketch, plays)):
        if usable[i] and s.players[0].role is not None and s.seconds <= 25:
            assert fast[i].tolist() == pytest.approx(exact.costs(s)[views, range(40)].tolist(), abs=2e-3)
            checked += 1
    assert checked >= 5


def test_near_misses_are_ranked_high_and_never_the_same_moment():
    o = options(pool=64, near_miss_top=3)
    row = np.arange(64) + 20
    windows = pl.DataFrame({"row": row, "start_s": row, "game_id": [f"g{i // 8}" for i in range(64)], "contains": [[]] * 64})
    rng, tok = torch.Generator().manual_seed(0), Tokenizer(timeline(), CPU, o)
    batches = Batches(Index(windows), np.ones(64, bool), CPU)
    model = Encoder(o).eval()
    pool = Pool(model, tok, batches, rng)
    w = batches.draw(8, 1, rng)
    sketch, plays, _ = tok.simulate(batches.row[w], torch.zeros(8, dtype=torch.long), rng)
    wrong, views = pool.near_misses(encode_sketches(model, sketch, plays[:, 1] - plays[:, 0]), w, rng)
    assert len(wrong) == len(views) == 8 and (batches.game[wrong] != batches.game[w]).all()


def test_a_wrong_length_changes_the_timing_but_not_the_places():
    s = parse({"seconds": 20, "us": [{"path": [[0.2, 0.5], [0.4, 0.5]]}]})
    t, seconds = from_sketch(s), torch.tensor([20.0])
    lengths = set()
    for seed in range(20):
        wrong, new = wrong_length(t, seconds, 2.0, torch.Generator().manual_seed(seed))
        factor = new.item() / 20
        assert 0.5 <= factor <= 1.5 and torch.equal(wrong.uv, t.uv)
        assert wrong.time[0].tolist() == pytest.approx([0, new.item()])
        assert wrong.move[0, 0, 0].item() == pytest.approx(0.3 / factor)
        lengths.add(round(factor, 3))
    assert len(lengths) > 10
