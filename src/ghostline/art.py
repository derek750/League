"""Fetch Riot's map, champion and ultimate pictures for the viewer. Optional, and never committed.

They belong to Riot Games. Check Riot's fan content policy and the hackathon's rules before
showing them to anyone. Without them the viewer draws plain shapes.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from ghostline import config

SOURCE = "https://ddragon.leagueoflegends.com"
# Riot publishes no dragon icons, so these come from CommunityDragon's copy of the game's files.
DRAKE_SOURCE = "https://raw.communitydragon.org/latest/game/assets/ux/scoreboard"
DRAKES = ("infernal", "ocean", "mountain", "cloud", "hextech", "chemtech", "elder")


def slug(champion: str) -> str:
    """File name for a champion's display name, the same as in viewer/src/map/art.ts."""
    return re.sub(r"[^a-z0-9]", "", champion.lower())


def folder() -> Path:
    return config.artifacts("assets")


def _get(path: str, source: str = SOURCE) -> bytes:
    with urlopen(Request(f"{source}/{path}", headers={"User-Agent": "ghostline"}), timeout=30) as response:
        return response.read()


def run() -> None:
    version = json.loads(_get("api/versions.json"))[0]
    champions = json.loads(_get(f"cdn/{version}/data/en_US/championFull.json"))["data"].values()
    (folder() / "map.png").write_bytes(_get(f"cdn/{version}/img/map/map11.png"))
    faces, ults = config.artifacts("assets", "champions"), config.artifacts("assets", "ults")

    def fetch(champion: dict) -> None:
        name = f"{slug(champion['name'])}.png"
        (faces / name).write_bytes(_get(f"cdn/{version}/img/champion/{champion['id']}.png"))
        (ults / name).write_bytes(_get(f"cdn/{version}/img/spell/{champion['spells'][3]['image']['full']}"))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, champions))
    for drake in DRAKES:
        (config.artifacts("assets", "drakes") / f"{drake}.png").write_bytes(_get(f"_{drake}drake.png", DRAKE_SOURCE))
    (folder() / "ults.json").write_text(json.dumps({slug(c["name"]): c["spells"][3]["cooldown"] for c in champions}))
    print(f"Fetched the map and {len(champions)} champions from patch {version}. They belong to Riot Games.")
