from ghostline import stats


def test_item_stats_come_from_the_stat_block_only():
    text = "<mainText><stats><attention>40</attention> Attack Damage<br><attention>25%</attention> Attack Speed</stats>Gain <attention>5</attention> Armor</mainText>"
    assert stats.item_stats(text) == {"ad": 40, "attack_speed_pct": 25}


def test_a_patch_never_borrows_from_a_newer_one():
    assert stats.nearest(["15.2", "15.15", "16.1"], "15.20") == "15.15"
    assert stats.nearest(["15.2"], "15.1") is None


def test_one_data_version_is_wanted_per_patch():
    assert stats.versions_wanted(["16.2.2", "16.2.1", "15.9.1", "14.1.1"]) == {"16.2": "16.2.2", "15.9": "15.9.1"}
