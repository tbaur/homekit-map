# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Names cannot control the terminal, and line breaks in names stay on one line. Placeholder data only."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from homekit_map.cli import main
from homekit_map.schema import one_line, text_or_none
from homekit_map.terminal import printable
from tests.fixture import build_store

# A title change and a screen clear, as a hostile accessory firmware might name itself.
HOSTILE = "Outlet\x1b]0;title\x07\x1b[2J A"
# A right-to-left override, which makes the rest of the line display reversed.
REVERSED = "Zone\u202e One"


def _raw_controls(text: str) -> list[str]:
    """Characters that a terminal would act on rather than show."""
    return [
        char
        for char in text
        if (ord(char) < 0x20 and char != "\n") or 0x7F <= ord(char) <= 0x9F or char in "\u202e\u2028\u2029"
    ]


class PrintableTests(unittest.TestCase):
    def test_plain_text_is_unchanged(self) -> None:
        text = "Outlet A\n  Zone One  Example Strip\n"
        self.assertIs(printable(text), text)

    def test_escape_sequences_are_shown_not_run(self) -> None:
        self.assertEqual(printable(HOSTILE), "Outlet\\x1b]0;title\\x07\\x1b[2J A")

    def test_every_c0_and_c1_control_but_newline_is_escaped(self) -> None:
        controls = "".join(chr(code) for code in [*range(0x20), *range(0x7F, 0xA0)])
        shown = printable(controls)
        self.assertEqual(_raw_controls(shown), [])
        self.assertEqual(shown.count("\n"), 1)
        self.assertIn("\\x0d", shown)
        self.assertIn("\\x09", shown)
        self.assertIn("\\x9b", shown)
        self.assertIn("\\x7f", shown)

    def test_bidirectional_controls_and_separators_are_escaped(self) -> None:
        self.assertEqual(printable(REVERSED), "Zone\\u202e One")
        self.assertEqual(printable("a\u2066b\u2069c\u2028d\u2029e\u200ff"), "a\\u2066b\\u2069c\\u2028d\\u2029e\\u200ff")

    def test_invisible_characters_are_shown(self) -> None:
        self.assertEqual(printable("La\u200bmp\u00ad\u2060\ufeff"), "La\\u200bmp\\xad\\u2060\\ufeff")

    def test_emoji_and_accents_are_kept(self) -> None:
        # The joiner, U+200D, holds the family emoji together. It cannot control a terminal.
        text = "Caf\u00e9 \U0001f468\u200d\U0001f469\u200d\U0001f467 Lamp"
        self.assertEqual(printable(text), text)


class OneLineTests(unittest.TestCase):
    def test_line_breaks_become_spaces(self) -> None:
        self.assertEqual(one_line("Outlet A\nZone One\r\nLamp\u2028Strip"), "Outlet A Zone One Lamp Strip")

    def test_text_or_none_keeps_names_on_one_line(self) -> None:
        self.assertEqual(text_or_none("  Outlet\nA  "), "Outlet A")
        self.assertIsNone(text_or_none("\n \r\n"))
        self.assertIsNone(text_or_none(None))


class CommandOutputTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.database = self.root / "core.sqlite"
        build_store(self.database)
        connection = sqlite3.connect(self.database)
        try:
            connection.execute("UPDATE ZMKFACCESSORY SET ZCONFIGUREDNAME = ? WHERE Z_PK = 4", (HOSTILE,))
            connection.execute("UPDATE ZMKFROOM SET ZNAME = ? WHERE Z_PK = 1", (REVERSED,))
            connection.execute("UPDATE ZMKFACCESSORY SET ZCONFIGUREDNAME = ? WHERE Z_PK = 1", ("Outlet A\nFake line",))
            connection.commit()
        finally:
            connection.close()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *words: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = main(list(words))
        return status, stdout.getvalue(), stderr.getvalue()

    def test_search_escapes_names(self) -> None:
        for words in (["accessory", "Outlet"], ["room", "Zone"], ["unused"], ["day"], ["Outlet"]):
            with self.subTest(words=words):
                status, stdout, _ = self.run_cli("search", *words, "--db", str(self.database))
                self.assertEqual(status, 0)
                self.assertEqual(_raw_controls(stdout), [])
        _, accessories, _ = self.run_cli("search", "accessory", "Outlet", "--db", str(self.database))
        self.assertIn("Outlet\\x1b]0;title\\x07\\x1b[2J A", accessories)
        self.assertIn("Zone\\u202e One", accessories)

    def test_a_line_break_in_a_name_stays_on_its_line(self) -> None:
        _, stdout, _ = self.run_cli("search", "accessory", "Fake", "--db", str(self.database))
        self.assertIn("Outlet A Fake line", stdout)
        self.assertFalse(any(line.startswith("Fake line") for line in stdout.splitlines()))

    def test_error_messages_escape_paths(self) -> None:
        missing = self.root / "gone\x1b[2J" / "core.sqlite"
        status, stdout, stderr = self.run_cli("search", "Outlet", "--db", str(missing))
        self.assertNotEqual(status, 0)
        self.assertEqual(stdout, "")
        self.assertEqual(_raw_controls(stderr), [])
        self.assertIn("gone\\x1b[2J", stderr)

    def test_export_keeps_the_name_and_lets_json_escape_it(self) -> None:
        output = self.root / "export.json"
        status, _, stderr = self.run_cli("extract", "--db", str(self.database), "--output", str(output))
        self.assertEqual(status, 0)
        self.assertEqual(_raw_controls(stderr), [])
        raw = output.read_text(encoding="utf-8")
        self.assertEqual(_raw_controls(raw), [])
        document = json.loads(raw)
        names = {item["configuredName"] for item in document["accessories"] if isinstance(item, dict)}
        self.assertIn(HOSTILE, names)
        self.assertIn("Outlet A Fake line", names)


if __name__ == "__main__":
    unittest.main()
