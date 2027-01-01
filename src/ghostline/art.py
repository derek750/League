"""Fetch Riot's map, champion, item and ultimate pictures, and their stats for the viewer.

The repo already has a copy in `artifacts/assets`. Run this to update it after a new patch.

They belong to Riot Games. Check Riot's fan content policy and the hackathon's rules before
showing them to anyone. Without them the viewer draws plain shapes.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from ghostline import config, stats

SOURCE = "https://ddragon.leagueoflegends.com"
# Riot publishes no dragon icons, so these come from CommunityDragon's copy of the game's files.
DRAKE_SOURCE = "https://raw.communitydragon.org/latest/game/assets/ux/scoreboard"
DRAKES = ("infernal", "ocean", "mountain", "cloud", "hextech", "chemtech", "elder")
# Scoreboard icons, also from CommunityDragon. The "-100" ones are blue (us) and "-200" red (them).
ICON_SOURCE = "https://raw.communitydragon.org/latest"
_HISTORY = "plugins/rcp-fe-lol-match-history/global/default"
ICONS = {f"{kind}-{team}": f"{_HISTORY}/{kind}-{team}.png" for kind in ("tower", "inhibitor", "dragon", "herald", "baron") for team in (100, 200)}
_MINIMAP = "game/assets/ux/minimap/icons"
ICONS |= {"gold": f"{_HISTORY}/icon_gold.png", "grubs": f"{_MINIMAP}/grub.png", "atakhan": f"{_MINIMAP}/atakhan_r.png"}

_STATS = {"ad": "attackdamage", "ap": "abilitypower", "armor": "armor", "mr": "magicres", "attack-speed": "attackspeed", "haste": "cdrscaling", "move-speed": "movementspeed", "hp": "healthscaling"}
ICONS |= {f"stat-{name}": f"game/assets/perks/statmods/statmods{file}icon.png" for name, file in _STATS.items()}
# The search screen's map and buttons.
_ROLE = {"top": "top", "jungle": "jungle", "mid": "middle", "bot": "bottom", "support": "utility"}
ICONS |= {f"role-{role}{tone}": f"plugins/rcp-fe-lol-static-assets/global/default/svg/position-{file}{tone}.svg" for role, file in _ROLE.items() for tone in ("", "-light")}
ICONS |= {f"pit-{pit}": f"{_MINIMAP}/{file}.png" for pit, file in {"dragon": "dragon", "baron": "baron", "herald": "riftherald", "grubs": "grub"}.items()}
ICONS |= {f"{kind}_building_{team}": f"{_HISTORY}/{kind}_building_{team}.png" for kind in ("inhibitor", "nexus") for team in ("blue", "red")}
ICONS |= {"dragon-100": f"{_HISTORY}/dragon-100.png", "dragon-200": f"{_HISTORY}/dragon-200.png", "tower": f"{_MINIMAP}/tower.png"}


def slug(champion: str) -> str:
    """File name for a champion's display name, the same as in viewer/src/map/art.ts."""
    return re.sub(r"[^a-z0-9]", "", champion.lower())


def folder() -> Path:
    return config.artifacts("assets")


def _get(path: str, source: str = SOURCE) -> bytes:
    with urlopen(Request(f"{source}/{path}", headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as response:
        return response.read()


def fetch_stats(versions: list[str]) -> None:
    """Champion and item numbers for every patch, and one picture per item."""
    faces = config.artifacts("assets", "items")

    def fetch(entry: tuple[str, str]) -> tuple[str, dict]:
        patch, version = entry
        data = lambda name: json.loads(_get(f"cdn/{version}/data/en_US/{name}.json"))["data"]
        champions = {slug(c["name"]): {k: c["stats"][k] for k in stats.CHAMPION_STATS} for c in data("champion").values()}
        return patch, {"version": version, "champions": champions, "items": stats.items_of(data("item"))}

    with ThreadPoolExecutor(8) as pool:
        found = dict(pool.map(fetch, stats.versions_wanted(versions).items()))
        pictures = {name: (item["id"], patch["version"]) for patch in reversed(list(found.values())) for name, item in patch["items"].items()}

        def picture(entry: tuple[str, tuple[str, str]]) -> None:
            name, (key, version) = entry
            (faces / f"{slug(name)}.png").write_bytes(_get(f"cdn/{version}/img/item/{key}.png"))

        list(pool.map(picture, pictures.items()))
    (folder() / "stats.json").write_text(json.dumps(found))


def run() -> None:
    versions = json.loads(_get("api/versions.json"))
    version = versions[0]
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
    for name, path in ICONS.items():
        (config.artifacts("assets", "icons") / f"{name}{Path(path).suffix}").write_bytes(_get(path, ICON_SOURCE))
    (folder() / "ults.json").write_text(json.dumps({slug(c["name"]): c["spells"][3]["cooldown"] for c in champions}))
    fetch_stats(versions)
    print(f"Fetched the map and {len(champions)} champions from patch {version}. They belong to Riot Games.")
