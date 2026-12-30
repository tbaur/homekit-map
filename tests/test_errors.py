# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Common failures print one short message and set the exit status. Placeholder data only."""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from homekit_map.backup import snapshot
from homekit_map.cli import main
from tests.fixture import build_store

ROOT = Path(__file__).resolve().parents[1]
AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


class ErrorMessageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.live = self.root / "live" / "core.sqlite"
        build_store(self.live)

    def tearDown(self) -> None:
        for folder in self.root.rglob("*"):
            if folder.is_dir() and not folder.is_symlink():
                os.chmod(folder, 0o700)
        if self.live.exists():
            os.chmod(self.live, 0o600)
        self._tmp.cleanup()

    def run_cli(self, *words: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = main(list(words))
        self.assertNotIn("Traceback", stderr.getvalue())
        return status, stdout.getvalue(), stderr.getvalue()

    def test_a_backup_without_a_wal_file_does_not_say_that_one_is_unchanged(self) -> None:
        self.assertFalse(self.live.with_name("core.sqlite-wal").exists())
        status, _, stderr = self.run_cli(
            "backup", "--source", str(self.live), "--dest", str(self.root / "data" / "core.sqlite")
        )
        self.assertEqual(status, 0)
        self.assertIn("there's no -wal file", stderr)
        self.assertIn("The backup didn't change the database it copied.", stderr)
        self.assertNotIn("its -wal file", stderr)

    def test_a_file_that_is_not_sqlite(self) -> None:
        text = self.root / "notes.txt"
        text.write_text("not a database\n" * 200)
        status, stdout, stderr = self.run_cli("search", "Outlet", "--db", str(text))
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Couldn't read the snapshot", stderr)

    def test_a_damaged_version_file(self) -> None:
        dest = self.root / "data" / "core.sqlite"
        dest.parent.mkdir()
        snapshot(self.live, dest)
        versions = dest.parent / "versions"
        versions.mkdir(exist_ok=True)
        (versions / "20240101-000000.sqlite").write_bytes(b"SQLite format 3\x00" + b"\xff" * 4080)
        status, _, stderr = self.run_cli("diff", "20240101-000000", "--db", str(dest))
        self.assertEqual(status, 1)
        self.assertIn("Couldn't read the snapshot", stderr)

    def test_a_destination_under_a_file(self) -> None:
        blocker = self.root / "file.txt"
        blocker.write_text("x")
        status, _, stderr = self.run_cli("backup", "--source", str(self.live), "--dest", str(blocker / "core.sqlite"))
        self.assertEqual(status, 1)
        self.assertIn("Couldn't write the snapshot", stderr)

    @unittest.skipIf(AS_ROOT, "root can write to a read-only folder")
    def test_an_unwritable_destination_is_not_a_full_disk_access_problem(self) -> None:
        data = self.root / "data"
        data.mkdir()
        os.chmod(data, 0o500)
        status, _, stderr = self.run_cli("backup", "--source", str(self.live), "--dest", str(data / "core.sqlite"))
        self.assertEqual(status, 1)
        self.assertIn("Couldn't write the snapshot", stderr)
        self.assertNotIn("Full Disk Access", stderr)

    @unittest.skipIf(AS_ROOT, "root can read a file with no permissions")
    def test_an_unreadable_source_asks_for_full_disk_access(self) -> None:
        os.chmod(self.live, 0)
        dest = self.root / "data" / "core.sqlite"
        status, _, stderr = self.run_cli("backup", "--source", str(self.live), "--dest", str(dest))
        self.assertEqual(status, 2)
        self.assertIn("Full Disk Access", stderr)

    @unittest.skipIf(AS_ROOT, "root can write to a read-only folder")
    def test_an_export_that_cannot_be_written(self) -> None:
        locked = self.root / "locked"
        locked.mkdir()
        os.chmod(locked, 0o500)
        status, _, stderr = self.run_cli("extract", "--db", str(self.live), "--output", str(locked / "export.json"))
        self.assertEqual(status, 1)
        self.assertIn("Couldn't finish", stderr)

    def test_control_c_stops_quietly(self) -> None:
        with patch("homekit_map.cli._print_search", side_effect=KeyboardInterrupt):
            status, _, stderr = self.run_cli("search", "Outlet", "--db", str(self.live))
        self.assertEqual(status, 130)
        self.assertEqual(stderr, "Stopped.\n")

    def test_a_closed_pipe_prints_no_error(self) -> None:
        # The read end is closed before the tool starts, so its first write fails,
        # as it does when `head` has already exited.
        read_end, write_end = os.pipe()
        os.close(read_end)
        try:
            result = subprocess.run(
                [str(ROOT / "bin" / "homekit-map"), "search", "accessory", "Outlet", "--db", str(self.live)],
                stdout=write_end,
                stderr=subprocess.PIPE,
                check=False,
                timeout=60,
            )
        finally:
            os.close(write_end)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
