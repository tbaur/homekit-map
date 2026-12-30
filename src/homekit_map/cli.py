# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Command line for backup, extract, and accessory queries."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

from homekit_map.about import describe, describe_name, format_report, has_matches, split_search
from homekit_map.backup import run_backup
from homekit_map.day import format_day, parse_weekday
from homekit_map.diff import diff_current, format_versions
from homekit_map.errors import SnapshotError, os_error_text
from homekit_map.extract import write_catalog
from homekit_map.gaps import format_unused
from homekit_map.paths import DEFAULT_SOURCE, default_export_path, default_snapshot_path
from homekit_map.schema import open_readonly
from homekit_map.terminal import out, say

_NOT_A_DAY = "Nothing matches that. For a day, try tuesday, weekdays, or weekends."

_SEARCH_FORMS = """\
search <name>
search day [tuesday]
search unused
search room <name>
search accessory <name>
search automation <name>
search scene <name>
search maker <name>
"""


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    argv = _rewrite_command(list(argv))
    parser = argparse.ArgumentParser(
        prog="homekit-map",
        description="A map of your HomeKit home. Back up its database, then ask questions about the copy.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_SEARCH_FORMS + "diff\ndiff versions\n",
    )
    sub = parser.add_subparsers(dest="command")

    backup = sub.add_parser("backup", help="Copy HomeKit's database to data/core.sqlite")
    backup.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    backup.add_argument("--dest", type=Path, default=None)

    search = sub.add_parser("search", help="Ask about a name, a day, or what nothing uses")
    _add_search_words(search)

    compared = sub.add_parser("diff", help="See what changed between snapshots. diff versions lists them")
    compared.add_argument("versions", nargs="*", help="The word versions, to list them, or the names of one or two versions.")
    compared.add_argument("--db", type=Path, default=None)

    extract = sub.add_parser("extract", help="Write every accessory, and what uses it, to data/export.json")
    extract.add_argument("--db", type=Path, default=None)
    extract.add_argument("--output", type=Path, default=None)

    if argv and not argv[0].startswith("-") and argv[0] not in sub.choices:
        parser.print_help()
        return 0

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        status = _run(args)
        # Flush here, so a reader that went away is handled below, not at exit.
        sys.stdout.flush()
        return status
    except SnapshotError as exc:
        say(str(exc))
        return 1
    except sqlite3.DatabaseError as exc:
        # Also a file that is not SQLite, or a damaged copy in data/versions/.
        say(f"Couldn't read the snapshot: {exc}")
        return 1
    except BrokenPipeError:
        # The reader went away, as `search ... | head` does. Python would print an
        # error when it flushes standard output at exit, so point it at /dev/null.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
        return 1
    except OSError as exc:
        say(f"Couldn't finish: {os_error_text(exc)}")
        return 1
    except KeyboardInterrupt:
        say("Stopped.")
        return 130


def _run(args: argparse.Namespace) -> int:
    if args.command == "backup":
        dest = args.dest if args.dest is not None else default_snapshot_path()
        return run_backup(args.source, dest)
    if args.command == "extract":
        return _extract(args.db, args.output)
    if args.command == "search":
        text = _search_text(args.name)
        if not text.strip():
            out(_SEARCH_FORMS)
            return 0
        return _print_search(args.db, text)
    if args.command == "diff":
        if args.versions == ["versions"]:
            out(format_versions(args.db))
            return 0
        out(diff_current(args.db, args.versions))
        return 0
    say(f"There's no command called {args.command}.")
    return 1


def _rewrite_command(argv: list[str]) -> list[str]:
    """Keep old names working. Help only shows backup, search, diff, and extract."""
    if not argv or argv[0].startswith("-"):
        return argv
    if argv[0] in {"about", "uses"}:
        return ["search", *argv[1:]]
    if argv[0] == "day":
        return ["search", "day", *argv[1:]]
    if argv[0] == "unused":
        return ["search", "unused", *argv[1:]]
    if argv[0] == "accessories":
        return ["search", "accessory", *argv[1:]]
    if argv[0] == "versions":
        return ["diff", "versions", *argv[1:]]
    return argv


def _database(path: Path | None) -> Path:
    return path if path is not None else default_snapshot_path()


def _add_search_words(parser: argparse.ArgumentParser, dest: str = "name") -> None:
    """Take every remaining word as one search. Quotes stay optional."""
    parser.add_argument(
        dest,
        nargs="*",
        help="What to search for. Most names don't need quotes.",
    )
    parser.add_argument("--db", type=Path, default=None)


def _search_text(words: list[str]) -> str:
    return " ".join(words)


def _extract(database: Path | None, output: Path | None) -> int:
    destination = output if output is not None else default_export_path()
    document = write_catalog(_database(database), destination)
    count = document["accessoryCount"]
    say(f"Wrote {destination.resolve()} ({count} accessories)")
    return 0


def _print_search(database: Path | None, name: str) -> int:
    kind, needle = split_search(name)
    if kind == "day":
        if needle.strip() and parse_weekday(needle) is None:
            # Not a weekday, so day may start a name, such as Day Lamp.
            return _print_name_or(database, name, _NOT_A_DAY)
        return _print_day(database, needle)
    if kind == "unused":
        if needle.strip():
            return _print_name_or(database, name, "Nothing matches that. To see what nothing uses, run search unused on its own.")
        return _print_query(database, format_unused)
    if not needle.strip():
        say("Add part of the name you're looking for.")
        return 1
    connection = open_readonly(_database(database))
    try:
        report = describe(connection, name)
    finally:
        connection.close()
    out(format_report(report))
    return 0


def _print_name_or(database: Path | None, name: str, message: str) -> int:
    """Print what matches name. When nothing does, print message and fail."""
    connection = open_readonly(_database(database))
    try:
        report = describe_name(connection, name)
    finally:
        connection.close()
    if not has_matches(report):
        say(message)
        return 1
    out(format_report(report))
    return 0


def _print_day(database: Path | None, text: str) -> int:
    weekday = None
    if text.strip():
        weekday = parse_weekday(text)
        if weekday is None:
            say(_NOT_A_DAY)
            return 1
    return _print_query(database, lambda connection: format_day(connection, weekday))


def _print_query(database: Path | None, render: Callable[[sqlite3.Connection], str]) -> int:
    connection = open_readonly(_database(database))
    try:
        text = render(connection)
    finally:
        connection.close()
    out(text)
    return 0
