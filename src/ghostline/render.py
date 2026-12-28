"""Draw sketches and moments on a plain minimap. No Riot art is used."""

from functools import cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ghostline import config
from ghostline.geometry import mirror_uv, to_uv
from ghostline.sketch import Sketch, slot
from ghostline.windows import MISSING, Timeline

SIZE = 340
GROUND, LANE, RIVER, INK = "#1d2a24", "#33463c", "#24475a", "#e8ece9"
TEAM = ("#5aa9ff", "#ff6b5e")  # us, them
FADED = ("#34556f", "#70423c")  # players the sketch says nothing about
LETTERS = "TJMBS"
# Rough public map locations, blue side only. The other side is the mirror image.
TOWERS = [(10500, 1050), (6900, 1500), (4300, 1250), (5850, 6400), (5050, 4800), (3650, 3700), (1000, 10450), (1500, 6700), (1150, 4300)]  # fmt: skip
PITS = {"D": (9866, 4414), "B": (5007, 10471)}


def _px(u: float, v: float, size: int = SIZE) -> tuple[float, float]:
    return u * size, (1 - v) * size


@cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size)


@cache
def _ground() -> Image.Image:
    img = Image.new("RGB", (SIZE, SIZE), GROUND)
    d = ImageDraw.Draw(img)
    d.line([_px(0.1, 0.9), _px(0.9, 0.1)], fill=RIVER, width=26)
    for lane in ([(0.1, 0.1), (0.9, 0.9)], [(0.1, 0.1), (0.08, 0.92), (0.9, 0.92)], [(0.1, 0.1), (0.92, 0.08), (0.9, 0.9)]):  # fmt: skip
        d.line([_px(*p) for p in lane], fill=LANE, width=14, joint="curve")
    for name, spot in PITS.items():
        x, y = _px(*to_uv(*spot))
        d.ellipse([x - 13, y - 13, x + 13, y + 13], fill=RIVER, outline="#4b7d99")
        d.text((x, y), name, fill="#9fc3d6", font=_font(11), anchor="mm")
    for tower in TOWERS:
        for team, uv in enumerate((to_uv(*tower), mirror_uv(*to_uv(*tower)))):
            x, y = _px(*uv)
            d.rectangle([x - 4, y - 4, x + 4, y + 4], fill=GROUND, outline=TEAM[team])
    return img


def _marker(d: ImageDraw.ImageDraw, x: float, y: float, colour: str, letter: str) -> None:
    d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=colour, outline=GROUND)
    d.text((x, y), letter, fill=GROUND, font=_font(11), anchor="mm")


def _trail(d: ImageDraw.ImageDraw, points: list[tuple[float, float]], colour: str, gaps: list[int]) -> None:
    c = config.load()["clean"]
    for a, b, gap in zip(points, points[1:], gaps):
        walkable = SIZE * (to_uv(c["jump_speed"] * gap + c["jump_slack"], 0)[0] - to_uv(0, 0)[0])
        if np.hypot(b[0] - a[0], b[1] - a[1]) > walkable:
            continue  # a recall, teleport or death, so no line
        if gap == 1:
            d.line([a, b], fill=colour, width=2)
        else:  # not seen in between: dotted
            steps = max(int(np.hypot(b[0] - a[0], b[1] - a[1]) // 6), 1)
            for i in range(0, steps + 1):
                x, y = a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps
                d.point([(x, y), (x + 1, y), (x, y + 1)], fill=colour)
    x, y = points[0]
    d.ellipse([x - 3, y - 3, x + 3, y + 3], outline=colour, width=2)


def draw_sketch(s: Sketch) -> Image.Image:
    img = _ground().copy()
    d = ImageDraw.Draw(img)
    for p in s.players:
        points = [_px(u, v) for _, u, v in p.points]
        for a, b in zip(points, points[1:]):
            d.line([a, b], fill=TEAM[p.team], width=2)
        _trail(d, points[:1], TEAM[p.team], [])
        _marker(d, *points[-1], TEAM[p.team], "?" if p.role is None else LETTERS[p.role])
    return img


def draw_moment(timeline: Timeline, row: int, view: int, seconds: int, s: Sketch | None = None) -> Image.Image:
    """All ten players over one window, turned so that "us" starts bottom-left.

    With a sketch that names roles, everyone it leaves out is faded.
    """
    drawn = {(p.team, p.role) for p in s.players} if s else set()
    fade = bool(drawn) and all(role is not None for _, role in drawn)
    img = _ground().copy()
    d = ImageDraw.Draw(img)
    ends = []
    everyone = [(team, role) for team in (1, 0) for role in range(5)]
    for team, role in sorted(everyone, key=lambda p: p in drawn):  # drawn players on top
        colour = (FADED if fade and (team, role) not in drawn else TEAM)[team]
        j = slot(view, team, role)
        part = slice(row, row + seconds + 1)
        seen = np.flatnonzero((timeline.state[part, j] != MISSING) & timeline.alive[part, j])
        if not len(seen):
            continue
        spots = [tuple(timeline.uv[row + t, j].astype(float)) for t in seen]
        points = [_px(*(mirror_uv(*p) if view else p)) for p in spots]
        _trail(d, points, colour, list(np.diff(seen)))
        ends.append((*points[-1], colour, LETTERS[role]))
    for end in ends:
        _marker(d, *end)
    return img


def caption(img: Image.Image, text: str) -> Image.Image:
    out = Image.new("RGB", (img.width, img.height + 22), "#101512")
    out.paste(img, (0, 22))
    ImageDraw.Draw(out).text((6, 11), text, fill=INK, font=_font(13), anchor="lm")
    return out


def sheet(images: list[Image.Image], columns: int) -> Image.Image:
    w, h, gap = images[0].width, images[0].height, 8
    rows = -(-len(images) // columns)
    out = Image.new("RGB", (columns * (w + gap) + gap, rows * (h + gap) + gap), "#101512")
    for i, img in enumerate(images):
        out.paste(img, (gap + i % columns * (w + gap), gap + i // columns * (h + gap)))
    return out
