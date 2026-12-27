"""Search from a scene."""

import threading

from ghostline.api.library import Library
from ghostline.api.scenes import to_sketch
from ghostline.api.schemas import Moment, SceneDraft
from ghostline.search import Baseline, Index


class Finder:
    def __init__(self, library: Library) -> None:
        self.library, self.index = library, Index(library.windows)
        self._search = Baseline(library.timeline, self.index)
        self._one_at_a_time = threading.Lock()  # searches share the graphics chip

    def find(self, scene: SceneDraft, k: int) -> list[Moment]:
        sketch = to_sketch(scene)
        with self._one_at_a_time:
            hits = self.index.distinct(self._search.costs(sketch), self.index.allowed(sketch), k)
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
