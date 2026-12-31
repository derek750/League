import pytest
from fastapi.testclient import TestClient

from ghostline.api.app import create_app
from ghostline.api.finder import Finder
from ghostline.api.library import Library
from ghostline.api.scenes import SceneStore


@pytest.fixture
def client(demo_games, tmp_path):
    library = Library("demo")
    return TestClient(create_app(library, Finder(library), SceneStore(tmp_path)), base_url="http://127.0.0.1")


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


def test_only_the_instruction_leaves_the_viewer(client, monkeypatch):
    def interpret(request, form):
        system, user = request["messages"]
        assert system["role"] == "system"
        assert user == {"role": "user", "content": "red mid and jungle take dragon"}
        assert "private" not in str(request)
        return form(orders=[dict(side="red", actors=["mid", "jungle"], target="dragon",
                                 lane=None, delay=None, shift=None, hp=None)], seconds=45, question=None, lookup=None)

    monkeypatch.setattr("ghostline.ask.send", interpret)
    response = client.post("/api/analyze/interpret", json={"text": "red mid and jungle take dragon", "clip": "private"})
    assert response.status_code == 200
    assert response.json()["orders"][0]["actors"] == ["mid", "jungle"]


@pytest.mark.parametrize(("lane", "status"), [("mid", 200), (None, 422)])
def test_scenario_inner_turret_requires_lane(client, monkeypatch, lane, status):
    def interpret(request, form):
        return form(
            orders=[dict(side="unspecified", actors=["Example"], target="inner", lane=lane,
                         delay=None, shift=None, hp=None)],
            seconds=None, question=None, lookup=None,
        )

    monkeypatch.setattr("ghostline.ask.send", interpret)
    response = client.post("/api/analyze/interpret", json={"text": "hit the inner turret"})
    assert response.status_code == status
    if lane is not None:
        assert response.json()["orders"][0]["target"] == "inner"


@pytest.mark.parametrize("seconds", [0, 91])
def test_scenario_duration_bounds(client, monkeypatch, seconds):
    monkeypatch.setattr("ghostline.ask.send", lambda request, form: form(orders=[], seconds=seconds, question=None, lookup=None))
    response = client.post("/api/analyze/interpret", json={"text": "change the duration"})
    assert response.status_code == 422


def test_chat_plans_a_local_lookup_and_rejects_unrequested_changes(client, monkeypatch):
    def read(request, model):
        prompt, user = request["messages"]
        assert user == {"role": "user", "content": "what did the other mid earn?"}
        assert "private" not in str(request)
        schema = request["response_format"]["json_schema"]["schema"]
        assert set(schema["required"]) == set(schema["properties"])
        return model(orders=[], seconds=None, question=None, lookup=dict(
            metrics=["gain", "items"], subjects=["Red mid"], relative="scene",
            lane=None, start=None, end=None, span=None,
        ))

    monkeypatch.setattr("ghostline.ask.send", read)
    data = {"text": "what did the other mid earn?", "clip": "private", "history": "private"}
    reply = client.post("/api/analyze/interpret", json=data)
    assert reply.status_code == 200
    assert reply.json()["lookup"]["metrics"] == ["gain", "items"]
    assert reply.json()["orders"] == []

    def mixed(request, model):
        return read(request, model).model_copy(update={"seconds": 45})

    monkeypatch.setattr("ghostline.ask.send", mixed)
    assert client.post("/api/analyze/interpret", json=data).status_code == 422
