import pytest

from ghostline import sketch as sk
from ghostline.api.scenes import SceneStore, UnknownScene, to_sketch
from ghostline.api.schemas import SceneDraft


def player(team="us", role=None, hidden=False, path=((0, 0.2, 0.3),)):
    return {"id": f"{team}-{role}", "team": team, "role": role, "hidden": hidden, "path": [{"t": t, "u": u, "v": v} for t, u, v in path]}


def test_a_scene_searches_with_the_drawn_timing():
    scene = SceneDraft(seconds=20, clock=(300, 840), players=[player(role="mid", path=[(0, 0.5, 0.5), (3, 0.6, 0.4), (20, 0.9, 0.2)])])
    s = to_sketch(scene)
    assert s.players == [sk.Drawn(0, [(0, 0.5, 0.5), (3, 0.6, 0.4), (20, 0.9, 0.2)], role=2)]
    assert (s.seconds, s.clock) == (20, (300, 840))


def test_hidden_players_and_everything_drawn_on_top_are_not_searched():
    scene = SceneDraft(
        players=[player(role="top", hidden=True), player("them", "bot")],
        wards=[{"id": "w", "team": "us", "u": 0.5, "v": 0.5}], marks=[{"id": "m", "kind": "ink", "points": [(0.1, 0.1)]}],
    )  # fmt: skip
    assert [(p.team, p.role) for p in to_sketch(scene).players] == [(1, 3)]


def test_a_scene_with_nobody_to_look_for_is_refused():
    with pytest.raises(ValueError, match="at least one player"):
        to_sketch(SceneDraft(players=[player(hidden=True)]))


def test_sketch_times_must_match_the_path():
    path = [[0.1, 0.1], [0.2, 0.2]]
    assert [t for t, *_ in sk.parse({"seconds": 10, "us": [{"path": path, "times": [2, 7]}]}).players[0].points] == [2, 7]
    for times in ([1], [5, 2], [0, 11]):
        with pytest.raises(ValueError):
            sk.parse({"seconds": 10, "us": [{"path": path, "times": times}]})


def test_a_scene_id_cannot_reach_other_files(tmp_path):
    (tmp_path / "secret.json").write_text("{}")
    (tmp_path / "scenes").mkdir()
    with pytest.raises(UnknownScene):
        SceneStore(tmp_path / "scenes").delete("../secret")
    assert (tmp_path / "secret.json").exists()
