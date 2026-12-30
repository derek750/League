"""Does the language model turn sentences into the right facts and usable drawings? Costs money, so it is off by default.

Switch it on with GHOSTLINE_LIVE=1. It sends only the hand-written sentences and the fixed instructions.
The facts must match the stories written by hand, and so must how much fighting they ask for. Drawings can differ, so they are only checked for being about
the same place. Which drawings find better plays is for a person to mark.
"""

import os

import numpy as np
import pytest

from ghostline import config, story as st, story_ask
from ghostline.story_review import load_stories

pytestmark = pytest.mark.skipif(os.environ.get("GHOSTLINE_LIVE") != "1", reason="costs money. Set GHOSTLINE_LIVE=1")
STORIES = load_stories(config.ROOT / "stories")


def facts(story):
    """What a play must have, whichever step it is written in. Which side of zero a lead is on, not how far."""
    # "Nobody took it" and "someone died" can be said in several right ways, so only what one team must do is compared.
    taken = {(t.kind, t.by) for s in story.steps for t in s.taken if t.needed and t.by in ("us", "them")}
    taken |= {("elder", "either") for s in story.steps for t in s.taken if t.kind == "elder" and t.by == "either"}
    fights = {(st.nearest(f.near), f.amount == "a lot") for s in story.steps for f in s.fighting}
    lead = {(c.who, c.measure, (c.low or 0) > 0) for c in story.steps[0].state}
    # Us being behind and them being ahead are the same thing.
    return taken, fights, {(who if up else {"us": "them", "them": "us"}[who], what) for who, what, up in lead}


def middle(step):
    return np.mean([[p.path[-1].u, p.path[-1].v] for d in step.drawings for p in d.players], axis=0)


@pytest.mark.parametrize("name", STORIES)
def test_a_sentence_becomes_the_same_facts_and_a_drawing_of_the_same_place(name):
    sentence, wanted = STORIES[name]
    got = story_ask.read(sentence)
    print(got.model_dump_json(indent=1))
    (taken, fights, leads), (right, fought, ahead) = facts(got), facts(wanted)
    assert (taken, leads) == (right, ahead) and not got.ignored
    # It may add that nobody fought, as in "we give it up". That they did needs someone to die in the story.
    dies = any(t.kind == "kill" for s in wanted.steps for t in s.taken)
    assert fought <= fights and (dies or not any(happened for _, happened in fights - fought))
    first, drawn = (next(s for s in story.steps if s.drawings) for story in (got, wanted))
    assert 2 <= len(first.drawings) and np.hypot(*(middle(first) - middle(drawn))) < 0.2


@pytest.mark.parametrize("sentence, fought", [
    ("we swap herald for dragon", {("dragon pit", False), ("Baron and Herald pit", False)}),
    ("we lose a teamfight at baron and they take it", {("Baron and Herald pit", True)}),
    ("nobody contests their dragon and we get baron for it", {("dragon pit", False), ("Baron and Herald pit", False)}),
])  # fmt: skip
def test_new_words_for_trading_and_fighting(sentence, fought):
    """None of these are in the instructions as an example."""
    assert facts(story_ask.read(sentence))[1] == fought


def crowds(story):
    """How many of whom were where. A place is told by its nearest name, or by its half of the map."""
    return {(c.who, c.role, c.where, c.near and (st.nearest(c.near), c.near.u > c.near.v), c.number) for s in story.steps for c in s.crowd}


@pytest.mark.parametrize("sentence, wanted", [
    (STORIES["06_pull_bot_then_baron"][0], [("them", None, "alive", None), ("them", None, "near", "Baron and Herald pit")]),
    (STORIES["07_bot_dive_four"][0], [("us", None, "near", "bot")]),
    (STORIES["09_catch_then_baron"][0], [("them", None, "near", "top"), ("us", None, "near", "top"), ("them", None, "alive", None)]),
    (STORIES["10_side_lane_answer"][0], [("them", None, "together", None)]),
    ("three of us gank top and kill their top laner", [("us", None, "near", "top")]),
    ("their jungler is nowhere near when we take dragon", [("them", "jungle", "near", "dragon pit")]),
])  # fmt: skip
def test_who_takes_part_and_who_is_alive(sentence, wanted):
    numbers = {"four": 4, "three": 3, "nowhere": 0}
    got = crowds(story_ask.read(sentence))
    print(got)
    for who, role, where, place in wanted:
        found = [n for w, r, x, near, n in got if (w, r, x) == (who, role, where) and (place is None or place == near[0] or place == ("bot" if near[1] else "top"))]
        assert found, (who, role, where, place)
        if said := next((n for word, n in numbers.items() if word in sentence and who == ("them" if word == "nowhere" else "us")), None):
            assert said in found
