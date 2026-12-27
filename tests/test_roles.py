from ghostline.roles import ROLES, TeamEvidence, assign

SPOTS = {"top": (1000, 9000), "jungle": (8000, 4500), "mid": (7000, 7000), "bot": (11000, 1000), "support": (11300, 1200)}
SWAPPED = {**SPOTS, "top": (11000, 1000), "bot": (1000, 9000), "support": (1200, 9300)}
FARM = {"top": 220, "jungle": 30, "mid": 240, "bot": 260, "support": 30}


def team(spots, farm=FARM):
    ev = TeamEvidence()
    for _ in range(20):
        ev.add(spots)
    ev.lane_farm, ev.jungle_farm = dict(farm), {"jungle": 180}
    return list(ROLES), ev


def roles_of(found):
    return {p: r for p, (r, _, _) in found.items()}


def test_normal_lanes():
    found = assign({("g", "t"): team(SPOTS)})["g", "t"]
    assert roles_of(found) == {r: r for r in ROLES}
    assert all(0.9 < confidence <= 1 for _, confidence, _ in found.values())


def test_lane_swap_does_not_confuse_top_with_the_bot_pair():
    assert roles_of(assign({("g", "t"): team(SWAPPED)})["g", "t"]) == {r: r for r in ROLES}


def test_always_one_of_each_role_even_without_evidence():
    found = assign({("g", "t"): (list("abcde"), TeamEvidence())})["g", "t"]
    assert sorted(roles_of(found).values()) == sorted(ROLES)
    assert all(confidence < 0.5 for _, confidence, _ in found.values())


def test_other_games_settle_an_unclear_one():
    unclear = team(SPOTS, {**FARM, "bot": 100, "support": 100})
    unclear[1].zones["bot"], unclear[1].zones["support"] = unclear[1].zones["support"], unclear[1].zones["bot"]
    found = assign({("g1", "t"): team(SPOTS), ("g2", "t"): team(SPOTS), ("g3", "t"): unclear})["g3", "t"]
    assert found["bot"][0] == "bot" and found["support"][0] == "support"
