"""Champion and item numbers by patch, from Data Dragon. `ghostline art` fetches them."""

import re

# The labels in an item's description, as the short names the viewer uses.
ITEM_STATS = {
    "Attack Damage": "ad", "Ability Power": "ap", "Health": "hp", "Armor": "armor", "Magic Resist": "mr",
    "Attack Speed": "attack_speed", "Ability Haste": "haste", "Move Speed": "move_speed",
}  # fmt: skip
CHAMPION_STATS = (
    "hp", "hpperlevel", "attackdamage", "attackdamageperlevel", "armor", "armorperlevel", "spellblock",
    "spellblockperlevel", "attackspeed", "attackspeedperlevel", "movespeed", "attackrange",
)  # fmt: skip
SUMMONERS_RIFT = "11"


def item_stats(description: str) -> dict[str, float]:
    """The flat stats an item lists. Passives and actives are left out. Percentages end in "_pct"."""
    block = re.search(r"<stats>(.*?)</stats>", description, re.S)
    found = {}
    for value, percent, label in re.findall(r"<attention>\s*([\d.]+)(%?)</attention>\s*([A-Za-z ]+)", block[1] if block else ""):
        if name := ITEM_STATS.get(label.strip()):
            found[name + ("_pct" if percent else "")] = float(value)
    return found


def items_of(data: dict) -> dict[str, dict]:
    """Every Summoner's Rift item by name. Other modes reuse names under higher ids."""
    found = {}
    for key, item in sorted(data.items(), key=lambda kv: int(kv[0])):
        if item["maps"].get(SUMMONERS_RIFT) and item["name"] not in found:
            parts = [data[k]["name"] for k in item.get("from", []) if k in data]
            found[item["name"]] = {"id": key, "gold": item["gold"]["total"], "stats": item_stats(item["description"]), "from": parts}
    return found


def versions_wanted(versions: list[str], majors: tuple[int, ...] = (15, 16)) -> dict[str, str]:
    """The newest Data Dragon version of each patch the games can come from."""
    found = {}
    for version in versions:  # newest first
        major, minor, *_ = version.split(".")
        if major.isdigit() and int(major) in majors:
            found.setdefault(f"{major}.{minor}", version)
    return found


def nearest(patches: list[str], patch: str) -> str | None:
    """The patch itself, or the newest one older than it. Never a newer one."""
    number = lambda p: tuple(int(x) for x in p.split(".")[:2])
    older = [p for p in patches if number(p) <= number(patch)]
    return max(older, key=number) if older else None
