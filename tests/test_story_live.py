"""Does the language model turn sentences into the right facts and usable drawings? Costs money, so it is off by default.

Switch it on with GHOSTLINE_LIVE=1. It sends only the hand-written sentences and the fixed instructions.
The facts must match the stories written by hand. Drawings can differ, so they are only checked for being about
the same place. Which drawings find better plays is for a person to mark.
"""

import os

import numpy as np
import pytest

from ghostline import config, story_ask
from ghostline.story_review import load_stories

pytestmark = pytest.mark.skipif(os.environ.get("GHOSTLINE_LIVE") != "1", reason="costs money. Set GHOSTLINE_LIVE=1")
STORIES = load_stories(config.ROOT / "stories")


def facts(story):
    """What a play must have, whichever step it is written in. Which side of zero a lead is on, not how far."""
    taken = {(t.kind, t.by) for s in story.steps for t in s.taken if t.needed or t.by == "neither"}
    lead = {(c.who, c.measure, (c.low or 0) > 0) for c in story.steps[0].state}
    # Us being behind and them being ahead are the same thing.
    return taken, {(who if up else {"us": "them", "them": "us"}[who], what) for who, what, up in lead}


def middle(step):
    return np.mean([[p.path[-1].u, p.path[-1].v] for d in step.drawings for p in d.players], axis=0)


@pytest.mark.parametrize("name", STORIES)
def test_a_sentence_becomes_the_same_facts_and_a_drawing_of_the_same_place(name):
    sentence, wanted = STORIES[name]
    got = story_ask.read(sentence)
    print(got.model_dump_json(indent=1))
    assert facts(got) == facts(wanted) and not got.ignored
    first, drawn = (next(s for s in story.steps if s.drawings) for story in (got, wanted))
    assert 2 <= len(first.drawings) and np.hypot(*(middle(first) - middle(drawn))) < 0.2
