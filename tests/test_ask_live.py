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


def during(kind, by="us"):
    return ("meanwhile", kind, by)


def there(who, area, low, high=None, role=None):
    return ("present", who, role, area, low, high)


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

# Sentences that need the components to combine: "then", "while", where players are and fights.
# Each lists every reading that finds the same plays. The first is the most direct one.
COMBINED = {
    "we backed off from dragon while staying grouped, then took baron": [
        ([{did("back_off"), did("grouped")}, {took("baron")}], set(), False)],
    "backed off from dragon while they took it": [([{did("back_off"), during("dragon", "them")}], set(), False)],
    "we took dragon while two of them were bot": [([{took("dragon"), there("them", "bot", 2)}], set(), False)],
    "fought at dragon, then took baron while 2k ahead": [
        ([{did("fight")}, {took("baron"), ("state", *has("us", "gold_lead", 2000, None))}], set(), False)],
    "we contested baron with only three": [([{did("contest", at="baron"), there("us", "baron", 3, 3)}], set(), False)],
    # Backing off only means nobody had just died. Someone can still die late in it.
    "backed off baron without losing anyone, then they took it": [
        ([{did("back_off", at="baron"), did("no_losses", at="baron")}, {took("baron", "them")}], set(), False)],
    "four of us grouped mid, then took a tower": [([{there("us", "mid", 4, high)}, {took("tower")}], set(), False) for high in (None, 4)],
    "they were forced off dragon after losing someone and we took it": [
        ([{did("forced_retreat", "them")}, {took("dragon")}], set(), False)],
    "took dragon without their jungler there": [([{took("dragon"), there("them", "dragon", 0, 0, "jungle")}], set(), False)],
    "we set up at baron before it spawned while a player up": [
        ([{did("setup", at="baron"), did("before_spawn", at="baron")}], {has("us", "alive_lead", 1, None)}, False)],
    "we backed off from dragon then took a tower while they were at baron": [
        ([{did("back_off")}, {took("tower"), there("them", "baron", low)}], set(), False) for low in (1, 2, 3)],
    "enemy spread out at dragon while we closed on them": [
        ([{did(how, "them"), did("closing")}], set(), False) for how in ("spreading", "scattered")],
    "we backed off from dragon while T1 warded our jungle, then took top tower": [
        ([{did("back_off")}, {took("tower")}], set(), True)],
    "we give up baron and they get it": [([{did("back_off", at="baron")}, {took("baron", "them")}], set(), False)],
    "set up around dragon with five and secured it": [
        ([{did("setup"), there("us", "dragon", 5, high)}, {took("dragon")}], set(), False) for high in (5, None)],
    "they walked away from dragon while we destroyed an inhibitor": [
        ([{did("back_off", "them"), during("inhibitor")}], set(), False)],
    "contested dragon and then gave it to them": [
        ([{did("contest")}, *middle, {took("dragon", "them")}], set(), False) for middle in ((), ({did("back_off")},))],
    "fought at baron while their top laner was top, then we took it": [
        ([{did("fight", at="baron"), there("them", "top", 1, high, "top")}, {took("baron")}], set(), False) for high in (None, 1)],
    "our support was bot when we took baron": [
        ([{took("baron"), there("us", "bot", 1, high, "support")}], set(), False) for high in (None, 1)],
    "three of them mid, then they took our inhibitor": [
        ([{there("them", "mid", 3, high)}, {took("inhibitor", "them")}], set(), False) for high in (None, 3)],
    "backed off from baron while a player down": [
        ([{did("back_off", at="baron")}], {has("us", "alive_lead", None, high)}, False) for high in (-1,)] + [
        ([{did("back_off", at="baron")}], {has("us", "alive_lead", -1, -1)}, False)],
    "we used ultimates at dragon without losing anyone": [([{did("used_ultimates"), did("no_losses")}], set(), False)],
    "pulled away from dragon together and then took herald": [
        ([how, {took("herald")}], set(), False)
        for how in ({did("coordinated_retreat")}, {did("back_off"), did("grouped")}, {did("fall_back"), did("grouped")},
                    {did("back_off"), did("cohesion_steady")})],
    "they took dragon while our jungler was in our base": [
        ([{took("dragon", "them"), there("us", "own_base", 1, high, "jungle")}], set(), False) for high in (None, 1)],
    "Fnatic back off from dragon and we take it": [([{did("back_off", "them")}, {took("dragon")}], set(), True)],
}  # fmt: skip


def plain(query):
    steps = [
        {(a.who, a.did, a.at) for a in s.actions} | {(t.kind, t.by) for t in s.taken}
        | {("meanwhile", t.kind, t.by) for t in s.meanwhile}
        | {("present", p.who, p.role, p.area, p.low, p.high) for p in s.present}
        | {("state", c.who, c.measure, c.low, c.high) for c in s.state if i}
        for i, s in enumerate(query.steps)
    ]  # fmt: skip
    # The first step starts when the play does, so its state means the same on either.
    first = query.steps[0].state if query.steps else []
    state = {(c.who, c.measure, c.low, c.high) for c in [*query.state, *first]}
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


@pytest.mark.parametrize("sentence", COMBINED)
def test_components_are_combined_as_a_coach_means_them(sentence):
    steps, state, _, ignored = plain(ask.read(sentence))
    assert (steps, state, ignored) in COMBINED[sentence]


@pytest.mark.parametrize("name,sentence", [
    ("partial_turn", "we made a partial turn at dragon"),
    ("closing_and_grouping", "we grouped up while closing on opponents at dragon"),
    ("contest_disengage_trade", "enemy on three drakes, we contest dragon then disengage then trade dragon for Baron"),
])
def test_tree_queries(name, sentence):
    path = Path(__file__).parents[1] / "queries" / f"{name}.json"
    assert plain(ask.read(sentence)) == plain(ask.parse_query(path.read_text()))
