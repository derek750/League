"""Fetch Riot's map and champion pictures for the viewer. Optional, and never committed.

They belong to Riot Games. Check Riot's fan content policy and the hackathon's rules before
showing them to anyone. Without them the viewer draws plain shapes.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from ghostline import config

SOURCE = "https://ddragon.leagueoflegends.com"


def slug(champion: str) -> str:
    """File name for a champion's display name, the same as in viewer/src/map/art.ts."""
    return re.sub(r"[^a-z0-9]", "", champion.lower())


def folder() -> Path:
    return config.artifacts("assets")


def _get(path: str) -> bytes:
    with urlopen(f"{SOURCE}/{path}", timeout=30) as response:
        return response.read()


def run() -> None:
    version = json.loads(_get("api/versions.json"))[0]
    champions = json.loads(_get(f"cdn/{version}/data/en_US/champion.json"))["data"].values()
    (folder() / "map.png").write_bytes(_get(f"cdn/{version}/img/map/map11.png"))
    faces = config.artifacts("assets", "champions")

    def fetch(champion: dict) -> None:
        (faces / f"{slug(champion['name'])}.png").write_bytes(_get(f"cdn/{version}/img/champion/{champion['id']}.png"))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, champions))
    print(f"Fetched the map and {len(champions)} champions from patch {version}. They belong to Riot Games.")
