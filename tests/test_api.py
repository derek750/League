import pytest
from fastapi.testclient import TestClient

from ghostline import ask
from ghostline.api.app import create_app
from ghostline.api.feedback import FeedbackStore
from ghostline.api.finder import Finder
from ghostline.api.library import Library
from ghostline.api.scenes import SceneStore


@pytest.fixture
def client(demo_games, tmp_path):
    library, marks = Library("demo"), tmp_path / "feedback"
    marks.mkdir()
    return TestClient(create_app(library, Finder(library), SceneStore(tmp_path), FeedbackStore(marks)), base_url="http://127.0.0.1")


def test_a_game_can_be_found_and_opened(client):
    game = client.get("/api/games", params={"text": "demo cup"}).json()[0]
    clip = client.get(f"/api/games/{game['id']}/clip", params={"start": 400, "end": 430, "view": 1}).json()
    assert (clip["start"], clip["end"], clip["us"]["side"]) == (400, 430, "red")


def test_the_viewer_can_tell_made_up_games_from_real_ones(client):
    assert client.get("/api/health").json()["demo"] is True


def test_unknown_games_and_calls_say_so(client):
    assert client.get("/api/games/nope/clip").status_code == 404
    assert client.get("/api/nope").status_code == 404


def test_other_host_names_are_refused(client):
    assert client.get("/api/games", headers={"host": "evil.example"}).status_code == 400


def test_a_scene_can_be_saved_changed_and_deleted(client):
    made = client.post("/api/scenes", json={"name": "Dive", "notes": "Wait for the wave"}).json()
    url = f"/api/scenes/{made['id']}"
    assert client.get(url).json()["notes"] == "Wait for the wave"
    client.put(url, json={"name": "Better dive"})
    assert [s["name"] for s in client.get("/api/scenes").json()] == ["Better dive"]
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404 and client.get("/api/scenes").json() == []


def drawn(clip, slots):
    """A scene that follows some of a clip's players exactly, from their first to last known spot."""
    players = []
    for i in slots:
        track, who = clip["tracks"][i], clip["players"][i]
        known = [t for t, u in enumerate(track["u"]) if u is not None]
        path = [{"t": t, "u": track["u"][t], "v": track["v"][t]} for t in (known[0], known[-1])]
        players.append({"id": str(i), "team": who["team"], "role": who["role"], "path": path})
    return {"name": "Copy", "seconds": 30, "players": players}


@pytest.mark.parametrize("view", [0, 1])
def test_a_scene_copied_from_a_moment_finds_that_moment(client, view):
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 400, "end": 430, "view": view}).json()
    found = client.post("/api/search", json={"scene": drawn(clip, range(10)), "k": 3}).json()
    best = found[0]
    assert (best["game"]["id"], best["view"]) == ("demo-game-0", view)
    assert abs(best["start"] - 400) <= 6  # covers 80% of the play, which is what config.toml counts as a hit
    assert best["us"] == clip["us"]["name"]


def test_search_can_exclude_the_source_game_before_ranking(client):
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 400, "end": 430}).json()
    scene = drawn(clip, range(10)) | {"origin": {"game_id": "demo-game-0", "start": 400, "view": 0}}
    found = client.post("/api/search", json={"scene": scene, "other_games": True, "k": 3}).json()
    assert len(found) == 3
    assert all(m["game"]["id"] != "demo-game-0" for m in found)


def test_search_filters_by_time_and_event(client):
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 400, "end": 430}).json()
    scene = drawn(clip, [2, 3]) | {"clock": [600, 1300], "contains": ["baron"]}
    found = client.post("/api/search", json={"scene": scene}).json()
    assert found and all(600 <= m["start"] <= 1300 and "baron" in m["contains"] for m in found)
    tight = client.post("/api/search", json={"scene": drawn(clip, [2, 3]) | {"seconds": 10, "clock": [600, 700]}, "k": 50}).json()
    assert tight and all(600 <= m["play_start"] <= 700 for m in tight)


def test_search_can_ask_for_every_event_at_once(client):
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 400, "end": 430}).json()
    ask_for = lambda every: client.post("/api/search", json={"scene": drawn(clip, [2, 3]) | {"contains": ["kill", "tower"]}, "every_event": every, "k": 50}).json()
    either, both = ask_for(False), ask_for(True)
    assert any(not {"kill", "tower"} <= set(m["contains"]) for m in either)
    assert both and all({"kill", "tower"} <= set(m["contains"]) for m in both)


def test_search_can_keep_to_the_sides_as_drawn(client):
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 400, "end": 430}).json()
    find = lambda **more: client.post("/api/search", json={"scene": drawn(clip, [2, 3]), "k": 50} | more).json()
    either, same = find(), find(same_sides=True)
    assert {m["view"] for m in either} == {0, 1} and {m["view"] for m in same} == {0}
    timed = client.post("/api/search", json={"scene": drawn(clip, [2, 3]) | {"clock": [300, 900]}, "k": 50, "same_sides": True}).json()
    assert {m["view"] for m in timed} == {0}


def test_a_result_says_which_part_of_it_matches(client):
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 405, "end": 420}).json()
    scene = drawn(clip, range(10)) | {"seconds": 15}
    best = client.post("/api/search", json={"scene": scene, "k": 1}).json()[0]
    assert best["game"]["id"] == "demo-game-0" and abs(best["play_start"] - 405) <= 3  # within the slack each point has
    assert best["start"] <= best["play_start"] < best["play_end"] <= best["end"]


def test_a_mark_is_kept_until_it_is_taken_back(client, tmp_path):
    mark = {"mark": "bad", "game_id": "demo-game-0", "view": 1, "start": 400, "end": 415, "rank": 2, "method": "simple", "scene": {"seconds": 15}}
    saved = client.post("/api/feedback", json=mark)
    assert saved.status_code == 201
    kept = list((tmp_path / "feedback").glob("*.json"))
    assert [p.stem for p in kept] == [saved.json()["id"]] and '"mark": "bad"' in kept[0].read_text()
    assert saved.json()["version"] == "simple"
    url = f"/api/feedback/{saved.json()['id']}"
    assert client.delete(url).status_code == 204 and not kept[0].exists()
    assert client.delete(url).status_code == 404
    assert client.post("/api/feedback", json=mark | {"game_id": "nope"}).status_code == 404


def test_the_viewer_knows_whether_sentences_work_but_never_the_key(client, monkeypatch):
    monkeypatch.delenv(ask.KEY, raising=False)
    assert client.get("/api/health").json()["sentences"] is False
    monkeypatch.setenv(ask.KEY, "made-up-key")
    reply = client.get("/api/health")
    assert reply.json()["sentences"] is True and "made-up-key" not in reply.text


def test_search_says_what_is_wrong(client):
    assert "at least one player" in client.post("/api/search", json={"scene": {}}).json()["detail"]
    clip = client.get("/api/games/demo-game-0/clip", params={"start": 400, "end": 430}).json()
    assert client.post("/api/search", json={"scene": drawn(clip, [2]), "method": "mixed"}).status_code == 409


def test_an_empty_map_has_every_building_standing(client):
    buildings = client.get("/api/map").json()
    assert len(buildings) == 30 and not any(b["down"] for b in buildings)  # 11 towers, 3 inhibitors and a nexus each


def test_pictures_are_optional(client, demo_games):
    assert client.get("/api/health").json()["art"] is False
    picture = demo_games / "artifacts" / "assets" / "map.png"
    picture.write_bytes(b"made up")
    assert client.get("/api/health").json()["art"] is True
    assert client.get("/art/map.png").content == b"made up"
    picture.unlink()
