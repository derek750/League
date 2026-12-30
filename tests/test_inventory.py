from ghostline.inventory import Inventory

RECIPES = {"Blade": ["Sword", "Edge"], "Edge": ["Sword", "Gem"]}


def test_buying_an_item_uses_up_its_parts_however_deep():
    bag = Inventory(RECIPES)
    bag.apply("purchased", "Sword", 1)
    bag.apply("purchased", "Gem", 1)
    bag.apply("purchased", "Blade", 1)  # its Edge was never held, so the Edge's own gem is used
    assert bag.items() == ["Blade"]


def test_undoing_a_purchase_gives_the_parts_back():
    bag = Inventory(RECIPES)
    bag.apply("purchased", "Sword", 1)
    bag.apply("purchased", "Edge", 1)
    bag.apply("!purchased", "Edge", 0)
    assert bag.items() == ["Sword"]


def test_there_is_only_ever_one_support_item():
    bag = Inventory(RECIPES)
    bag.apply("purchased", "World Atlas", 2)
    assert bag.items() == ["World Atlas"]
