"""The page to mark results by eye, on made-up results."""

import json

import numpy as np
import polars as pl
import pytest

from ghostline import config, story as st, story_review as sr
from ghostline.story_search import Found
from test_story import LENGTH, AT_PIT, PAD, PIT, drawn, event, step, tell, took, world


def play(game="a", start=100, end=150, view=0):
    return Found(game, view, start, end, 0.5, [], 1.0)


def test_one_moment_found_twice_is_marked_once_and_counts_for_both():
    (both, other) = sr.gather({"embeddings": [play(), play("b")], "distances": [play(start=90, end=140)]})
    assert both["found_by"] == {"embeddings": 1, "distances": 1} and other["found_by"] == {"embeddings": 2}
    assert (both["start"], both["end"]) == (90, 150)
    assert len(sr.gather({"embeddings": [play()], "distances": [play(start=151, end=200)]})) == 2


def key(*found_by, stories="xy"):
    return [{"id": f"r{i}", "story": stories[i % len(stories)], "found_by": dict.fromkeys(f, 1)} for i, f in enumerate(found_by)]


A, B, C = sr.RANKINGS


def marks(**by):
    """Four marks for each ranking, two for each of two sentences."""
    found = key(*[[r] for r in sr.RANKINGS for _ in range(4)])
    return sr.compare({e["id"]: m for e, m in zip(found, [m for r in sr.RANKINGS for m in by[r]])}, found)


@pytest.mark.parametrize("a, b, c, decision", [
    (["useful"] * 4, ["partly"] * 4, ["not"] * 4, A),
    (["useful", "useful", "useful", "partly"], ["useful"] * 4, ["not"] * 4, B),
    (["useful"] * 4, ["useful"] * 4, ["not"] * 4, B),  # a tie keeps the simpler one
    (["partly"] * 4, ["not"] * 4, ["partly"] * 4, "rethink"),  # no better than a random order
])
def test_the_rules_fixed_beforehand_decide(a, b, c, decision):
    assert marks(**{A: a, B: b, C: c})["decision"] == decision


def test_embeddings_must_win_more_sentences_than_they_lose():
    found = key([A], [A], [B], [B], [C], [C])
    even = {"r0": "useful", "r1": "not", "r2": "not", "r3": "partly", "r4": "not", "r5": "not"}
    report = sr.compare(even, found)
    assert report["sentences"] == {"x": {A: 1, B: 0, C: 0}, "y": {A: 0, B: 0.5, C: 0}}
    assert report["decision"] == B  # 25 points ahead in all, but one sentence each


def test_not_being_able_to_tell_is_left_out_and_nothing_is_decided_early():
    found = key([A, B], [C])
    report = sr.compare({"r0": "unsure"}, found)
    assert report["rankings"][A] == {"marked": 0, "score": None, "useful": 0, "useful_range": None}
    assert report["decision"] == "unfinished"


@pytest.mark.parametrize("answers", [{}, [], {"r9": "useful"}, {"r0": "yes"}])
def test_answers_that_do_not_belong_are_refused(answers):
    with pytest.raises(ValueError):
        sr.compare(answers, key([A]))


def shown(view=0, **change):
    stories = world([event(320, "kill", target="r1"), event(350, "dragon", "B")], walks=[AT_PIT])
    acts = pl.DataFrame([(320, "kill", 6), (LENGTH + PAD, "kill", 0)], orient="row", schema=["row", "kind", "slot"])
    entry = {"id": "r001", "sentence": "take <dragon>", "game": "a", "view": view, "start": 300, "end": 350,
             "found_by": {A: 1}, "story": "secret_name"} | change  # fmt: skip
    return sr.moment(entry, stories, acts, [f"Champ{i}" for i in range(10)], 0, LENGTH - 1)


def test_a_moment_shows_what_happened_from_our_side():
    ours, theirs = shown(), shown(view=1)
    lead = config.load()["story"]["clip_lead_s"]
    assert ours["start"] == 300 - lead and len(ours["frames"]) == 50 + 2 * lead + 1
    assert ours["events"] == [(320, "Enemy jungle died"), (350, "We took dragon")]
    assert theirs["events"] == [(320, "Our jungle died"), (350, "They took dragon")]
    assert ours["champions"][0] == "Champ0" and theirs["champions"][0] == "Champ5"
    assert not {"found_by", "story", "game", "view"} & set(ours)


def test_a_player_stays_dead_while_nobody_is_seen():
    alive = np.ones((2 * (LENGTH + PAD), 10), bool)
    alive[320:335, 6] = False
    stories = world([event(320, "kill", target="r1")], hidden=[("a", 318, 340)], alive=alive)
    entry = {"id": "r001", "sentence": "s", "game": "a", "view": 0, "start": 300, "end": 350}
    page = sr.moment(entry, stories, pl.DataFrame([(320, "kill", 6)], orient="row", schema=["row", "kind", "slot"]), [None] * 10, 0, LENGTH - 1)
    assert [page["start"] + t for t, who in enumerate(page["dead"]) if who == [6]] == list(range(320, 335))


def test_a_clip_stays_inside_the_game_and_is_not_endless():
    assert shown(start=2, end=20)["start"] == 0
    assert len(shown(start=900, end=LENGTH - 1)["frames"]) == 99 + config.load()["story"]["clip_lead_s"] + 1
    assert len(shown(start=0, end=900)["frames"]) == sr.LONGEST + 1 < 900


def test_the_page_never_says_which_ranking_found_a_moment(tmp_path):
    sr.write_page(tmp_path / "index.html", [shown()])
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert not [w for w in (*sr.RANKINGS, "secret_name", "@DATA@", "@KEY@", "@GROUND@", "@ROLES@") if w in page]
    assert "<dragon>" not in page and r"\u003cdragon>" in page


def test_training_games_are_used_only_when_too_few_others_match(monkeypatch):
    events, story = [event(420, "dragon", "B")], tell(drawn(PIT), step(taken=[took("dragon")]))
    stories = world(events, events, walks=[AT_PIT])  # a is a training game, b a validation one
    rankers = {name: sr.story_search.story_rank.Shuffled(i) for i, name in enumerate(sr.RANKINGS)}
    games = lambda: {e["game"] for e in sr.pick(stories, rankers, {"s": ("text", story)}, 5, 1)}
    assert games() == {"a", "b"}
    monkeypatch.setattr(sr, "ENOUGH", 1)
    assert games() == {"b"}


def test_every_sentence_has_a_story():
    root = config.ROOT / "stories"
    wanted = sr.load_stories(root)
    assert set(wanted) == {p.stem for p in root.glob("*.json")} and len({text for text, _ in wanted.values()}) == len(wanted)
    assert json.dumps(list(wanted)) and np.all([len(text) <= config.load()["ask"]["longest"] for text, _ in wanted.values()])


def test_comments_are_read_with_the_marks_and_older_answers_still_work():
    found = [e | {"sentence": "take dragon"} for e in key([A], [B])]
    given = {"marks": {"r0": "useful"}, "comments": {"r1": "nobody was caught"}, "sentences": {"take dragon": "good"}}
    assert sr.read_answers(given, found) == ({"r0": "useful"}, {"r1": "nobody was caught"}, {"take dragon": "good"})
    assert sr.read_answers({"r0": "useful"}, found) == ({"r0": "useful"}, {}, {})
    for wrong in ({"comments": {"r9": "?"}}, {"sentences": {"other": "?"}}, {"comments": ["r0"]}):
        with pytest.raises(ValueError, match="don't belong"):
            sr.read_answers({"marks": {}} | wrong, found)


def test_grading_prints_the_comments(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sr, "folder", lambda *_: tmp_path)
    (tmp_path / "key.json").write_text(json.dumps([e | {"sentence": "take dragon"} for e in key([A], [B])]))
    given = {"marks": {"r0": "useful"}, "comments": {"r1": "nobody was caught"}, "sentences": {"take dragon": "good"}}
    (tmp_path / "given.json").write_text(json.dumps(given))
    sr.grade(None, tmp_path / "given.json")
    told = capsys.readouterr().out
    assert "In all: good" in told and "r1 (not marked): nobody was caught" in told
    assert json.loads((tmp_path / "answers.json").read_text()) == given


def test_some_sentences_can_be_picked():
    wanted = {"06_a": 1, "07_b": 2, "10_c": 3}
    assert list(sr.chosen(wanted, "06, 10")) == ["06_a", "10_c"] and sr.chosen(wanted, None) == wanted
    with pytest.raises(SystemExit, match="99"):
        sr.chosen(wanted, "99")


def test_the_page_says_which_tower_fell():
    places = pl.DataFrame({"kind": ["tower"], "side": [0], "row": [340], "u": [0.9], "v": [0.3], "name": ["outer bot tower"]})
    stories = world([event(340, "tower", "B", target="red-turret-bot-1")], places=places)
    acts = pl.DataFrame(schema={"row": pl.Int64, "kind": pl.String, "slot": pl.Int64})
    said = lambda view: sr.moment({"id": "r1", "sentence": "s", "game": "a", "view": view, "start": 300, "end": 350}, stories, acts, [None] * 10, 0, LENGTH - 1)["events"]  # noqa: E731
    assert said(0) == [(340, "We destroyed their outer bot tower")] and said(1) == [(340, "They destroyed our outer bot tower")]


def searched(*found_by, tried=sr.SEARCHES):
    return [e | {"tried": list(tried), "sentence": "s"} for e in key(*found_by, stories="x")]


@pytest.mark.parametrize("new, old, decision", [(5, 4, "switch"), (4, 5, "stay"), (4, 4, "even")])
def test_the_searches_are_compared_by_all_the_places_they_could_fill(new, old, decision):
    """All results are useful, but one search found fewer."""
    found = searched(*[["read"]] * new, *[["labels"]] * old)
    report = sr.compare({e["id"]: "useful" for e in found}, found)
    assert report["decision"] == decision and report["rankings"]["read"]["points"] == new
    assert report["rankings"]["labels"]["places"] == config.load()["story"]["review_top"]


def test_a_mark_from_an_earlier_round_is_kept(tmp_path):
    entry = lambda i, **change: {"id": i, "sentence": "s", "story": "x", "game": "a", "view": 0, "start": 100, "end": 150} | change  # noqa: E731
    for name, mark in (("r_round1", "not"), ("r_round2", "useful")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "key.json").write_text(json.dumps([entry("r7")]))
        (tmp_path / name / "answers.json").write_text(json.dumps({"marks": {"r7": mark}} if name.endswith("2") else {"r7": mark}))
    entries = [entry("r1", start=105), entry("r2", start=120), entry("r3", view=1), entry("r4", sentence="t"), entry("r5", game="b")]
    sr.carry_over(entries, sorted(tmp_path.glob("r_round*")))
    assert [e.get("marked") for e in entries] == ["useful", None, None, None, None]
    found = [e | {"found_by": {"read": 1}, "tried": ["read", "labels"]} for e in entries[:2]]
    report = sr.compare({"r2": "not"}, found)
    assert report["moments"] == 1 and report["rankings"]["read"]["score"] == 0.5


def test_a_sentence_is_read_once(tmp_path, monkeypatch):
    from ghostline import ask, story_ask

    read = []
    answer = lambda way: lambda text: read.append((way, text)) or st.Story(steps=[], from_minute=None, to_minute=None, ignored=[])  # noqa: E731
    monkeypatch.setattr(ask, "read", answer("old"))
    monkeypatch.setattr(story_ask, "read", answer("new"))
    sr.read_all(tmp_path, {"x": "take dragon"})
    sr.read_all(tmp_path, {"x": "take dragon"})
    assert sorted(read) == [("new", "take dragon"), ("old", "take dragon")]
    sr.read_all(tmp_path, {"x": "take baron"})
    assert len(read) == 4
