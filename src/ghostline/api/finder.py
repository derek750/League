"""Search from a scene, with whichever searches this computer can run."""

import threading
from typing import Literal

import numpy as np
import torch

from ghostline import ask, config, gamestate
from ghostline.api.library import Library
from ghostline.api.scenes import to_sketch
from ghostline.api.schemas import Answer, Moment, SceneDraft
from ghostline.encoder import Learned, Mixed, embed_windows, read_model
from ghostline.plays import Play, Plays, describe, load_areas, load_tactics
from ghostline.search import Baseline, Index, device
from ghostline.tokens import Tokenizer
from ghostline.trials import versions
from ghostline.windows import MISSING, folder

Method = Literal["simple", "mixed"]


class Finder:
    def __init__(self, library: Library) -> None:
        self.library, self.index = library, Index(library.windows)
        self.searches = {"simple": Baseline(library.timeline, self.index)}
        data = folder(library.n, "windows")
        built = (data / "situations.npz").exists()  # older windows don't have it
        self.plays = Plays(gamestate.Situations.load(data), library.games, load_tactics(library.n), load_areas(library.n)) if built else None
        self._one_at_a_time = threading.Lock()  # searches share the graphics chip
        if learned := self._learned():
            self.searches["mixed"] = Mixed(self.searches["simple"], learned, config.load()["trials"]["mix_weight"])

    @property
    def methods(self) -> list[Method]:
        """Best first."""
        return [m for m in ("mixed", "simple") if m in self.searches]

    def find(self, scene: SceneDraft, method: Method, k: int) -> list[Moment]:
        sketch = to_sketch(scene)
        with self._one_at_a_time:
            hits = self.index.distinct(self.searches[method].costs(sketch), self.index.allowed(sketch), k)
        out = []
        for rank, h in enumerate(hits, 1):
            w = self.index.table.row(h.window, named=True)
            game = self.library.summary(w["game_id"])
            us, them = (game.red, game.blue) if h.view else (game.blue, game.red)
            out.append(Moment(
                rank=rank, game=game, view=h.view, start=w["start_s"], end=w["end_s"], us=us, them=them,
                contains=w["contains"], coverage=w["coverage"], score=h.score,
            ))  # fmt: skip
        return out

    def answer(self, sentence: str, k: int) -> Answer:
        """The plays a sentence describes. Only the sentence leaves this computer."""
        if self.plays is None:
            raise ValueError("Searching with a sentence needs the game states. Run `ghostline windows` again.")
        query = ask.read(sentence)
        found = self.plays.find(query)
        groups = [[p for p in found if p.sure is sure] for sure in (True, False)]
        matches, possible = ([self._moment(rank, p) for rank, p in enumerate(g[:k], 1)] for g in groups)
        return Answer(
            understood=describe(query), ignored=query.ignored, unchecked_games=self.plays.without_tactics(query),
            matches=matches, possible=possible, total_matches=len(groups[0]), total_possible=len(groups[1]),
        )  # fmt: skip

    def _moment(self, rank: int, p: Play) -> Moment:
        game, first = self.library.summary(p.game), self.library.offset(p.game)
        us, them = (game.red, game.blue) if p.view else (game.blue, game.red)
        lead = config.load()["ask"]["lead_s"]
        start, end = max(p.start - lead, 0), min(p.end + lead, game.duration_s)
        seen = self.library.timeline.state[first + start : first + end + 1] != MISSING
        return Moment(
            rank=rank, game=game, view=p.view, start=start, end=end, us=us, them=them,
            contains=[], coverage=float(seen.mean()), score=None, steps=p.steps,
        )  # fmt: skip

    def _learned(self) -> Learned | None:
        """The chosen encoder, if it has been trained here. Its vectors are kept on disk."""
        name = config.load()["trials"]["chosen"]
        # A sample of games may have its own model. Otherwise the one trained on every game will do.
        places = (folder(n, "trials") / name / "model.pt" for n in (self.library.n, None))
        weights = next((p for p in places if p.exists()), None)
        if weights is None:
            return None
        model = read_model(weights, versions()[name])
        windows = folder(self.library.n, "windows") / "windows.parquet"
        made_from = "-".join(str(f.stat().st_mtime_ns) for f in (weights, windows))
        kept = config.artifacts("viewer", "vectors") / f"{self.library.n or 'all'}.npz"
        if kept.exists():
            with np.load(kept) as saved:
                if str(saved["made_from"]) == made_from:
                    return Learned(model, torch.from_numpy(saved["vectors"]).to(device()))
        print("Preparing the encoder's vectors. This happens once per model.", flush=True)
        vectors = embed_windows(model, Tokenizer(self.library.timeline, device(), model.options), self.index.row)
        np.savez(kept, vectors=vectors.cpu().numpy(), made_from=made_from)
        return Learned(model, vectors)
