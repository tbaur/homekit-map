# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""A killed or failed backup never leaves a short or empty snapshot. Placeholder data only."""

from __future__ import annotations

import io
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from homekit_map import backup, paths
from homekit_map.backup import WORK_PREFIX, run_backup, snapshot
from homekit_map.errors import SnapshotError
from homekit_map.extract import write_catalog
from homekit_map.schema import open_readonly
from tests.fixture import build_store


def _tables(path: Path) -> list[str]:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return [str(row[0]) for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    finally:
        connection.close()


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class SnapshotSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.live = self.root / "live" / "core.sqlite"
        build_store(self.live)
        self.data = self.root / "data"
        self.data.mkdir()
        self.dest = self.data / "core.sqlite"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def change_live(self) -> None:
        connection = sqlite3.connect(self.live)
        try:
            connection.execute("UPDATE ZMKFROOM SET ZNAME = 'Zone Two'")
            connection.commit()
        finally:
            connection.close()

    def work_folders(self) -> list[Path]:
        return sorted(self.data.glob(f"{WORK_PREFIX}*"))

    def test_a_journal_left_by_a_killed_run_cannot_empty_the_snapshot(self) -> None:
        snapshot(self.live, self.dest)
        self.change_live()
        # A run killed in the middle of a write leaves a hot rollback journal
        # next to its copy. Older versions named that copy core.sqlite.partial.
        partial = self.data / "core.sqlite.partial"
        child = (
            "import os, sqlite3, sys\n"
            "path = sys.argv[1]\n"
            "open(path, 'wb').close()\n"
            "c = sqlite3.connect(path)\n"
            "c.execute('BEGIN IMMEDIATE')\n"
            "c.execute('CREATE TABLE t(x)')\n"
            "c.executemany('INSERT INTO t VALUES (?)', [(b'x' * 4000,)] * 500)\n"
            "os._exit(9)\n"
        )
        subprocess.run([sys.executable, "-I", "-c", child, str(partial)], check=False, timeout=60)
        self.assertTrue((self.data / "core.sqlite.partial-journal").exists())

        mode, archived = snapshot(self.live, self.dest)

        self.assertEqual(mode, "bytes")
        self.assertIsNotNone(archived)
        self.assertIn("ZMKFROOM", _tables(self.dest))
        connection = open_readonly(self.dest)
        try:
            self.assertEqual(connection.execute("SELECT ZNAME FROM ZMKFROOM").fetchone()[0], "Zone Two")
        finally:
            connection.close()
        self.assertEqual(sorted(path.name for path in self.data.iterdir()), ["core.sqlite", "versions"])

    def test_a_copy_with_no_tables_does_not_replace_the_snapshot(self) -> None:
        snapshot(self.live, self.dest)
        before = self.dest.read_bytes()
        empty = self.root / "empty" / "core.sqlite"
        empty.parent.mkdir()
        connection = sqlite3.connect(empty)
        connection.execute("PRAGMA user_version = 7")
        connection.close()

        with self.assertRaisesRegex(SnapshotError, "no tables"):
            snapshot(empty, self.dest)

        self.assertEqual(self.dest.read_bytes(), before)
        self.assertEqual(self.work_folders(), [])

    def test_an_interrupted_version_copy_leaves_no_version_file(self) -> None:
        snapshot(self.live, self.dest)
        self.change_live()
        before = self.dest.read_bytes()
        real_copy = backup.copy_bytes
        calls: list[Path] = []

        def copy_then_stop(source: Path, dest: Path) -> None:
            calls.append(dest)
            if len(calls) == 2:
                # The second copy is the version file. Stop half way, as Control-C would.
                with source.open("rb") as handle:
                    dest.write_bytes(handle.read(4096))
                raise KeyboardInterrupt
            real_copy(source, dest)

        with patch("homekit_map.backup.copy_bytes", side_effect=copy_then_stop), self.assertRaises(KeyboardInterrupt):
            snapshot(self.live, self.dest)

        self.assertEqual(len(calls), 2)
        self.assertEqual(list((self.data / "versions").iterdir()), [])
        self.assertEqual(self.dest.read_bytes(), before)
        self.assertEqual(self.work_folders(), [])

    def test_snapshot_folders_and_files_are_private(self) -> None:
        dest = self.root / "new" / "core.sqlite"
        with redirect_stderr(io.StringIO()):
            self.assertEqual(run_backup(self.live, dest), 0)
            self.change_live()
            self.assertEqual(run_backup(self.live, dest), 0)
        self.assertEqual(_mode(dest.parent), 0o700)
        self.assertEqual(_mode(dest.parent / "versions"), 0o700)
        self.assertEqual(_mode(dest), 0o600)
        for version in (dest.parent / "versions").iterdir():
            self.assertEqual(_mode(version), 0o600)

    def test_an_unchanged_snapshot_is_made_private_too(self) -> None:
        snapshot(self.live, self.dest)
        os.chmod(self.dest, 0o644)
        mode, _archived = snapshot(self.live, self.dest)
        self.assertEqual(mode, "same")
        self.assertEqual(_mode(self.dest), 0o600)

    def test_only_old_work_folders_are_cleared(self) -> None:
        stale = self.data / f"{WORK_PREFIX}stale"
        fresh = self.data / f"{WORK_PREFIX}fresh"
        for folder in (stale, fresh):
            folder.mkdir()
            (folder / "core.sqlite").write_bytes(b"partial")
        hours_ago = time.time() - 2 * 3600
        os.utime(stale, (hours_ago, hours_ago))

        snapshot(self.live, self.dest)

        self.assertFalse(stale.exists())
        self.assertTrue((fresh / "core.sqlite").exists())

    def test_files_that_are_not_the_tools_own_stay(self) -> None:
        others = [self.data / "download.zip.partial", self.data / "notes.partial-journal"]
        for other in others:
            other.write_bytes(b"not ours")
        legacy = self.data / "core.sqlite.partial-wal"
        legacy.write_bytes(b"ours")

        snapshot(self.live, self.dest)

        for other in others:
            self.assertEqual(other.read_bytes(), b"not ours")
        self.assertFalse(legacy.exists())

    def test_an_account_with_no_entry_falls_back_to_home(self) -> None:
        with patch("homekit_map.paths.pwd.getpwuid", side_effect=KeyError("getpwuid(): uid not found")):
            self.assertEqual(paths._account_home(), Path.home())

    def test_export_refuses_to_replace_a_snapshot(self) -> None:
        snapshot(self.live, self.dest)
        before = self.dest.read_bytes()
        with self.assertRaisesRegex(SnapshotError, "SQLite database"):
            write_catalog(self.dest, self.dest)
        self.assertEqual(self.dest.read_bytes(), before)

    def test_a_backup_of_another_database_never_replaces_the_live_one(self) -> None:
        # The live folder counts even when --source is somewhere else.
        other = self.root / "other" / "core.sqlite"
        build_store(other)
        before = self.live.read_bytes()
        for name in ("LIVE_HOMEKIT_DIR", "ACCOUNT_HOMEKIT_DIR"):
            for dest in (self.live, self.live.parent / "copy.sqlite", self.live.parent / "new" / "copy.sqlite"):
                with (
                    self.subTest(folder=name, dest=dest.relative_to(self.root)),
                    patch("homekit_map.backup.LIVE_HOMEKIT_DIR", self.root / "elsewhere"),
                    patch("homekit_map.backup.ACCOUNT_HOMEKIT_DIR", self.root / "elsewhere"),
                    patch(f"homekit_map.backup.{name}", self.live.parent),
                    redirect_stderr(io.StringIO()) as stderr,
                ):
                    self.assertEqual(run_backup(other, dest), 1)
                    self.assertIn("HomeKit's own folder", stderr.getvalue())
                    self.assertEqual(self.live.read_bytes(), before)
                    self.assertEqual([path.name for path in self.live.parent.iterdir()], ["core.sqlite"])

    def test_the_live_folder_under_the_accounts_home_is_refused(self) -> None:
        # HOME can point elsewhere. The live folder under the account's own home still counts.
        with (
            patch("homekit_map.schema.LIVE_HOMEKIT_DIR", self.root / "elsewhere"),
            patch("homekit_map.schema.ACCOUNT_HOMEKIT_DIR", self.live.parent),
            self.assertRaisesRegex(SnapshotError, "HomeKit's live database"),
        ):
            open_readonly(self.live)


if __name__ == "__main__":
    unittest.main()
