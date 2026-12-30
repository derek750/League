"""Ranking with the encoder, and the vectors it keeps on disk. The encoder here is untrained."""

import json

import numpy as np
import pytest
import torch
from test_story import PIT, drawn, event, step, tell, took, world

from ghostline import config, story as st, story_rank
from ghostline.encoder import Encoder
from ghostline.search import device
from ghostline.story_rank import Embeddings, Vectors
from ghostline.trials import versions

NAME = config.load()["trials"]["chosen"]


@pytest.fixture
def stories(tmp_path, monkeypatch):
    """Two made-up games in which everyone wanders, and an encoder to read them with."""
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "load", lambda c=config.load(): c)
    save(tmp_path, seed=1)
    made = world([event(420, "dragon", "B")], [event(500, "dragon", "B")])
    steps = np.random.default_rng(5).normal(0, 0.01, made.timeline.uv.shape)
    made.timeline.uv[:] = np.clip(0.5 + np.cumsum(steps, 0), 0, 1)
    return made


def save(root, seed):
    torch.manual_seed(seed)
    weights = root / "artifacts" / "trials" / NAME / "model.pt"
    weights.parent.mkdir(parents=True, exist_ok=True)
    torch.save(Encoder(versions()[NAME]).state_dict(), weights)


def opened(stories):
    return Vectors(None, stories.timeline, stories.states)


def drawing(*spots, seconds=10):
    return st.sketches(st.Step.model_validate(drawn(PIT, seconds=seconds) | {
        "drawings": [{"players": [{"who": "us", "role": None, "path": [{"u": u, "v": v}]}]} for u, v in spots]}))  # fmt: skip


def test_only_the_windows_needed_are_embedded_and_they_are_kept(stories, monkeypatch):
    vectors = opened(stories)
    vectors.fill(np.array([3, 7]), 1)
    assert vectors.done.sum() == 2 and vectors.done[[3, 7], 1].all()
    kept, again = np.array(vectors.kept[[3, 7], 1]), opened(stories)
    monkeypatch.setattr(story_rank, "embed_rows", lambda *_: pytest.fail("embedded twice"))
    again.fill(np.array([3, 7]), 1)
    assert np.abs(kept).sum() > 0 and np.array_equal(again.kept[[3, 7], 1], kept)


def test_stopping_half_way_loses_nothing_and_marks_nothing_too_early(stories, monkeypatch):
    monkeypatch.setattr(story_rank, "BATCH", 4)
    vectors, embed, calls = opened(stories), story_rank.embed_rows, []

    def stop_at_the_second(*args):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return embed(*args)

    monkeypatch.setattr(story_rank, "embed_rows", stop_at_the_second)
    with pytest.raises(KeyboardInterrupt):
        vectors.fill(np.arange(10), 0)
    again = opened(stories)
    assert np.flatnonzero(again.done[:, 0]).tolist() == [0, 1, 2, 3]
    monkeypatch.setattr(story_rank, "embed_rows", embed)
    again.fill(np.arange(10), 0)
    assert again.done[:10, 0].all() and (np.abs(again.kept[:10, 0]).sum((1, 2)) > 0).all()


@pytest.mark.parametrize("change", ["model", "games"])
def test_vectors_of_another_model_or_other_games_are_thrown_away(stories, tmp_path, change):
    vectors = opened(stories)
    vectors.fill(np.arange(5), 0)
    del vectors  # Windows won't replace a file that is open
    if change == "model":
        save(tmp_path, seed=2)
    else:
        stories.timeline.uv[300] += 0.1
    assert not opened(stories).done.any()


def test_a_missing_encoder_is_an_error_that_says_what_to_do(stories, tmp_path):
    (tmp_path / "artifacts" / "trials" / NAME / "model.pt").unlink()
    with pytest.raises(ValueError, match="rank_by to distances"):
        opened(stories)


@torch.no_grad()
def test_the_best_drawing_counts_and_reading_together_changes_nothing(stories):
    ranker, rows = Embeddings(opened(stories), stories.states), np.arange(100, 900, 5)
    a, b = drawing(PIT), drawing((0.2, 0.8))
    likeness = lambda some: ranker._likeness([ranker._encode(s)[0] for s in some], rows, 0)  # noqa: E731
    assert np.array_equal(likeness([*a, *b]), np.maximum(likeness(a), likeness(b)))
    assert not np.array_equal(likeness(a), likeness(b))


@torch.no_grad()
def test_the_likeness_is_the_cosine_with_a_window_that_has_the_drawing_in_its_middle(stories):
    """Worked out the slow way for one window: each drawn player against their best match."""
    ranker = Embeddings(vectors := opened(stories), stories.states)
    query, start = ranker._encode(*drawing(PIT))
    assert start == 10  # 10 s in the middle of 30
    (one,) = ranker._likeness([query], np.array([400]), 1)
    window = torch.from_numpy(np.array(vectors.kept[vectors.place[400], 1])).float().to(device())
    (player,) = np.flatnonzero(query.drawn[0].cpu())
    allowed = np.flatnonzero(query.fits[0, player].cpu())
    assert allowed.tolist() == [0, 1, 2, 3, 4]  # one of ours, in any role
    assert one == pytest.approx(max(float(query.z[0, 0, player] @ window[p]) for p in allowed), abs=1e-5)


def test_no_whole_window_means_no_fit_and_never_a_crash(stories):
    ranker = Embeddings(opened(stories), stories.states)
    fit = ranker.fit(drawing(PIT), np.array([0, 5, 400, 995]), 0)
    assert fit[[0, 1, 3]].tolist() == [0, 0, 0] and np.isfinite(fit).all()
    assert len(ranker.fit(drawing(PIT), np.array([], int), 0)) == 0


def test_a_whole_search_ranked_by_the_encoder(stories):
    story = tell(drawn(PIT), step(taken=[took("dragon")]))
    found = stories.find(story, Embeddings(opened(stories), stories.states))
    assert {(f.game, f.view, f.end) for f in found} == {("a", 0, 420), ("b", 0, 500)}
    note = json.loads((config.artifacts("story") / "vectors.json").read_text())
    assert note["windows"] > 0
