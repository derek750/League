"""What the server sends and accepts. The viewer's TypeScript types are generated from these."""

from typing import Literal

from pydantic import BaseModel, Field

Side = Literal["blue", "red"]
Team = Literal["us", "them"]
Role = Literal["top", "jungle", "mid", "bot", "support"]
Unit = Field(ge=0, le=1)


class GameSummary(BaseModel):
    id: str
    event: str
    league: str
    date: str
    patch: str | None
    game_number: int
    duration_s: int
    blue: str
    red: str
    winner_side: Side | None


class Pick(BaseModel):
    player: str
    champion: str
    role: Role


class LibraryGame(GameSummary):
    blue_picks: list[Pick]
    red_picks: list[Pick]


class TeamInfo(BaseModel):
    name: str
    side: Side
    series_wins: int = Field(description="Games won earlier in this series")


class Purse(BaseModel):
    """One player's gold, as change points: from t[i] until the next, earned[i] and money[i]."""

    t: list[int]
    earned: list[int]
    money: list[int] = Field(description="Gold not yet spent")


class Bag(BaseModel):
    """What a player carries from this second until the next entry."""

    t: int
    items: list[str] = Field(description="Item names, one per copy")


class ItemInfo(BaseModel):
    gold: int
    stats: dict[str, float]


class Player(BaseModel):
    base: dict[str, float] = Field({}, description="Champion base stats and growth. Empty without `ghostline art`")
    ult_cooldowns: list[float] = Field([], description="Base seconds per ultimate rank, before ability haste. Empty without `ghostline art`")
    """Players come in slot order: us 0-4, them 5-9, each in role order."""

    team: Team
    role: Role
    name: str
    champion: str


class Track(BaseModel):
    """One player's position at every second of the clip."""

    u: list[float | None]
    v: list[float | None]
    source: list[int] = Field(description="0 unknown, 1 observed, 2 interpolated")
    alive: list[bool | None] = Field(description="None where the position is unknown")
    joins: list[bool] = Field(description="Whether a line may be drawn to the next second")
    respawns: list[int] = Field(description="Seconds into the clip at which they came back to life")


class ClipEvent(BaseModel):
    t: int
    kind: str
    team: Team | None
    actor: int | None = Field(description="Slot of the player who did it")
    target: int | None = Field(description="Slot of the player it happened to")
    assists: list[int]
    detail: str | None = Field(description="The type of dragon")
    u: float | None
    v: float | None


class TeamState(BaseModel):
    kills: int = 0
    towers: int = 0
    plates: int = 0
    inhibitors: int = 0
    dragons: list[str] = []
    grubs: int = 0
    heralds: int = 0
    atakhans: int = 0
    barons: int = 0


class PlayerState(BaseModel):
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    ultimates: int = 0
    ult_at: int | None = Field(None, description="Game second of the last ultimate")
    level: int = 1


class HudState(BaseModel):
    """The score from this second until the next entry."""

    t: int
    us: TeamState
    them: TeamState
    players: list[PlayerState]


class Outage(BaseModel):
    start: int
    end: int | None


class Building(BaseModel):
    id: str
    kind: Literal["tower", "inhibitor", "nexus"]
    team: Team
    u: float
    v: float
    down: list[Outage]


class Countdown(BaseModel):
    """An objective's next spawn, worked out from events and the patch's rules."""

    kind: str
    start: int
    spawns: int
    ends: int | None = Field(None, description="When a one-time objective dies or despawns")


class CampRules(BaseModel):
    """Jungle camp times by camp kind, in game seconds. The feed records no camp but the scuttle crab."""

    first: dict[str, int]
    again: dict[str, int] = Field(description="Seconds from a clear to the respawn")


class MinionRules(BaseModel):
    first_wave: int
    every: list[tuple[int, int]] = Field(description="From this second on, this many seconds between waves")
    speed: float = Field(description="Share of the map's width per second")


class Walk(BaseModel):
    """What the viewer may glide across, between two recorded positions. Distances are shares of the map."""

    speed: float = Field(description="Furthest a player walks in a second")
    slack: float = Field(description="Extra distance allowed for dashes and Flash")
    gap_s: int = Field(description="Longest gap to glide across")


class Clip(BaseModel):
    game: GameSummary
    view: Literal[0, 1] = Field(description="0 if blue is us, 1 if red is us and the map is mirrored")
    start: int
    end: int
    us: TeamInfo
    them: TeamInfo
    players: list[Player]
    tracks: list[Track]
    walk: Walk
    events: list[ClipEvent]
    hud: list[HudState]
    buildings: list[Building]
    timer_patch: str | None = Field(None, description="First patch using this set of timer rules")
    countdowns: list[Countdown]
    camps: CampRules | None
    scuttles: list[Countdown] = Field(description="Respawns after recorded kills. kind is top or bot")
    minions: MinionRules | None
    purses: list[Purse] = Field([], description="By slot. Empty when the cleaned tables hold no gold")
    bags: list[list[Bag]] = Field([], description="By slot")
    items: dict[str, ItemInfo] = Field({}, description="Facts about the items in bags")
    stats_patch: str | None = Field(None, description="The patch the stats come from, which may be older than the game's")


class Keyframe(BaseModel):
    t: float = Field(ge=0, description="Seconds from the start of the scene")
    u: float = Unit
    v: float = Unit
    gap: bool = Field(False, description="Nobody saw how they got here from the point before")


class ScenePlayer(BaseModel):
    id: str
    team: Team
    role: Role | None = None
    champion: str = ""
    hidden: bool = Field(False, description="Hidden players are left out of the search")
    path: list[Keyframe] = Field(min_length=1)


class Ward(BaseModel):
    id: str
    team: Team
    kind: Literal["sight", "control"] = "sight"
    u: float = Unit
    v: float = Unit


class Mark(BaseModel):
    """Coaching ink. Never searched."""

    id: str
    kind: Literal["ink", "arrow", "circle", "text"]
    points: list[tuple[float, float]] = Field(min_length=1)
    text: str = ""
    start: float = 0
    end: float | None = Field(None, description="None shows it until the end")


class Origin(BaseModel):
    """The real moment a scene was copied from."""

    game_id: str
    start: int
    view: Literal[0, 1]


class SceneDraft(BaseModel):
    """What the editor saves. "Us" always starts bottom-left."""

    name: str = "Untitled scene"
    seconds: float = Field(15, gt=0, le=90)
    clock: tuple[int, int] | None = Field(None, description="Only find moments starting in these game seconds")
    contains: list[str] = Field([], description="Only find moments with one of these events")
    players: list[ScenePlayer] = []
    wards: list[Ward] = []
    marks: list[Mark] = []
    buildings_down: list[str] = []
    notes: str = ""
    origin: Origin | None = None


class Scene(SceneDraft):
    id: str
    saved_at: str


class SceneSummary(BaseModel):
    id: str
    name: str
    saved_at: str


class Moment(BaseModel):
    """A search result."""

    rank: int
    game: GameSummary
    view: Literal[0, 1]
    start: int
    end: int
    play_start: int = Field(description="Game second at which the part that matches starts, inside start and end")
    play_end: int
    us: str
    them: str
    contains: list[str]
    coverage: float = Field(description="Share of player-time with a known position")
    score: float | None = Field(description="Lower is closer. None if nothing was drawn")
    steps: list[str] = Field([], description="What happened and when, if the coach searched with a sentence")
    step_starts: list[int] = Field([], description="Game second at which each of the answer's steps starts here")


class ReadStep(BaseModel):
    """One step of a play as it was read from a sentence, for the coach to check on the map."""

    says: str
    must: list[str] = Field(description="What has to be true, in words")
    better: list[str] = Field(description="What only ranks a play higher")
    seconds: float
    players: list[ScenePlayer] = Field(description="The first way it was drawn. Empty if the step isn't about where players are")


class Answer(BaseModel):
    """What a sentence found."""

    understood: str = Field(description="The sentence as it was searched, for the coach to check")
    steps: list[ReadStep] = Field([], description="The same, step by step. Empty with [ask].search = labels")
    ignored: list[str] = Field(description="Parts of the sentence that can't be searched")
    unchecked_games: int = Field(description="Games where nobody has worked out what teams did at dragon and Baron yet")
    matches: list[Moment] = Field(description="Every step is confirmed. With [ask].search = story, the best fits, whose facts are right")
    possible: list[Moment] = Field(description="Too few positions to confirm what a team did")
    total_matches: int
    total_possible: int


class FeedbackDraft(BaseModel):
    """What a coach thinks of one result, with what was searched. Stored for later. Nothing learns from it by itself."""

    mark: Literal["good", "bad"]
    game_id: str
    view: Literal[0, 1]
    start: int = Field(ge=0, description="Game seconds of the part that matches")
    end: int = Field(ge=0)
    rank: int = Field(ge=1)
    method: Literal["simple", "mixed", "sentence"]
    scene: SceneDraft | None = Field(None, description="The drawing that found it")
    sentence: str | None = Field(None, max_length=1000, description="Or the sentence that did")


class Feedback(FeedbackDraft):
    id: str
    saved_at: str
    version: str = Field(description="Exactly which search or trained model gave the result, so old marks still mean something later")
