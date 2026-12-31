"""Command line: one command per pipeline step."""

import argparse
import sys
from pathlib import Path


def main() -> None:
    # Tables and bars are drawn with characters a Windows console can't encode by default.
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="ghostline", description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)
    for name, text in (
        ("profile", "measure what the feeds contain"),
        ("clean", "write the cleaned Parquet tables"),
        ("windows", "cut the clean games into overlapping windows"),
        ("train", "train the encoder on simulated sketches"),
        ("embed", "turn every window into a vector with the trained encoder"),
        ("tune", "try settings for the simple search on validation games"),
        ("evaluate", "compare the two searches on simulated sketches"),
        ("grading-pack", "export mixed, unlabelled results to grade by eye"),
        ("grade", "score your grades and say which search is better"),
        ("scoreboard", "score game-state search: facts right, play found, play kept"),
        ("approaches", "cut out teams' dragon approaches for labelling"),
        ("labels", "compare two sets of behaviour labels"),
        ("behaviour", "measure dragon intervals and test movement rules with missing observations"),
        ("strategy", "learn and name team movement patterns in dragon windows"),
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("--series", type=int, help="use this many series, spread over leagues and years")
    steps.add_parser("demo", help="write a few made-up games, to try the viewer without the real data")
    behaviour = steps.add_parser("behaviour-trial", help="cluster search windows and compare behaviour classifiers")
    behaviour.add_argument("--series", type=int)
    inputs = behaviour.add_mutually_exclusive_group()
    inputs.add_argument("--checkpoint", type=Path, help="frozen v16 model.pt")
    inputs.add_argument("--geometry-only", action="store_true", help="run without encoder weights")
    review = steps.add_parser("behaviour-review", help="prepare a blind local review or grade downloaded answers")
    review.add_argument("--series", type=int)
    review.add_argument("--geometry-only", action="store_true")
    review.add_argument("--answers", type=Path)
    check = steps.add_parser("tactic-review", help="make a local page to check back-offs by eye, or score your answers")
    check.add_argument("--series", type=int)
    check.add_argument("--answers", type=Path, help="the file the page downloaded")
    art = steps.add_parser("art", help="fetch Riot's map, navigation and champion assets for the viewer")
    art.add_argument("--navigation-only", action="store_true", help="fetch only the hypothetical movement grids")
    serve = steps.add_parser("serve", help="open the games in the viewer, on this computer only")
    serve.add_argument("--port", type=int, default=8000)
    which = serve.add_mutually_exclusive_group()
    which.add_argument("--series", type=int, help="show the small sample with this many series")
    which.add_argument("--demo", action="store_true", help="show the made-up games")
    trial = steps.add_parser("trial", help="train encoder versions and compare them on validation games")
    trial.add_argument("versions", nargs="*", help="names from config.toml, or nothing for all that are missing")
    trial.add_argument("--mix", action="store_true", help="try adding one trained version to the simple search")
    trial.add_argument("--lengths", action="store_true", help="score one trained version on sketches of the wrong length")
    trial.add_argument("--all-games", action="store_true", help="time one trained version over every game, and check it for champion bias")
    trial.add_argument("--test", action="store_true", help="score one chosen version on the test games")
    trial.add_argument("--series", type=int, help="use this many series, spread over leagues and years")
    progress = steps.add_parser("progress", help="watch the encoder trials as they run")
    progress.add_argument("--once", action="store_true", help="print it once instead of updating")
    progress.add_argument("--series", type=int, help="watch the trials on the small sample")
    find = steps.add_parser("search", help="find moments that look like a sketch")
    find.add_argument("sketch", type=Path, help="sketch JSON file")
    find.add_argument("-k", type=int, default=10, help="how many moments to show")
    find.add_argument("--series", type=int, help="search the small sample with this many series")
    tactics = steps.add_parser("tactics", help="build searchable tactics or show their definitions")
    tactics.add_argument("--series", type=int, help="use the small sample with this many series")
    tactics.add_argument("--catalog", action="store_true", help="print the tactic and component definitions")
    question = steps.add_parser("ask", help="find plays with a sentence via OpenRouter or a local JSON query")
    source = question.add_mutually_exclusive_group(required=True)
    source.add_argument("sentence", nargs="?", help="description to send to OpenRouter")
    source.add_argument("--query", type=Path, metavar="PATH", help="search a strict JSON query offline")
    question.add_argument("-k", type=int, default=10, help="how many moments to show in each group")
    question.add_argument("--series", type=int, help="search the small sample with this many series")
    question.add_argument("--search", choices=("labels", "story"), help="how a sentence is searched, instead of [ask].search in config.toml")
    tell = steps.add_parser("find", help="find plays by a story file: facts, and drawings in order")
    tell.add_argument("story", type=Path, help="story JSON file, such as those in stories/")
    tell.add_argument("-k", type=int, default=10, help="how many moments to show")
    tell.add_argument("--rank-by", choices=("embeddings", "distances", "shuffled"), help="instead of the setting in config.toml")
    tell.add_argument("--split", choices=("train", "validation", "test"), help="only these games")
    tell.add_argument("--series", type=int, help="search the small sample with this many series")
    hurt = steps.add_parser("damage", help="learn how much damage players took from each other, so sentences about fighting can be ranked")
    hurt.add_argument("--series", type=int, help="estimate for the small sample with this many series, with the full model")
    vectors = steps.add_parser("vectors", help="embed every window ahead of time, so searches don't wait. It can be stopped and resumed")
    vectors.add_argument("--series", type=int, help="use the small sample with this many series")
    marks = steps.add_parser("story-review", help="make a local page to mark results by eye, or score your answers")
    marks.add_argument("--series", type=int, help="use the small sample with this many series")
    marks.add_argument("--answers", type=Path, help="the file the page downloaded")
    marks.add_argument("--searches", action="store_true", help="compare the language model's searches with the hand-written ones and the old search. Costs money once")
    marks.add_argument("--only", help='only the sentences starting with these, such as "06,07"')
    args = parser.parse_args()

    if args.step == "profile":
        from ghostline import profile

        profile.run(args.series)
    elif args.step == "clean":
        from ghostline import clean

        clean.run(args.series)
    elif args.step == "windows":
        from ghostline import windows

        windows.run(args.series)
    elif args.step == "demo":
        from ghostline import demo

        demo.run()
    elif args.step == "art":
        from ghostline import art

        art.fetch_navigation() if args.navigation_only else art.run()
    elif args.step == "serve":
        from ghostline.api.app import serve as start

        start("demo" if args.demo else args.series, args.port)
    elif args.step == "search":
        from ghostline import search

        search.run(args.sketch, args.k, args.series)
    elif args.step == "tactics":
        from ghostline import tactics

        tactics.run(args.series, args.catalog)
    elif args.step == "ask":
        from ghostline import ask, config

        if args.query is None and (args.search or config.load()["ask"]["search"]) == "story":
            from ghostline import story_ask, story_search

            try:
                wanted = story_ask.read(args.sentence)
            except (ask.AskError, ValueError) as error:
                raise SystemExit(str(error)) from None
            story_search.run(wanted, args.k, args.series)
            return
        query = args.sentence
        if args.query is not None:
            try:
                query = ask.parse_query(args.query.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as error:
                question.error(str(error))
        ask.run(query, args.k, args.series)
    elif args.step == "find":
        from ghostline import story, story_search

        try:
            wanted = story.parse(args.story.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            tell.error(str(error))
        story_search.run(wanted, args.k, args.series, args.rank_by, args.split)
    elif args.step == "story-review":
        from ghostline import story_review

        if args.answers:
            story_review.grade(args.series, args.answers)
        else:
            story_review.pack(args.series, args.only, args.searches)
    elif args.step == "damage":
        from ghostline import damage

        damage.run(args.series)
    elif args.step == "vectors":
        from ghostline import story_rank

        story_rank.prepare(args.series)
    elif args.step == "progress":
        from ghostline import progress as view

        view.run(args.series, args.once)
    elif args.step == "trial":
        from ghostline import trials

        checks = {"mix": trials.mixes, "lengths": trials.lengths, "all_games": trials.all_games, "test": trials.final}
        if chosen := [run for flag, run in checks.items() if getattr(args, flag)]:
            if len(args.versions) != 1 or len(chosen) != 1:
                parser.error("a check needs exactly one version, and one check at a time")
            chosen[0](args.versions[0], args.series)
        else:
            trials.run(args.versions, args.series)
    elif args.step == "scoreboard":
        from ghostline import scoreboard

        scoreboard.run(args.series)
    elif args.step == "behaviour-review":
        from ghostline import behaviour_grade

        if args.answers:
            behaviour_grade.grade(args.series, args.geometry_only, args.answers)
        else:
            behaviour_grade.pack(args.series, args.geometry_only)
    elif args.step == "tactic-review":
        from ghostline import tactic_review

        if args.answers:
            tactic_review.grade(args.series, args.answers)
        else:
            tactic_review.pack(args.series)
    elif args.step == "behaviour-trial":
        from ghostline import behaviour_trial

        behaviour_trial.run(args.series, args.checkpoint, args.geometry_only)
    elif args.step == "strategy":
        from ghostline import strategy

        strategy.run(args.series)
    elif args.step == "behaviour":
        from ghostline import behaviour_data

        behaviour_data.run(args.series)
    elif args.step in ("approaches", "labels"):
        from ghostline import approaches

        (approaches.extract if args.step == "approaches" else approaches.score)(args.series)
    elif args.step in ("train", "embed"):
        from ghostline import encoder

        (encoder.train if args.step == "train" else encoder.embed)(args.series)
    elif args.step in ("grading-pack", "grade"):
        from ghostline import grading

        (grading.pack if args.step == "grading-pack" else grading.grade)(args.series)
    else:
        from ghostline import evaluate

        (evaluate.tune if args.step == "tune" else evaluate.run)(args.series)
