import pytest
from fastapi.testclient import TestClient

from ghostline.api.app import create_app
from ghostline.api.library import Library


@pytest.fixture
def client(demo_games):
    return TestClient(create_app(Library("demo")), base_url="http://127.0.0.1")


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
