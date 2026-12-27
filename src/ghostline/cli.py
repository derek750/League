"""Command line: one command per pipeline step."""

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(prog="ghostline", description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)
    for name, text in (
        ("profile", "measure what the feeds contain"),
        ("clean", "write the cleaned Parquet tables"),
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("--series", type=int, help="use this many series, spread over leagues and years")
    args = parser.parse_args()

    if args.step == "profile":
        from ghostline import profile

        profile.run(args.series)
    elif args.step == "clean":
        from ghostline import clean

        clean.run(args.series)
