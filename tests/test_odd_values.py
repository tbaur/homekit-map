# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Odd stored values neither hang nor crash the tool. Placeholder data only."""

from __future__ import annotations

import io
import math
import plistlib
import sqlite3
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from homekit_map.cli import main
from homekit_map.decode import decode_target, render_value
from homekit_map.events import sun_text
from homekit_map.predicate import _root
from homekit_map.query import _shortcut_text
from tests.fixture import build_store


def expanding_archive(levels: int) -> bytes:
    """Each object names the next one twice, so the resolved tree doubles at every level."""
    objects: list[object] = ["$null"]
    for index in range(levels):
        objects.append(
            {
                "$class": plistlib.UID(levels + 1),
                "NSSubpredicates": [plistlib.UID(index + 2), plistlib.UID(index + 2)],
                "NSCompoundPredicateType": 1,
            }
        )
    objects[-1] = {"leaf": 1}
    objects.append({"$classname": "NSCompoundPredicate"})
    archive = {"$archiver": "NSKeyedArchiver", "$top": {"root": plistlib.UID(1)}, "$objects": objects}
    return plistlib.dumps(archive, fmt=plistlib.FMT_BINARY)


def opack_double(value: float) -> bytes:
    return b"\x36" + struct.pack("<d", value)


class ExpandingArchiveTests(unittest.TestCase):
    def test_an_archive_that_expands_too_far_is_not_read(self) -> None:
        # 16 levels name 2**16 nodes from under 700 bytes.
        self.assertIsNone(_root(expanding_archive(16)))

    def test_a_small_shared_archive_still_reads(self) -> None:
        resolved = _root(expanding_archive(4))
        self.assertIsInstance(resolved, dict)


class ShortcutTests(unittest.TestCase):
    def test_a_shortcut_that_contains_itself_is_read_once(self) -> None:
        # One array, object 0, whose two elements are both object 0.
        objects = bytes([0xA2, 0x00, 0x00])
        trailer = struct.pack(">6xBBQQQ", 1, 1, 1, 0, 8 + len(objects))
        data = b"bplist00" + objects + bytes([8]) + trailer
        self.assertEqual(_shortcut_text(data), "")

    def test_shared_strings_are_still_found(self) -> None:
        data = plistlib.dumps({"steps": [{"name": "Outlet A"}, {"name": "Lamp"}]}, fmt=plistlib.FMT_BINARY)
        self.assertEqual(sorted(_shortcut_text(data).splitlines()), ["Lamp", "Outlet A", "name", "name", "steps"])


class NumberTests(unittest.TestCase):
    def test_nan_and_infinity_are_shown(self) -> None:
        self.assertEqual(render_value(math.nan), "nan")
        self.assertEqual(render_value(math.inf, units="celsius"), "inf°C")
        self.assertEqual(render_value(-math.inf), "-inf")
        self.assertEqual(decode_target(opack_double(math.nan)), "nan")

    def test_an_infinite_offset_counts_as_none(self) -> None:
        self.assertEqual(sun_text("sunset", math.inf), "sunset")
        self.assertEqual(sun_text("sunrise", "1e999"), "sunrise")

    def test_a_scene_action_with_a_nan_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "core.sqlite"
            build_store(database)
            connection = sqlite3.connect(database)
            try:
                connection.execute("UPDATE ZMKFACTION SET ZTARGETVALUE = ? WHERE Z_PK = 2", (opack_double(math.nan),))
                connection.commit()
            finally:
                connection.close()
            output = io.StringIO()
            with redirect_stdout(output):
                status = main(["search", "scene", "Away", "--db", str(database)])
            self.assertEqual(status, 0)
            self.assertIn("target=nan", output.getvalue())


if __name__ == "__main__":
    unittest.main()
