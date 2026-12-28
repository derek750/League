"""The situation at any second of a game: monsters, drakes, players alive and towers."""

UNKNOWN = -1
ALIVE, UPCOMING, GONE = 0, 1, 2
STATUS = ("alive", "upcoming", "gone")
MONSTERS = ("dragon", "baron", "herald")


class Replay:
    """One game's situation, built by applying its cleaned events in order."""

    def __init__(self, sides: dict[str, int]) -> None:
        self.sides = sides

    def apply(self, event: dict) -> None:
        pass

    def read(self, clock: int) -> dict:
        unknown = {m: UNKNOWN for m in MONSTERS} | {f"{m}_in": UNKNOWN for m in MONSTERS}
        return unknown | {k: [UNKNOWN, UNKNOWN] for k in ("drakes", "alive", "towers")}
