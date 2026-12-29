"""Does the language model read coaches' sentences correctly? This costs money, so it is off by default.

Switch it on with GHOSTLINE_LIVE=1. It sends only hand-written sentences and the fixed instructions.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ghostline import ask

pytestmark = pytest.mark.skipif(os.environ.get("GHOSTLINE_LIVE") != "1", reason="costs money. Set GHOSTLINE_LIVE=1")


def did(what, who="us", at="dragon"):
    return (who, what, at)


def took(kind, by="us"):
    return (kind, by)


def has(who, measure, low, high):
    return (who, measure, low, high)


TRADE = [{did("back_off")}, {took("baron"), took("dragon", "them")}]
MUST = [  # the coach's own example and other ways to say it. All must be right.
    "back off from dragon and traded for baron",
    "we gave up dragon and traded it for baron",
    "backed off dragon, swapped it for baron",
    "left the dragon pit and took baron in exchange",
]

# sentence -> steps, state, (from, to), whether part of it can't be searched
SENTENCES = {
    **{sentence: (TRADE, set(), (None, None), False) for sentence in MUST},
    "backed off from dragon and took baron": ([{did("back_off")}, {took("baron")}], set(), (None, None), False),
    "they took dragon and we took baron": ([{took("dragon", "them"), took("baron")}], set(), (None, None), False),
    "we traded dragon for baron": ([{took("dragon", "them"), took("baron")}], set(), (None, None), False),
    "enemy backs off dragon and we take it": ([{did("back_off", "them")}, {took("dragon")}], set(), (None, None), False),
    "we hold dragon and then turn on them": ([{did("hold")}, {did("turn")}], set(), (None, None), False),
    "turned to fight at dragon": ([{did("turn")}], set(), (None, None), False),
    "we split up at dragon": ([{did("split")}], set(), (None, None), False),
    "set up at dragon and killed it": ([{did("setup")}, {took("dragon")}], set(), (None, None), False),
    "backed off dragon and nobody took it": ([{did("back_off")}, {took("dragon", "neither")}], set(), (None, None), False),
    "took baron then destroyed an inhibitor": ([{took("baron")}, {took("inhibitor")}], set(), (None, None), False),
    "herald into a tower": ([{took("herald")}, {took("tower")}], set(), (None, None), False),
    "they got a kill and then took dragon": ([{took("kill", "them")}, {took("dragon", "them")}], set(), (None, None), False),
    "either team takes atakhan": ([{took("atakhan", "either")}], set(), (None, None), False),
    "we back off dragon when the enemy is on three drakes": (
        [{did("back_off")}], {has("them", "elemental_drakes", 3, 3)}, (None, None), False),
    "took baron with at least two drakes": ([{took("baron")}], {has("us", "elemental_drakes", 2, None)}, (None, None), False),
    "took dragon while 2k gold behind": ([{took("dragon")}], {has("us", "gold_lead", None, -2000)}, (None, None), False),
    "took dragon with only four of us alive": ([{took("dragon")}], {has("us", "players_alive", 4, 4)}, (None, None), False),
    "they have baron and we have no towers down": (
        [], {has("them", "barons", 1, None), has("us", "towers_down", 0, 0)}, (None, None), False),
    "we take baron before 25 minutes": ([{took("baron")}], set(), (None, 25), False),
    "trade dragon for herald between 10 and 15 minutes": (
        [{took("dragon", "them"), took("herald")}], set(), (10, 15), False),
    "they back off dragon after 20 minutes": ([{did("back_off", "them")}], set(), (20, None), False),
    "backed off dragon through the jungle and took baron": (
        [{did("back_off")}, {took("baron")}], set(), (None, None), True),
    "T1 takes baron": ([{took("baron")}], set(), (None, None), True),
    "took dragon after sweeping the river wards": ([{took("dragon")}], set(), (None, None), True),
    "we held baron and then took it": ([{did("hold", at="baron")}, {took("baron")}], set(), (None, None), False),
    "good engages by the support": ([], set(), (None, None), True),
}  # fmt: skip


def plain(query):
    steps = [{(a.who, a.did, a.at) for a in s.actions} | {(t.kind, t.by) for t in s.taken} for s in query.steps]
    state = {(c.who, c.measure, c.low, c.high) for c in query.state}
    return steps, state, (query.from_minute, query.to_minute), bool(query.ignored)


def test_sentences_are_read_as_a_coach_means_them():
    assert len(SENTENCES) == 30
    with ThreadPoolExecutor(5) as pool:
        read = dict(zip(SENTENCES, pool.map(lambda s: plain(ask.read(s)), SENTENCES)))
    wrong = {s: read[s] for s in SENTENCES if read[s] != SENTENCES[s]}
    report = "\n".join(f"{s}\n  wanted {SENTENCES[s]}\n  got    {got}" for s, got in wrong.items())
    print(f"{len(SENTENCES) - len(wrong)} of {len(SENTENCES)} right\n{report}")
    assert not wrong.keys() & set(MUST), report
    lost = [s for s, got in wrong.items() if SENTENCES[s][3] and not got[3]]
    assert not lost, f"Part of these can't be searched, and nobody would be told: {lost}"
    assert len(wrong) <= 3, report


@pytest.mark.parametrize("name,sentence", [
    ("partial_turn", "we made a partial turn at dragon"),
    ("closing_and_grouping", "we grouped up while closing on opponents at dragon"),
    ("contest_disengage_trade", "enemy on three drakes, we contest dragon then disengage then trade dragon for Baron"),
])
def test_tree_queries(name, sentence):
    path = Path(__file__).parents[1] / "queries" / f"{name}.json"
    assert plain(ask.read(sentence)) == plain(ask.parse_query(path.read_text()))
