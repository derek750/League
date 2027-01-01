"""The form a coach's sentence is turned into: what happened, in order, and what it looked like.

It has no tactic names. "Contested" or "backed off" is drawn, like a coach's sketch, and only
moves results up or down. Recorded facts, such as who took dragon, have to be right.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ghostline import sketch as sk
from ghostline.plays import TAKES as ANY_TAKES, PLAYER, Condition, _asked, _situation

TAKES = ANY_TAKES | {"elder": "took Elder dragon"}
SHORTEST, LONGEST = 5, 30  # seconds one drawing may last. The encoder reads 30 s at a time
# Places in the frame of every drawing, with us starting bottom left. Hand-written, not from the data.
PLACES = {
    "our base": (0.06, 0.06), "their base": (0.94, 0.94), "middle of mid lane": (0.50, 0.50),
    "our outer mid tower": (0.40, 0.43), "their outer mid tower": (0.60, 0.57),
    "our outer top tower": (0.08, 0.70), "their outer top tower": (0.30, 0.92), "corner of top lane": (0.09, 0.91),
    "our outer bot tower": (0.70, 0.08), "their outer bot tower": (0.92, 0.31), "corner of bot lane": (0.91, 0.09),
    "dragon pit": (0.66, 0.30), "our side of dragon": (0.59, 0.26), "their side of dragon": (0.71, 0.36),
    "Baron and Herald pit": (0.34, 0.70), "our side of Baron": (0.33, 0.61), "their side of Baron": (0.41, 0.74),
    "river between mid and dragon": (0.57, 0.40), "river between dragon and bot": (0.78, 0.21),
    "river between mid and Baron": (0.43, 0.59), "river between Baron and top": (0.21, 0.80),
    "our bot-side jungle": (0.50, 0.22), "our top-side jungle": (0.24, 0.50),
    "their bot-side jungle": (0.78, 0.50), "their top-side jungle": (0.50, 0.77),
}  # fmt: skip
PITS = ("dragon pit", "Baron and Herald pit")
MOST = 6  # steps, and versions of a drawing. More only makes a search slower


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(_Strict):
    u: float = Field(description="0 is our left edge of the map, 1 the right")
    v: float = Field(description="0 is the bottom edge, 1 the top")


class Player(_Strict):
    who: Literal["us", "them"]
    role: Literal["top", "jungle", "mid", "bot", "support"] | None = Field(description="Null unless the coach says who")
    path: list[Point] = Field(description="Where they walk, evenly in time. One point means standing still")


class Drawing(_Strict):
    """One way this step could look. Only the players that matter."""

    players: list[Player]


class Take(_Strict):
    """Something taken, destroyed or killed."""

    kind: Literal["dragon", "elder", "baron", "herald", "grub", "atakhan", "tower", "inhibitor", "kill"]
    by: Literal["us", "them", "either", "neither"] = Field(description="Who took it or got the kill. neither means nobody did")
    count: int = Field(description="At least this many")
    near: Point | None = Field(description="Where, for a kill, tower or inhibitor, if the coach says. Closer ranks higher")
    needed: bool = Field(description="True if a play without it is wrong. False if it only makes a play fit better")


class Fighting(_Strict):
    """How much the teams hurt each other near a place during the step. It only ranks: nothing is called a fight or not."""

    near: Point
    amount: Literal["a lot", "little"]


class Crowd(_Strict):
    """How many living players of a team are somewhere through the step. The closer to the number, the better it fits."""

    who: Literal["us", "them"]
    role: Literal["top", "jungle", "mid", "bot", "support"] | None = Field(description="Count only this player. Null for the whole team")
    where: Literal["alive", "together", "near"] = Field(description="alive is the fewest alive at once, together is the largest group, wherever it is")
    near: Point | None = Field(description="The place, only for near. Otherwise null")
    number: int = Field(description="0 to 5")


class Timer(_Strict):
    """How long until a monster is on the map when the step starts."""

    monster: Literal["dragon", "baron", "herald"]
    low: int = Field(description="Fewest seconds. 0 includes a monster that is already up")
    high: int = Field(description="Most seconds. 0 means it must be up")


class Step(_Strict):
    """One part of the play."""

    says: str = Field(description="This step in a few plain words, for the coach to check")
    seconds: int = Field(description="How long the drawings last, 5 to 30")
    drawings: list[Drawing] = Field(description="Different ways the same step could look. The best match counts")
    taken: list[Take] = Field(description="During the drawings. Without drawings, these are the step, in any order")
    fighting: list[Fighting] = Field(description="Only what the coach says or means about fighting. Empty if nothing")
    state: list[Condition] = Field(description="What must be true when this step starts")
    timers: list[Timer]
    crowd: list[Crowd] = Field(description="How many are alive, and how many are where. It only ranks")


class Story(_Strict):
    steps: list[Step] = Field(description="In order. Each may come a while after the one before")
    from_minute: int | None = Field(description="Earliest game minute the play may start, or null")
    to_minute: int | None = Field(description="Latest game minute the play may start, or null")
    ignored: list[str] = Field(description="Parts of the sentence that no other field can hold, in the coach's words")


def sketches(step: Step) -> list[sk.Sketch]:
    """The drawings, as the sketches both searches already read."""
    out = []
    for drawing in step.drawings:
        sides = {
            who: [{"role": p.role, "path": [[q.u, q.v] for q in p.path]} for p in drawing.players if p.who == who]
            for who in ("us", "them")
        }
        out.append(sk.parse({"name": step.says, "seconds": step.seconds} | sides))
    return out


def tidy(story: Story) -> list[Step]:
    """The steps, checked."""
    if not story.steps:
        raise ValueError("Nothing in that can be searched. Try who moved where, what was taken, or the state of the game.")
    if len(story.steps) > MOST:
        raise ValueError(f"A play can have at most {MOST} steps")
    for step in story.steps:
        if not (step.drawings or step.taken or step.fighting or step.state or step.timers or step.crowd):
            raise ValueError("One step of the play is empty")
        if step.drawings and not SHORTEST <= step.seconds <= LONGEST:
            raise ValueError(f"A drawing lasts {SHORTEST} to {LONGEST} seconds. Use another step for a longer play.")
        if len(step.drawings) > MOST:
            raise ValueError(f"A step can have at most {MOST} drawings")
        if any(not d.players or any(not p.path for p in d.players) for d in step.drawings):
            raise ValueError("A drawing needs at least one player, and each player a place")
        sketches(step)
        _situation(step.state)
        for t in step.taken:
            if t.count < 1:
                raise ValueError(f"How many times someone {TAKES[t.kind]} must be 1 or more")
            if t.near and t.kind not in PLACED:
                raise ValueError("Only kills, towers and inhibitors can be asked for near a place")
        if step.fighting and not step.drawings and all(t.by == "neither" for t in step.taken):
            raise ValueError("Fighting needs a drawing of it, or something that was taken around it")
        for t in step.timers:
            if not 0 <= t.low <= t.high:
                raise ValueError("A spawn timer needs its lowest number of seconds first")
        for c in step.crowd:
            if not 0 <= c.number <= (1 if c.role else 5):
                raise ValueError("A team has 0 to 5 players somewhere, and one of each role")
            if (c.where == "near") != (c.near is not None):
                raise ValueError("Players near something need the place, and only they do")
            if c.role and c.where == "together":
                raise ValueError("One player isn't a group")
    if only_nobody(story.steps[0]):
        raise ValueError("A play can't begin with nobody taking something. Say what happened first.")
    return story.steps


PLACED = ("kill", "tower", "inhibitor")  # the feed gives these a position


def only_nobody(step: Step) -> bool:
    """A step like "and nobody took it", which says something about the time after the last one."""
    rest = step.drawings or step.fighting or step.state or step.timers or step.crowd
    return bool(step.taken) and not rest and all(t.by == "neither" for t in step.taken)


def describe(story: Story) -> str:
    """What is searched, in words, for the coach to check."""
    lines = []
    for step in story.steps:
        must, better = wants(step)
        text = step.says
        if must:
            text += f" [must: {', '.join(must)}]"
        if better:
            text += f" [better if: {', '.join(better)}]"
        lines.append(text)
    out = " → ".join(lines)
    if story.from_minute is not None or story.to_minute is not None:
        until = "the end" if story.to_minute is None else f"{story.to_minute}:00"
        out += f", from {story.from_minute or 0}:00 to {until}"
    return out


def wants(step: Step) -> tuple[list[str], list[str]]:
    """In words, what has to be true in this step, and what only makes a play fit better."""
    must = [_take(t) for t in step.taken if t.needed or t.by == "neither"]
    must += [_asked(c) for c in step.state] + [_timer(t) for t in step.timers]
    better = [_take(t) for t in step.taken if not (t.needed or t.by == "neither")] + [_crowd(c) for c in step.crowd]
    return must, better + [_fighting(f) for f in step.fighting]


def _take(t: Take) -> str:
    who = {"us": "we", "them": "they", "either": "either team", "neither": "nobody"}[t.by]
    return f"{who} {TAKES[t.kind]}" + (f" ({t.count} or more)" if t.count > 1 else "") + (" near there" if t.near else "")


def nearest(p: Point) -> str:
    """The place on the map closest to a point, in words."""
    return min(PLACES, key=lambda name: (PLACES[name][0] - p.u) ** 2 + (PLACES[name][1] - p.v) ** 2)


def near_words(p: Point) -> str:
    return f"near the {nearest(p)}".replace("the our", "our").replace("the their", "their")


def where_words(c: Crowd) -> str:
    return near_words(c.near) if c.near else c.where


def _crowd(c: Crowd) -> str:
    whose = "our" if c.who == "us" else "their"
    return f"{whose} {PLAYER[c.role]} {'' if c.number else 'not '}{where_words(c)}" if c.role else f"{c.number} of {c.who} {where_words(c)}"


def _fighting(f: Fighting) -> str:
    return f"{f.amount} of fighting {near_words(f.near)}" if f.amount == "a lot" else f"little fighting {near_words(f.near)}"


def _timer(t: Timer) -> str:
    name = {"dragon": "dragon", "baron": "Baron", "herald": "Herald"}[t.monster]
    if t.high == 0:
        return f"{name} is up"
    return f"{name} spawns within {t.high}s" + (" or is up" if t.low == 0 else f", not before {t.low}s")


def parse(text: str) -> Story:
    """A story from JSON, with errors that don't echo the file."""
    try:
        return Story.model_validate_json(text, strict=True)
    except ValidationError as error:
        first = error.errors(include_input=False)[0]
        field = ".".join(map(str, first["loc"])) or "JSON"
        raise ValueError(f"Invalid story at {field}. {first['msg']}") from None
