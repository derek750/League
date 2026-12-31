"""Prepare local movement grids from the Summoner's Rift navigation assets.

The formats are documented by ltk_navgrid. Keep only the ground plane, wall
and side restrictions. Riot's source files and derived grids stay in artifacts.
"""

import base64
import json
import math
import struct
from pathlib import Path

import numpy as np

from ghostline.geometry import to_uv

# Verified base Rift assets for each season's terrain family.
SOURCES = {15: ("15.8", "aipath_srx_3"), 16: ("16.9", "aipath")}
OVERLAYS = {
    "mountain": "mountain_seasonal",
    "infernal": "infernal_seasonal",
    "ocean": "ocean_seasonal",
    "chemtech": "chemtech",
}
BARON_OVERLAYS = {"territorial": "cup_base", "all-seeing": "tunnel_base"}
NAV = "game/assets/maps/navgrid"
HEADER = struct.Struct("<BH7fII")
CELL_RECORD_BYTES = 48
WALL, BLUE_ONLY, RED_ONLY = 0x2, 0x400, 0x800


def read_grid(data: bytes):
    if len(data) < HEADER.size:
        raise ValueError("Truncated navigation grid.")
    version, _, x, _, z, _, _, _, size, width, height = HEADER.unpack_from(data)
    offset = HEADER.size + CELL_RECORD_BYTES * width * height
    if version not in (6, 7) or not all(2 <= n <= 1024 for n in (width, height)) or not math.isfinite(size) or size <= 0:
        raise ValueError("Unsupported navigation grid.")
    if offset + 2 * width * height > len(data):
        raise ValueError("Truncated navigation cell flags.")
    flags = np.frombuffer(data, dtype="<u2", count=width * height, offset=offset).reshape(height, width)
    u, v = to_uv(x, z)
    cell = to_uv(x + size, z)[0] - u
    return {"u": u, "v": v, "cell": cell, "units": size / cell, "width": width, "height": height}, flags


def overlay(base: np.ndarray, data: bytes):
    """Each overlay rectangle replaces the flags in its covered cells."""
    result = base.copy()
    height, width = base.shape
    if len(data) < 3 or data[0] != 1:
        raise ValueError("Unsupported navigation overlay.")
    offset = 2
    for _ in range(data[1]):
        x, y, w, h = struct.unpack_from("<iiII", data, offset)
        offset += 16
        rect = np.frombuffer(data, dtype="<u2", count=w * h, offset=offset).reshape(h, w)
        offset += w * h * 2
        left, right = max(0, x), min(width, x + w)
        bottom, top = max(0, y), min(height, y + h)
        if left < right and bottom < top:
            result[bottom:top, left:right] = rect[bottom - y:top - y, left - x:right - x]
    if offset + 1 != len(data):
        raise ValueError("Malformed navigation overlay.")
    return result


def blocked(flags: np.ndarray) -> np.ndarray:
    """Encode a mask per cell: bit 0 blocks Blue, bit 1 blocks Red."""
    blue = flags & BLUE_ONLY != 0
    red = flags & RED_ONLY != 0
    wall = flags & WALL != 0
    return np.where(blue | red, 1 * red + 2 * blue, 3 * wall).astype(np.uint8)


def fetch(folder: Path, download) -> None:
    """Cache a compact pack for each terrain family for the local viewer."""
    for season, (patch, name) in SOURCES.items():
        frame, base = read_grid(download(f"{patch}/{NAV}/map11/{name}.aimesh_ngrid"))
        variants = {"base": blocked(base)}
        for element, filename in OVERLAYS.items():
            flags = overlay(base, download(f"{patch}/{NAV}/navgrid_{filename}.ngrid_overlay"))
            variants[element] = blocked(flags)
        # The replay may not identify the elemental rift until the third kill.
        variants["unknown"] = np.bitwise_or.reduce(list(variants.values()))
        for kind, filename in BARON_OVERLAYS.items():
            variants[kind] = blocked(overlay(base, download(f"{patch}/{NAV}/navgrid_{filename}.ngrid_overlay")))
        if season == 15:
            variants["atakhan"] = np.bitwise_or.reduce([
                blocked(overlay(base, download(f"{patch}/{NAV}/navgrid_atakhan{side}.ngrid_overlay")))
                for side in ("top", "bot")
            ])
        pack = {**frame, "maps": {name: base64.b64encode(grid.tobytes()).decode() for name, grid in variants.items()}}
        path = folder / f"navigation-{season}.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(pack))
        temp.replace(path)
