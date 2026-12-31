"""Search from a scene, with whichever searches this computer can run."""

import threading
from typing import Literal

import numpy as np
import torch

from ghostline import ask, config, damage, gamestate, story as st, story_ask, story_search
from ghostline.api.context_search import ContextRanker
from ghostline.geometry import mirror_uv
from ghostline.api.library import Library
from ghostline.api.scenes import to_sketch
from ghostline.api.schemas import Answer, ContextMatch, Moment, SceneDraft, SearchFromHereAnswer, SearchFromHereRequest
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
        self._stories = None  # and how to rank them. Read when the first sentence needs them
        self._one_at_a_time = threading.Lock()  # searches share the graphics chip
        if learned := self._learned():
            self.searches["mixed"] = Mixed(self.searches["simple"], learned, config.load()["trials"]["mix_weight"])

    @property
    def methods(self) -> list[Method]:
        """Best first."""
        return [m for m in ("mixed", "simple") if m in self.searches]

    def find(self, scene: SceneDraft, method: Method, k: int, *, other_games: bool = False) -> list[Moment]:
        sketch = to_sketch(scene)
        allowed = self.index.allowed(sketch)
        if other_games and scene.origin:
            allowed &= (self.index.table["game_id"] != scene.origin.game_id).to_numpy()
        with self._one_at_a_time:
            hits = self.index.distinct(self.searches[method].costs(sketch), allowed, k)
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
        if config.load()["ask"]["search"] == "story":
            return self._follow(story_ask.read(sentence), k)
        query = ask.read(sentence)
        found = self.plays.find(query)
        groups = [[p for p in found if p.sure is sure] for sure in (True, False)]
        matches, possible = ([self._moment(rank, p) for rank, p in enumerate(g[:k], 1)] for g in groups)
        return Answer(
            understood=describe(query), ignored=query.ignored, unchecked_games=self.plays.without_tactics(query),
            matches=matches, possible=possible, total_matches=len(groups[0]), total_possible=len(groups[1]),
        )  # fmt: skip

    def _follow(self, story: st.Story, k: int) -> Answer:
        """The plays that fit a story best. There is no second group: what can't be seen only lowers the fit."""
        with self._one_at_a_time:
            stories, ranker = self._story_index()
            found = stories.find(story, ranker, k)
        return Answer(
            understood=st.describe(story), ignored=story.ignored, unchecked_games=0, matches=[self._moment(i, p) for i, p in enumerate(found, 1)],
            possible=[], total_matches=len(found), total_possible=0,
        )  # fmt: skip

    def _story_index(self):
        """Called while holding the search lock."""
        if self.plays is None:
            raise ValueError("Searching needs game states. Run `ghostline windows` again.")
        if self._stories is None:
            n, library = self.library.n, self.library
            stories = story_search.Stories(
                library.timeline, self.plays.states, library.games,
                gamestate.living(folder(n, "clean"), library.games, len(library.timeline.state)),
                story_search.load_places(n, library.games), damage.load(n),
            )
            self._stories = stories, story_search.ranker(n, stories)
        return self._stories

    def from_here(self, request: SearchFromHereRequest, story: st.Story | None = None) -> SearchFromHereAnswer:
        """Only the current sentence reaches the parser. All contextual ranking stays local."""
        game = self.library.summary(request.game_id)
        if request.decision_second > game.duration_s:
            raise ValueError("The decision is past the end of the source replay.")
        settings = config.load()["search_from_here"]
        # Freeze/validate the source before the provider call, without exposing it to the provider.
        with self._one_at_a_time:
            stories, ranker = self._story_index()
            source_ranker = ContextRanker(self.library, stories, st.Story(steps=[], from_minute=None, to_minute=None, ignored=[]))
            # Freeze both source teams before reading the sentence. No replay data reaches the parser.
            sources = {view: source_ranker.frame(request.game_id, request.decision_second, view) for view in (0, 1)}
        if np.isfinite(sources[0].age).sum() < settings["minimum_roles"]:
            raise ValueError("Too few recent observed positions here. Choose a nearby decision frame.")
        story = story if story is not None else story_ask.read_context(request.text)
        named_side = getattr(story, "side", None)
        view = {"blue": 0, "red": 1}.get(named_side, request.view)
        source_views = (0, 1) if view is None else (view,)
        contexts = {}
        for source_view in source_views:
            pin = None if request.pin is None else (request.pin.u, request.pin.v)
            if pin is not None and source_view:
                pin = mirror_uv(*pin)
            contexts[source_view] = ContextRanker(self.library, stories, story, pin)
        with self._one_at_a_time:
            found = stories.find(story, ranker, settings["candidates"], exclude_game=request.game_id, view=view)
        matches = []
        for p in found:
            action = 1.0 if p.score is None else p.score
            if action < settings["minimum_action_fit"]:
                continue
            best = None
            # Preserve the raw story start separately from padded replay bounds.
            for anchor in range(max(0, p.start - settings["anchor_back_s"]), p.start + 1):
                for source_view, context in contexts.items():
                    compared = context.compare(sources[source_view], context.frame(p.game, anchor, p.view))
                    if compared is not None and (best is None or compared[0] > best[2][0]):
                        best = anchor, source_view, compared
            if best is None:
                continue
            anchor, source_view, (fit, coverage, facts, differences) = best
            moment = self._moment(0, p)
            duration = min(request.after_s, game.duration_s - request.decision_second, moment.game.duration_s - anchor)
            moment.start = max(0, anchor - request.lead_s)
            moment.end = anchor + duration
            matches.append(ContextMatch(
                source_view=source_view, replay=moment, decision_second=anchor, first_action_second=p.start,
                anchor_offset_s=p.start - anchor, duration_s=duration,
                starting_fit=fit, action_fit=action, coverage=coverage, facts=facts, differences=differences,
            ))
        matches.sort(key=lambda m: (-m.starting_fit, -m.action_fit, -m.coverage))
        matches = matches[:request.k]
        for i, match in enumerate(matches, 1):
            match.replay.rank = i
        return SearchFromHereAnswer(
            game_id=request.game_id, decision_second=request.decision_second, view=view,
            understood=st.describe(story), ignored=story.ignored, matches=matches,
            message=None if matches else "No other replay satisfies this play with enough observed starting context. Try another frame or relax a requested action.",
        )

    def _moment(self, rank: int, p: Play | story_search.Found) -> Moment:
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
