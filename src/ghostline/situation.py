"""Which seconds of which games are in the situation a sketch asks for."""

import numpy as np

from ghostline import config
from ghostline.gamestate import MONSTERS, NO_GOLD, STATUS, TAKEN, UNKNOWN, UPCOMING, Situations
from ghostline.sketch import COUNTS, Sketch


def _side(who: str, view: int) -> int:
    """The timeline side that "us" or "them" is, when view 0 has blue as us."""
    return view if who == "us" else 1 - view


def _conditions(states: Situations, asked: dict, view: int):
    """Each condition as (values, known, low, high), one value per second."""
    for key, wanted in asked.items():
        if key in ("us", "them"):
            for name, (low, high) in wanted.items():
                if name == "gold_lead":  # kept as blue's lead
                    yield states.gold * (1 if _side(key, view) == 0 else -1), states.gold != NO_GOLD, low, high
                    continue
                if name == "alive_lead":
                    known = (states.alive != UNKNOWN).all(1)
                    side = _side(key, view)
                    yield states.alive[:, side] - states.alive[:, 1 - side], known, low, high
                    continue
                values = getattr(states, COUNTS[name])[:, _side(key, view)]
                yield values, values != UNKNOWN, low, high
        else:
            i = MONSTERS.index(key)
            status = states.status[:, i]
            if "status" in wanted:
                code = STATUS.index(wanted["status"])
                yield status, status != UNKNOWN, code, code
            if "spawn_in_s" in wanted:
                # A timer only ever means an upcoming monster. A live one doesn't match.
                timer = states.timer[:, i]
                yield timer, (timer != UNKNOWN) & (status == UPCOMING), *wanted["spawn_in_s"]


def fits(states: Situations, s: Sketch, view: int) -> np.ndarray:
    """True at every second where all of `state` holds. Unknown values never match."""
    keep = states.alive[:, 0] != UNKNOWN  # only real game seconds
    for values, known, low, high in _conditions(states, s.state, view):
        keep &= known & (values >= low) & (values <= high)
    return keep


def happened(states: Situations, s: Sketch, view: int, seconds: int) -> np.ndarray:
    """True where a play starting at this second, this long, has every outcome asked for.

    Something taken at the second the play starts is already part of the situation, so it
    doesn't count. Something taken at the last second does.
    """
    keep = np.ones(len(states.last), bool)
    if not s.outcomes:
        return keep
    start = np.arange(len(states.last))
    end = np.minimum(start + seconds, states.last)
    for kind, by in s.outcomes:
        count = states.taken[:, TAKEN.index(kind)]
        took = [count[end, side] > count[start, side] for side in (view, 1 - view)]  # us, them
        either = took[0] | took[1]
        keep &= {"us": took[0], "them": took[1], "either": either, "neither": ~either}[by]
    return keep


def closeness(states: Situations, s: Sketch, view: int) -> np.ndarray:
    """How near each second is to what `prefer` asks, from 0 to 1, averaged over its conditions.

    A count one away scores half, two away a third. A timer loses a point over
    timer_reach_s, and a gold lead over gold_reach.
    Unknown values count as no match.
    """
    settings = config.load()["prefer"]
    reaches = {"spawn_in_s": settings["timer_reach_s"], "gold_lead": settings["gold_reach"]}
    scores = []
    for key, wanted in s.prefer.items():
        for name in wanted:
            one = {key: {name: wanted[name]}}
            if name == "spawn_in_s":
                i = MONSTERS.index(key)
                status, timer = states.status[:, i], states.timer[:, i]
                known = (timer != UNKNOWN) & (status == UPCOMING)  # a live monster scores nothing
                values, low, high = timer, *wanted[name]
            else:
                ((values, known, low, high),) = _conditions(states, one, view)
            away = np.maximum(low - values.astype(np.float32), 0) + np.maximum(values.astype(np.float32) - high, 0)
            score = np.maximum(1 - away / reaches[name], 0) if name in reaches else 1 / (1 + away)
            scores.append(np.where(known, score, 0))
    return np.mean(scores, axis=0, dtype=np.float32)
