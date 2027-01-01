"""Search from a scene, with whichever searches this computer can run."""

import threading
from typing import Literal

import numpy as np
import torch

from ghostline import ask, config, damage, gamestate, story as st, story_ask, story_search
from ghostline.api.library import Library
from ghostline.api.scenes import to_sketch
from ghostline.api.schemas import Answer, Moment, ReadStep, SceneDraft, ScenePlayer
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

    @property
    def reads_sentences(self) -> bool:
        return self.plays is not None and config.setting(ask.KEY) is not None

    def version(self, method: Literal["simple", "mixed", "sentence"]) -> str:
        """Exactly what gives the results, to save next to a coach's mark."""
        settings = config.load()
        if method == "sentence":
            how = settings["ask"]["search"]
            return " | ".join([how, *([settings["story"]["rank_by"]] if how == "story" else []), settings["ask"]["model"]])
        return "simple" if method == "simple" else f"simple + {settings['trials']['mix_weight']} x {settings['trials']['chosen']}"

    def find(self, scene: SceneDraft, method: Method, k: int, *, other_games: bool = False, every_event: bool = False, same_sides: bool = False) -> list[Moment]:
        sketch = to_sketch(scene)
        allowed = self.index.allowed(sketch)
        if other_games and scene.origin:
            allowed &= (self.index.table["game_id"] != scene.origin.game_id).to_numpy()
        if every_event:
            allowed &= (self.index.table["contains"].list.set_intersection(sketch.contains).list.len() == len(set(sketch.contains))).to_numpy()
        with self._one_at_a_time:
            match = self.searches[method].match(sketch)
        if sketch.clock:  # the window starts in time, but the play inside it has to as well
            began = match.start - (self.index.row - self.index.start)
            allowed = allowed & (began >= sketch.clock[0]) & (began <= sketch.clock[1])
        if same_sides:  # costs have a row for blue as us, then one for red
            allowed = allowed & np.array([[True], [False]])
        hits = self.index.distinct(match.cost, allowed, k, match)
        out = []
        for rank, h in enumerate(hits, 1):
            w = self.index.table.row(h.window, named=True)
            game = self.library.summary(w["game_id"])
            us, them = (game.red, game.blue) if h.view else (game.blue, game.red)
            play = h.start - (w["row"] - w["start_s"])  # from a timeline row to the game's own clock
            out.append(Moment(
                rank=rank, game=game, view=h.view, start=w["start_s"], end=w["end_s"], us=us, them=them,
                play_start=play, play_end=min(play + h.seconds, game.duration_s),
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
            if self._stories is None:
                n, library = self.library.n, self.library
                stories = story_search.Stories(
                    library.timeline, self.plays.states, library.games, gamestate.living(folder(n, "clean"), library.games, len(library.timeline.state)),
                    story_search.load_places(n, library.games), damage.load(n),
                )
                self._stories = stories, story_search.ranker(n, stories)
            stories, ranker = self._stories
            found = stories.find(story, ranker, k)
        return Answer(
            understood=st.describe(story), steps=[_read(s) for s in story.steps], ignored=story.ignored,
            unchecked_games=0, matches=[self._moment(i, p, _starts(story, p)) for i, p in enumerate(found, 1)],
            possible=[], total_matches=len(found), total_possible=0,
        )  # fmt: skip

    def _moment(self, rank: int, p: Play | story_search.Found, starts: list[int] | None = None) -> Moment:
        game, first = self.library.summary(p.game), self.library.offset(p.game)
        us, them = (game.red, game.blue) if p.view else (game.blue, game.red)
        lead = config.load()["ask"]["lead_s"]
        start, end = max(p.start - lead, 0), min(p.end + lead, game.duration_s)
        seen = self.library.timeline.state[first + start : first + end + 1] != MISSING
        return Moment(
            rank=rank, game=game, view=p.view, start=start, end=end, play_start=p.start, play_end=min(p.end, game.duration_s), us=us, them=them,
            contains=[], coverage=float(seen.mean()), score=None, steps=p.steps, step_starts=starts or [],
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


def _starts(story: st.Story, found: story_search.Found) -> list[int]:
    """When each step starts. "Nobody took it" is searched as part of the step before, so it shares its start."""
    out, starts = [], iter(found.starts)
    for step in story.steps:
        out.append(out[-1] if st.only_nobody(step) else next(starts))
    return out


def _read(step: st.Step) -> ReadStep:
    """A step as the coach can check it: in words, and as the first way it was drawn."""
    must, better = st.wants(step)
    players = []
    for i, p in enumerate(step.drawings[0].players if step.drawings else []):
        every = step.seconds / max(len(p.path) - 1, 1)
        spots = [{"t": j * every, "u": q.u, "v": q.v} for j, q in enumerate(p.path)]
        players.append(ScenePlayer(id=str(i), team=p.who, role=p.role, path=spots))
    return ReadStep(says=step.says, must=must, better=better, seconds=step.seconds, players=players)
