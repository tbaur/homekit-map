# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""diff orders saved versions by time and names the one it uses. Placeholder data only."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from homekit_map.backup import snapshot
from homekit_map.diff import diff_current, format_versions
from homekit_map.errors import SnapshotError
from tests.fixture import build_store


class VersionOrderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.current = self.root / "data" / "core.sqlite"
        build_store(self.current)
        self.versions = self.current.parent / "versions"
        self.versions.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def save(self, name: str, room: str = "Zone One") -> None:
        path = self.versions / f"{name}.sqlite"
        shutil.copyfile(self.current, path)
        connection = sqlite3.connect(path)
        try:
            connection.execute("UPDATE ZMKFROOM SET ZNAME = ?", (room,))
            connection.commit()
        finally:
            connection.close()

    def listed(self) -> list[str]:
        return format_versions(self.current).splitlines()[1:]

    def test_a_numbered_name_sorts_after_the_name_it_repeats(self) -> None:
        for name in ("20260101-000000Z", "20260101-000000Z-10", "20260101-000000Z-2"):
            self.save(name)
        self.assertEqual(
            self.listed(),
            ["  20260101-000000Z", "  20260101-000000Z-2", "  20260101-000000Z-10", "  current"],
        )

    def test_diff_compares_the_newest_version_by_time(self) -> None:
        self.save("20260101-000000Z", room="Zone Two")
        self.save("20260101-000000Z-2", room="Zone Three")
        self.save("20260101-000000Z-10", room="Zone One")
        self.assertEqual(diff_current(self.current, []), "compared: 20260101-000000Z-10 -> current\nno changes\n")

    def test_a_local_time_name_sorts_by_the_moment_it_names(self) -> None:
        # Older versions named the file in local time. One hour before a UTC
        # name, in this Mac's zone, must sort first however the text compares.
        utc_name = "20260601-120000Z"
        moment = datetime.strptime(utc_name, "%Y%m%d-%H%M%SZ").replace(tzinfo=UTC)
        local_name = datetime.fromtimestamp(moment.timestamp() - 3600).strftime("%Y%m%d-%H%M%S")
        self.save(utc_name)
        self.save(local_name)
        self.assertEqual(self.listed(), [f"  {local_name}", f"  {utc_name}", "  current"])

    def test_a_name_that_is_not_a_time_sorts_by_its_file_time(self) -> None:
        self.save("20260101-000000Z")
        self.save("before-upgrade")
        os.utime(self.versions / "before-upgrade.sqlite", (0, 0))
        self.assertEqual(self.listed(), ["  before-upgrade", "  20260101-000000Z", "  current"])

    def test_current_is_accepted_as_a_stamp(self) -> None:
        self.save("20260101-000000Z", room="Zone Two")
        self.assertEqual(
            diff_current(self.current, ["20260101-000000Z", "current"]),
            diff_current(self.current, ["20260101-000000Z"]),
        )
        self.assertIn("compared: current -> 20260101-000000Z", diff_current(self.current, ["current", "20260101"]))

    def test_without_a_snapshot_diff_says_to_run_backup_first(self) -> None:
        self.current.unlink()
        with self.assertRaisesRegex(SnapshotError, "no current snapshot at core.sqlite. Run backup first"):
            diff_current(self.current, [])

    def test_a_stamp_that_matches_two_versions_says_so(self) -> None:
        self.save("20260101-000000Z")
        self.save("20260102-000000Z")
        with self.assertRaisesRegex(SnapshotError, "matches more than one version: 20260101-000000Z, 20260102-000000Z"):
            diff_current(self.current, ["202601"])

    def test_backup_names_a_version_in_utc(self) -> None:
        live = self.root / "live" / "core.sqlite"
        build_store(live)
        dest = self.root / "fresh" / "core.sqlite"
        dest.parent.mkdir()
        snapshot(live, dest)
        mode, archived = snapshot(live, dest)
        self.assertEqual(mode, "same")
        assert archived is not None
        self.assertRegex(archived.name, re.compile(r"^\d{8}-\d{6}Z\.sqlite$"))
        expected = datetime.fromtimestamp(dest.stat().st_mtime, tz=UTC).strftime("%Y%m%d-%H%M%SZ")
        self.assertEqual(archived.stem, expected)


if __name__ == "__main__":
    unittest.main()
