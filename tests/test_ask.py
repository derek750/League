"""Reading a sentence, with a stand-in for OpenRouter. Nothing here uses the network."""

import json
import traceback

import httpx
import pytest
from fastapi.testclient import TestClient

from ghostline import ask, config
from ghostline.api.app import create_app
from ghostline.api.finder import Finder
from ghostline.api.library import Library
from ghostline.api.scenes import SceneStore

SECRET = "sk-or-made-up"
REST = {"meanwhile": [], "state": [], "present": []}
SENTENCE = "they took dragon and we took baron"
QUERY = {
    "steps": [{"actions": [], "taken": [{"kind": "dragon", "by": "us"}]} | REST], "state": [],
    "from_minute": None, "to_minute": None, "ignored": ["through the jungle"],
}  # fmt: skip


def answer(content, status=200, **choice):
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(status, json={"choices": [{"finish_reason": "stop", "message": {"content": text}} | choice]})


@pytest.fixture
def openrouter(monkeypatch):
    """Set .reply to what OpenRouter says, or an error to raise. Requests are kept in .sent."""

    class Stand:
        reply = answer(QUERY)
        sent = []

    def post(url, **request):
        stand.sent.append((url, request))
        if isinstance(stand.reply, Exception):
            raise stand.reply
        return stand.reply

    stand = Stand()
    stand.sent = []
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv(ask.KEY, SECRET)
    ask._read.cache_clear()
    yield stand
    ask._read.cache_clear()


def test_only_the_sentence_and_the_instructions_are_sent(openrouter):
    assert ask.read(f"  {SENTENCE}\n").ignored == ["through the jungle"]
    ((url, request),) = openrouter.sent
    assert url.startswith("https://openrouter.ai/")
    assert request["headers"] == {"Authorization": f"Bearer {SECRET}"}  # nothing that names the app
    sent = request["json"]
    assert sent["messages"] == [
        {"role": "system", "content": ask.INSTRUCTIONS}, {"role": "user", "content": SENTENCE},
    ]  # fmt: skip
    assert sent["provider"] == {"require_parameters": True}
    assert set(sent) == {"model", "messages", "response_format", "provider", "reasoning", "max_tokens"}


def test_a_sentence_is_only_paid_for_once(openrouter):
    ask.read(SENTENCE)
    ask.read(SENTENCE)
    assert len(openrouter.sent) == 1


def test_a_failure_is_not_remembered(openrouter):
    openrouter.reply = httpx.Response(429)
    with pytest.raises(ask.AskError):
        ask.read(SENTENCE)
    openrouter.reply = answer(QUERY)
    assert ask.read(SENTENCE)


@pytest.mark.parametrize("sentence", ["", "   ", "x" * 301])
def test_a_sentence_of_the_wrong_length_is_never_sent(openrouter, sentence):
    with pytest.raises(ValueError):
        ask.read(sentence)
    assert not openrouter.sent


@pytest.mark.parametrize("reply, words", [
    *[(httpx.Response(code, json={"error": {"message": SECRET}}), words) for code, words in (
        (401, "didn't accept the key"), (402, "budget"), (403, "limit"), (404, "no such model"),
        (429, "Too many"), (502, "isn't working"), (503, "No provider"), (418, "418"),
    )],
    (httpx.Response(200, json={"error": {"code": 402, "message": SECRET}}), "budget"),
    (httpx.Response(200, text="<html>"), "made no sense"),
    (httpx.Response(200, json=[]), "made no sense"),
    (httpx.Response(200, json={"choices": []}), "made no sense"),
    (answer("I think the coach means"), "made no sense"),
    (answer(QUERY | {"steps": [{"actions": [{"who": "us", "did": "retreat", "at": "dragon"}], "taken": []} | REST]}), "made no sense"),
    (answer(QUERY | {"extra": 1}), "made no sense"),
    (answer(QUERY, finish_reason="length"), "ran out of room"),
    (answer(QUERY, finish_reason="content_filter"), "declined"),
    (answer(QUERY, message={"content": None, "refusal": "no"}), "declined"),
    (httpx.ReadTimeout(SECRET), "too long"),
    (httpx.ConnectError(SECRET), "needs the internet"),
])  # fmt: skip
def test_every_failure_is_explained_without_the_key(openrouter, reply, words):
    openrouter.reply = reply
    with pytest.raises(ask.AskError, match=words) as caught:
        ask.read(SENTENCE)
    assert SECRET not in "".join(traceback.format_exception(caught.value))


BUSY = httpx.Response(402, json={"error": {"message": SECRET, "code": 402, "metadata": {"reason": "in_flight_budget_exhausted"}}})


def test_too_many_requests_at_once_waits_and_never_says_the_credit_is_gone(openrouter, monkeypatch):
    waited = []

    def sleep(seconds):
        waited.append(seconds)
        if len(waited) == 2:
            openrouter.reply = answer(QUERY)

    monkeypatch.setattr(ask.time, "sleep", sleep)
    openrouter.reply = BUSY
    assert ask.read(SENTENCE).ignored == QUERY["ignored"] and waited == list(ask.WAITS[:2])


def test_it_stops_waiting_in_the_end(openrouter, monkeypatch):
    monkeypatch.setattr(ask.time, "sleep", lambda _: None)
    openrouter.reply = BUSY
    with pytest.raises(ask.AskError, match="Too many searches at once"):
        ask.read(SENTENCE)
    assert len(openrouter.sent) == len(ask.WAITS) + 1


def test_a_missing_key_says_where_it_goes(openrouter, monkeypatch, tmp_path):
    monkeypatch.delenv(ask.KEY)
    monkeypatch.setattr(config, "_env_file_value", lambda name: None)
    with pytest.raises(ask.AskError, match=".env"):
        ask.read(SENTENCE)
    monkeypatch.setenv(ask.KEY, "bad\nkey")
    with pytest.raises(ask.AskError, match="didn't accept") as caught:
        ask.read(SENTENCE)
    assert "bad" not in str(caught.value) and not openrouter.sent


def test_the_key_may_be_in_the_env_file(tmp_path, monkeypatch):
    settings = config.load()
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "load", lambda: settings)
    monkeypatch.delenv(ask.KEY, raising=False)
    (tmp_path / ".env").write_text(f'STL_DATA_DIR=../data\n{ask.KEY}="{SECRET}"\n')
    assert config.setting(ask.KEY) == SECRET


@pytest.fixture
def client(demo_games, tmp_path, openrouter, monkeypatch):
    """The viewer's server with the label search, whichever one config.toml has."""
    settings = config.load()
    monkeypatch.setattr(config, "load", lambda: settings | {"ask": settings["ask"] | {"search": "labels"}})
    library = Library("demo")
    return TestClient(create_app(library, Finder(library), SceneStore(tmp_path)), base_url="http://127.0.0.1")


def test_the_viewer_gets_moments_it_can_open(client):
    found = client.post("/api/ask", json={"text": SENTENCE, "k": 1}).json()
    assert found["understood"] == "we took dragon" and found["ignored"] == ["through the jungle"]
    assert found["total_matches"] == 4 and len(found["matches"]) == 1  # each demo game has two dragons
    moment = found["matches"][0]
    assert moment["steps"] == ["5:10 · We took dragon"] and moment["score"] is None
    assert (moment["start"], moment["end"], moment["view"]) == (305, 315, 0)
    assert 0 <= moment["coverage"] <= 1
    clip = client.get(f"/api/games/{moment['game']['id']}/clip", params={"start": moment["start"], "end": moment["end"], "view": moment["view"]})
    assert clip.json()["us"]["name"] == moment["us"]


def test_the_viewer_is_told_what_went_wrong(client, openrouter):
    openrouter.reply = httpx.Response(401, json={"error": {"message": SECRET}})
    failed = client.post("/api/ask", json={"text": SENTENCE})
    assert failed.status_code == 502 and "didn't accept the key" in failed.json()["detail"] and SECRET not in failed.text
    assert client.post("/api/ask", json={"text": " "}).status_code == 422
    openrouter.reply = answer(QUERY | {"steps": [{"actions": [{"who": "us", "did": "back_off", "at": "dragon"}], "taken": []} | REST]})
    unlabelled = client.post("/api/ask", json={"text": "we backed off"})  # the demo has no labels
    assert unlabelled.status_code == 422 and "behaviour-trial" in unlabelled.json()["detail"]


def test_the_command_prints_both_groups(demo_games, openrouter, capsys):
    ask.run(SENTENCE, 1, "demo")
    out = capsys.readouterr().out
    assert "Understood as: we took dragon" in out and "Not searched: through the jungle" in out
    assert "Matches: 4, newest 1 shown" in out and "5:10 · We took dragon" in out and "Possible" in out


def test_cli_runs_a_local_query_without_openrouter(demo_games, openrouter, tmp_path, monkeypatch, capsys):
    from ghostline import cli

    query = tmp_path / "query.json"
    query.write_text(json.dumps(QUERY), encoding="utf-8-sig")
    monkeypatch.setattr(cli.sys, "argv", ["ghostline", "ask", "--query", str(query), "-k", "1"])
    monkeypatch.setattr(ask, "folder", lambda n, step: demo_games / "artifacts" / f"{step}_demo")
    cli.main()
    out = capsys.readouterr().out
    assert not openrouter.sent
    assert "Matches: 4, newest 1 shown" in out and "5:10 · We took dragon" in out and "Possible" in out


@pytest.mark.parametrize("text", ["{", json.dumps(QUERY | {"from_minute": "15"}), json.dumps(QUERY | {"extra": SECRET})])
def test_invalid_offline_queries_never_fall_back_to_a_sentence(text, tmp_path, monkeypatch, openrouter, capsys):
    from ghostline import cli

    query = tmp_path / "bad.json"
    query.write_text(text, encoding="utf-8")
    monkeypatch.setattr(cli.sys, "argv", ["ghostline", "ask", "--query", str(query)])
    with pytest.raises(SystemExit) as error:
        cli.main()
    err = capsys.readouterr().err
    assert error.value.code == 2 and "Invalid query" in err and SECRET not in err
    assert not openrouter.sent


@pytest.mark.parametrize("args", [[], ["hello", "--query", "query.json"]])
def test_ask_requires_exactly_one_input(args, monkeypatch, openrouter):
    from ghostline import cli

    monkeypatch.setattr(cli.sys, "argv", ["ghostline", "ask", *args])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2 and not openrouter.sent


def test_payment_status_alone_does_not_claim_the_account_is_empty(openrouter):
    openrouter.reply = httpx.Response(402, json={"error": {"code": 402, "message": "This request requires more credits, or fewer max_tokens. You requested up to 12000 tokens, but can only afford 2048."}})
    with pytest.raises(ask.AskError) as caught:
        ask.read(SENTENCE)
    assert "out of credits" not in str(caught.value)
    assert "token" in str(caught.value).lower()


def test_current_in_flight_metadata_is_retried_without_claiming_empty_credits(openrouter, monkeypatch):
    waited = []
    openrouter.reply = httpx.Response(402, json={"error": {"code": 402, "metadata": {"limit_source": "openrouter_in_flight_budget"}}}, headers={"Retry-After": "7"})
    def sleep(seconds):
        waited.append(seconds)
        openrouter.reply = answer(QUERY)
    monkeypatch.setattr(ask.time, "sleep", sleep)
    assert ask.read(SENTENCE)
    assert waited == [7]


def test_a_request_too_large_for_the_budget_retries_with_fewer_tokens(openrouter, monkeypatch):
    original = ask.body(SENTENCE, max_tokens=12000)
    caps = []
    def post(url, **request):
        body = request['json']
        assert body['messages'] == original['messages']
        assert body['model'] == original['model']
        caps.append(body['max_tokens'])
        if len(caps) == 1:
            return httpx.Response(402, json={'error': {'code': 402, 'metadata': {'reason': 'weight_exceeds_budget', 'limit_source': 'openrouter_credits'}}})
        return answer(QUERY)
    monkeypatch.setattr(httpx, 'post', post)
    assert ask.send(original, ask.Query)
    assert caps == [12000, 6000]
    assert original['max_tokens'] == 12000


def test_budget_reduction_stops_without_exposing_provider_text(openrouter, monkeypatch):
    caps = []
    def post(url, **request):
        caps.append(request['json']['max_tokens'])
        return httpx.Response(402, json={'error': {'code': 402, 'message': SECRET, 'metadata': {'reason': 'weight_exceeds_budget'}}})
    monkeypatch.setattr(httpx, 'post', post)
    with pytest.raises(ask.AskError, match='budget') as caught:
        ask.send(ask.body(SENTENCE, max_tokens=12000), ask.Query)
    assert caps == [12000, 6000, 3000, 2048]
    assert SECRET not in str(caught.value)
