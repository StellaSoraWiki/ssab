# SPDX-License-Identifier: CC0-1.0

"""Shared command-line parsing for write-capable entry points.

Every entry point that can write to the wiki plans by default and
writes only with --apply. Parsing is strict: --help prints usage and
exits, and an unknown argument is an error, so a typo can never start
a live run. The wiki_writes flag is a kill switch that overrides
--apply.
"""

import argparse


def apply_parser(description):
    """Return a parser with the shared --apply flag."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write to the wiki (default: plan only, no wiki writes)",
    )
    return parser


def writes_enabled(args, wiki_writes):
    """Return True only when --apply is given and writes are allowed."""
    return bool(args.apply and wiki_writes)
