"""What a player carries, from the item events.

The feed says when an item is bought, sold or used up, but not that buying one uses up its parts.
Those come from the patch's recipes, so without the recipes there is no inventory to show.
"""

from collections import Counter

# A player holds one support item at most, but the feed sometimes counts two.
SUPPORT = {
    "World Atlas", "Runic Compass", "Bounty of Worlds", "Celestial Opposition", "Bloodsong", "Dream Maker",
    "Solstice Sleigh", "Zaz'Zak's Realmspike",
}  # fmt: skip


class Inventory:
    def __init__(self, recipes: dict[str, list[str]]) -> None:
        self.recipes = recipes
        self.held: Counter[str] = Counter()
        self.used: dict[str, list[list[str]]] = {}  # item -> the parts each purchase of it used up

    def apply(self, action: str, item: str, quantity: int) -> None:
        """One event. quantity is how many of the item the feed says are now held."""
        self.held[item] = min(quantity, 1) if item in SUPPORT else quantity
        if action == "purchased":
            parts: list[str] = []
            self._use(item, parts)
            self.used.setdefault(item, []).append(parts)
        elif action == "!purchased" and self.used.get(item):
            self.held.update(self.used[item].pop())  # undoing a purchase gives the parts back

    def _use(self, item: str, taken: list[str]) -> None:
        for part in self.recipes.get(item, []):
            if self.held[part] > 0:
                self.held[part] -= 1
                taken.append(part)
            else:
                self._use(part, taken)  # bought straight from its own parts

    def items(self) -> list[str]:
        """One name per copy, in the order first bought."""
        return [name for name, n in self.held.items() for _ in range(n)]
