# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""A name that starts with a kind word, such as Room Sensor, is still found. Placeholder data only."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from homekit_map.cli import main
from tests.fixture import build_store


class KindWordTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.database = Path(self._tmp.name) / "core.sqlite"
        build_store(self.database)
        connection = sqlite3.connect(self.database)
        try:
            connection.execute("UPDATE ZMKFACCESSORY SET ZCONFIGUREDNAME = 'Room Sensor' WHERE Z_PK = 1")
            connection.execute("UPDATE ZMKFACCESSORY SET ZCONFIGUREDNAME = 'Day Lamp' WHERE Z_PK = 4")
            connection.execute("UPDATE ZMKFACCESSORY SET ZCONFIGUREDNAME = 'Unused Outlet' WHERE Z_PK = 3")
            connection.commit()
        finally:
            connection.close()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *words: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = main(["search", *words, "--db", str(self.database)])
        return status, stdout.getvalue(), stderr.getvalue()

    def test_a_name_that_starts_with_room(self) -> None:
        status, stdout, _ = self.run_cli("Room", "Sensor")
        self.assertEqual(status, 0)
        self.assertIn("accessories: 1", stdout)
        self.assertIn("Room Sensor", stdout)

    def test_a_name_that_starts_with_day(self) -> None:
        status, stdout, stderr = self.run_cli("Day", "Lamp")
        self.assertEqual(status, 0, stderr)
        self.assertIn("Day Lamp", stdout)

    def test_a_name_that_starts_with_unused(self) -> None:
        status, stdout, stderr = self.run_cli("Unused", "Outlet")
        self.assertEqual(status, 0, stderr)
        self.assertIn("Unused Outlet", stdout)

    def test_a_kind_word_still_limits_the_search(self) -> None:
        status, stdout, _ = self.run_cli("room", "Zone")
        self.assertEqual(status, 0)
        # A room report, not the summary of every kind of match.
        self.assertTrue(stdout.startswith("room: Zone One\n"), stdout)
        self.assertNotIn("automations: ", stdout)

    def test_a_misspelled_weekday_still_gets_the_hint(self) -> None:
        status, stdout, stderr = self.run_cli("day", "tuesdy")
        self.assertEqual(status, 1)
        self.assertEqual(stdout, "")
        self.assertIn("For a day, try tuesday", stderr)

    def test_unused_with_a_name_that_matches_nothing(self) -> None:
        status, _, stderr = self.run_cli("unused", "Nothing")
        self.assertEqual(status, 1)
        self.assertIn("run search unused on its own", stderr)


if __name__ == "__main__":
    unittest.main()
