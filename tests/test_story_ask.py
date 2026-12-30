"""Reading a sentence as a story, with a stand-in for OpenRouter. Nothing here uses the network."""

import httpx
import pytest
from test_ask import SECRET, SENTENCE, answer, openrouter  # noqa: F401
from test_story import MID, PIT, drawn, step, took

from ghostline import ask, story_ask
from ghostline.geometry import mirror_uv, to_uv
from ghostline.render import PITS, TOWERS

STORY = {
    "steps": [drawn(PIT), step(taken=[took("dragon", "them"), took("baron")])], "from_minute": None, "to_minute": None, "ignored": ["bait"],
}  # fmt: skip


@pytest.fixture
def model(openrouter):  # noqa: F811
    openrouter.reply = answer(STORY)
    story_ask._read.cache_clear()
    yield openrouter
    story_ask._read.cache_clear()


def test_only_the_sentence_and_the_instructions_are_sent(model):
    assert story_ask.read(f"  {SENTENCE}\n").ignored == ["bait"]
    ((url, request),) = model.sent
    sent = request["json"]
    assert url == ask.URL and request["headers"] == {"Authorization": f"Bearer {SECRET}"}
    assert sent["messages"] == [
        {"role": "system", "content": story_ask.INSTRUCTIONS}, {"role": "user", "content": SENTENCE},
    ]  # fmt: skip
    assert sent["response_format"]["json_schema"]["name"] == "story" and sent["provider"] == {"require_parameters": True}


def test_every_field_is_required_and_no_other_is_allowed(model):
    """What strict schemas need. A provider refuses anything else."""
    schema = ask.body("x", form=story_ask.st.Story)["response_format"]["json_schema"]["schema"]
    for part in (schema, *schema["$defs"].values()):
        assert part["additionalProperties"] is False and set(part["required"]) == set(part["properties"])


@pytest.mark.parametrize("change", [
    {"extra": 1}, {"steps": [step()]}, {"steps": [drawn((1.5, 0.2))]}, {"steps": [drawn(MID, seconds=90)]},
    {"steps": [step(taken=[took("dragon", "neither")])]},
])  # fmt: skip
def test_an_answer_that_cannot_be_searched_is_an_error_and_never_a_guess(model, change):
    model.reply = answer(STORY | change)
    with pytest.raises(ask.AskError, match="made no sense"):
        story_ask.read(SENTENCE)


def test_failures_are_explained_without_the_key(model):
    model.reply = httpx.Response(401, json={"error": {"message": SECRET}})
    with pytest.raises(ask.AskError, match="didn't accept") as caught:
        story_ask.read(SENTENCE)
    assert SECRET not in str(caught.value)


def test_a_sentence_with_nothing_to_search_comes_back_whole(model):
    model.reply = answer(STORY | {"steps": [], "ignored": ["good vibes"]})
    assert story_ask.read("good vibes").ignored == ["good vibes"]


def test_the_places_in_the_instructions_are_where_they_say():
    """Against the public positions the map is drawn from."""
    places, towers = story_ask.PLACES, [to_uv(*t) for t in TOWERS]
    for name in ("dragon pit", "Baron and Herald pit"):
        assert any(places[name] == pytest.approx(to_uv(*p), abs=0.03) for p in PITS.values()), name
    for lane in ("top", "mid", "bot"):
        assert any(places[f"our outer {lane} tower"] == pytest.approx(t, abs=0.02) for t in towers), lane
        assert any(places[f"their outer {lane} tower"] == pytest.approx(mirror_uv(*t), abs=0.04) for t in towers), lane  # the map isn't quite symmetric
    for pit in ("dragon", "Baron"):
        assert sum(places[f"our side of {pit}"]) < 0.96 < 1.04 < sum(places[f"their side of {pit}"])
    assert all(f"{name}: ({u:.2f}, {v:.2f})" in story_ask.INSTRUCTIONS for name, (u, v) in places.items())
