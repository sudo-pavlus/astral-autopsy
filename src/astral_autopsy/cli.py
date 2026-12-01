"""Command line entry point: ``python -m astral_autopsy <command> ...``.

Entertainment and educational project. Not financial advice. Paper trading only.

The CLI only orchestrates. Each subcommand registers itself through a ``_add_<name>`` function
that adds a subparser and sets ``func``; other modules' commands (``run``, ``build``) are added the
same way.
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path


def _cmd_sample(args: argparse.Namespace) -> int:
    from astral_autopsy.market import regenerate_sample

    written = regenerate_sample(Path(args.cache), Path(args.out))
    print(f"wrote {len(written)} files under {args.out}")
    return 0


def _add_sample(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "sample",
        help="regenerate the committed sample slice (development months only) from the cache zips",
    )
    p.add_argument("--cache", default="data/cache", help="cache root with raw/ and funding/ (default: data/cache)")
    p.add_argument("--out", default="data/sample", help="sample root to write (default: data/sample)")
    p.set_defaults(func=_cmd_sample)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m astral_autopsy",
        description="Astral Autopsy lab. Entertainment and education only; not financial advice.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log at DEBUG level")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_sample(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    return int(args.func(args))
