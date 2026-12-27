"""Command line: one command per pipeline step."""

import argparse
from pathlib import Path


def main() -> None:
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
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("--series", type=int, help="use this many series, spread over leagues and years")
    trial = steps.add_parser("trial", help="train encoder versions and compare them on validation games")
    trial.add_argument("versions", nargs="*", help="names from config.toml, or nothing for all that are missing")
    trial.add_argument("--series", type=int, help="use this many series, spread over leagues and years")
    find = steps.add_parser("search", help="find moments that look like a sketch")
    find.add_argument("sketch", type=Path, help="sketch JSON file")
    find.add_argument("-k", type=int, default=10, help="how many moments to show")
    find.add_argument("--series", type=int, help="search the small sample with this many series")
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
    elif args.step == "search":
        from ghostline import search

        search.run(args.sketch, args.k, args.series)
    elif args.step == "trial":
        from ghostline import trials

        trials.run(args.versions, args.series)
    elif args.step in ("train", "embed"):
        from ghostline import encoder

        (encoder.train if args.step == "train" else encoder.embed)(args.series)
    else:
        from ghostline import evaluate

        steps = {"tune": evaluate.tune, "evaluate": evaluate.run, "grading-pack": evaluate.export_grading, "grade": evaluate.grade}
        steps[args.step](args.series)
