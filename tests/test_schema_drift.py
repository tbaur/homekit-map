# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Stores whose action table has other numbered columns still read. Placeholder data only."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from homekit_map.cli import main
from homekit_map.diff import format_diff
from homekit_map.schema import first_column, numbered_columns, open_readonly
from tests.fixture import build_store


class NumberedColumnTests(unittest.TestCase):
    def test_numbered_columns_come_in_number_order_then_the_base(self) -> None:
        columns = {"ZACCESSORY10", "ZACCESSORY", "ZACCESSORY2", "ZACCESSORYX", "ZSERVICE", "ZACCESSORY1"}
        self.assertEqual(
            numbered_columns(columns, "ZACCESSORY"),
            ["ZACCESSORY1", "ZACCESSORY2", "ZACCESSORY10", "ZACCESSORY"],
        )

    def test_first_column_needs_two_columns_for_coalesce(self) -> None:
        self.assertEqual(first_column("a", []), "NULL")
        self.assertEqual(first_column("a", ["ZACCESSORY"]), 'a."ZACCESSORY"')
        self.assertEqual(first_column("a", ["ZACCESSORY1", "ZACCESSORY"]), 'COALESCE(a."ZACCESSORY1", a."ZACCESSORY")')


class SchemaDriftTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def store(self, name: str, *statements: str) -> Path:
        path = self.root / name / "core.sqlite"
        build_store(path)
        connection = sqlite3.connect(path)
        try:
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
        return path

    def run_cli(self, *words: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = main(list(words))
        return status, stdout.getvalue(), stderr.getvalue()

    def test_a_store_without_a_numbered_column_still_reads(self) -> None:
        database = self.store("fewer", "ALTER TABLE ZMKFACTION DROP COLUMN ZACCESSORY2")
        output = self.root / "export.json"
        for words in (
            ["search", "Lamp"],
            ["search", "unused"],
            ["search", "scene", "Away"],
            ["extract", "--output", str(output)],
        ):
            with self.subTest(words=words):
                status, _, stderr = self.run_cli(*words, "--db", str(database))
                self.assertEqual(status, 0, stderr)

    def test_a_store_with_an_extra_numbered_column_names_the_accessory(self) -> None:
        # The adaptive lighting action for Lamp points at Lamp through a fourth column.
        database = self.store(
            "more",
            "ALTER TABLE ZMKFACTION ADD COLUMN ZACCESSORY3 INTEGER",
            "UPDATE ZMKFACTION SET ZACCESSORY3 = ZACCESSORY2, ZACCESSORY2 = NULL WHERE Z_PK = 5",
        )
        status, stdout, _ = self.run_cli("search", "scene", "Away", "--db", str(database))
        self.assertEqual(status, 0)
        self.assertIn("    Lamp  adaptive lighting off\n", stdout)

    def test_diff_across_two_schemas(self) -> None:
        older = self.store("older", "ALTER TABLE ZMKFACTION DROP COLUMN ZACCESSORY2")
        newer = self.store("newer")
        first, second = open_readonly(older), open_readonly(newer)
        try:
            text = format_diff(first, second)
        finally:
            first.close()
            second.close()
        self.assertTrue(text.startswith("compared: previous -> current\n"))

    def test_diff_still_compares_names_when_automations_cannot_be_read(self) -> None:
        older = self.store("older", "ALTER TABLE ZMKFACTION DROP COLUMN ZACTIONSET")
        newer = self.store("newer", "UPDATE ZMKFROOM SET ZNAME = 'Zone Two'")
        first, second = open_readonly(older), open_readonly(newer)
        try:
            text = format_diff(first, second)
        finally:
            first.close()
            second.close()
        self.assertIn("renamed: Zone One -> Zone Two", text)


if __name__ == "__main__":
    unittest.main()
