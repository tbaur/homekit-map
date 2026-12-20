# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Timer offsets read unset date fields as 0, and search day groups presence. Placeholder data only."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

from homekit_map.cli import main
from homekit_map.decode import decode_clock, decode_offset
from tests.fixture import archive, build_store, clock_archive, kind

# NSDateComponents stores a field that is not set as NSIntegerMax.
UNSET = 2**63 - 1
# Seconds from 1970 to 2001-01-01, where Apple's reference dates start.
REFERENCE_EPOCH = 978307200
TIMER_TRIGGER = 21
EVENT_TRIGGER = 20
PRESENCE_EVENT = 95


def components(hour: int, minute: int) -> bytes:
    return archive({"$class": kind("NSDateComponents"), "NS.hour": hour, "NS.minute": minute})


class DecodeClockTests(unittest.TestCase):
    def test_unset_offset_fields_count_as_zero(self) -> None:
        self.assertEqual(decode_offset(components(UNSET, -30)), (0, -30))
        self.assertEqual(decode_offset(components(1, UNSET)), (1, 0))
        self.assertEqual(decode_offset(components(-UNSET, 15)), (0, 15))

    def test_a_time_of_day_needs_its_hour(self) -> None:
        # With no hour, the components match every hour, so there is no one time to show.
        self.assertIsNone(decode_clock(components(UNSET, 30)))
        self.assertIsNone(decode_clock(archive({"$class": kind("NSDateComponents"), "NS.minute": 30})))
        self.assertEqual(decode_clock(components(7, UNSET)), (7, 0))

    def test_a_set_clock_is_unchanged(self) -> None:
        self.assertEqual(decode_clock(clock_archive(7, 45)), (7, 45))

    def test_bytes_that_are_not_a_plist(self) -> None:
        self.assertIsNone(decode_clock(b"not a plist"))


class ScheduleTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.database = Path(self._tmp.name) / "core.sqlite"
        build_store(self.database)
        connection = sqlite3.connect(self.database)
        try:
            for column, kind_name in (("ZSIGNIFICANTEVENT", "TEXT"), ("ZSIGNIFICANTEVENTOFFSET", "BLOB"), ("ZFIREDATE", "REAL")):
                connection.execute(f"ALTER TABLE ZMKFTRIGGER ADD COLUMN {column} {kind_name}")
            connection.execute(
                "INSERT INTO ZMKFTRIGGER (Z_PK, Z_ENT, ZNAME, ZACTIVE, ZFIREDATE) VALUES (9, ?, 'Timer One', 1, 0)",
                (TIMER_TRIGGER,),
            )
            connection.execute(
                "INSERT INTO ZMKFTRIGGER (Z_PK, Z_ENT, ZNAME, ZACTIVE, ZSIGNIFICANTEVENT, ZSIGNIFICANTEVENTOFFSET) "
                "VALUES (10, ?, 'Timer Two', 1, 'sunset', ?)",
                (TIMER_TRIGGER, components(UNSET, -30)),
            )
            connection.execute(
                "INSERT INTO ZMKFTRIGGER (Z_PK, Z_ENT, ZNAME, ZACTIVE, ZSIGNIFICANTEVENT, ZSIGNIFICANTEVENTOFFSET) "
                "VALUES (11, ?, 'Timer Three', 1, 'sunrise', ?)",
                (TIMER_TRIGGER, components(1, UNSET)),
            )
            connection.execute("INSERT INTO Z_PRIMARYKEY VALUES (?, 'MKFPresenceEvent')", (PRESENCE_EVENT,))
            # Sorted by name these alternate: home, away, home.
            presence = (
                (20, "Arrive One", "HMPresenceEventTypeAtHome"),
                (21, "Back One", "HMPresenceEventTypeNotAtHome"),
                (22, "Come Two", "HMPresenceEventTypeAtHome"),
            )
            for pk, name, presence_type in presence:
                connection.execute(
                    "INSERT INTO ZMKFTRIGGER VALUES (?, ?, ?, ?, 1, 127, NULL, NULL, NULL)", (pk, EVENT_TRIGGER, name, name)
                )
                connection.execute(
                    "INSERT INTO ZMKFEVENT (Z_PK, Z_ENT, ZTRIGGER, ZPRESENCETYPE) VALUES (?, ?, ?, ?)",
                    (100 + pk, PRESENCE_EVENT, pk, presence_type),
                )
            connection.commit()
        finally:
            connection.close()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def day(self) -> str:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["search", "day", "--db", str(self.database)]), 0)
        return output.getvalue()

    def automation(self, name: str) -> str:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["search", "automation", name, "--db", str(self.database)]), 0)
        return output.getvalue()

    def test_a_timer_offset_with_an_unset_field(self) -> None:
        self.assertIn("  trigger:\n    30 minutes before sunset\n", self.automation("Timer Two"))
        self.assertIn("  trigger:\n    1 hour after sunrise\n", self.automation("Timer Three"))

    def test_timers_stay_off_the_schedule(self) -> None:
        # The recurrence is not read, so a one-time timer would look daily.
        self.assertNotIn("Timer", self.day())
        fire_time = datetime.fromtimestamp(REFERENCE_EPOCH).strftime("%H:%M")
        self.assertIn(f"  trigger:\n    {fire_time}\n", self.automation("Timer One"))

    def test_each_presence_heading_is_listed_once(self) -> None:
        text = self.day()
        self.assertEqual(text.count("  someone home\n"), 1)
        self.assertIn("  someone home\n    Arrive One [enabled]\n    Come Two [enabled]\n  nobody home\n    Back One", text)


if __name__ == "__main__":
    unittest.main()
