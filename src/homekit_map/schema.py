# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Read a HomeKit snapshot without writing it.

CoreData assigns Z_ENT numbers and junction-table names when it creates the
store. Those numbers differ across macOS versions, so they are read from the
file being queried.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from homekit_map.errors import SnapshotError
from homekit_map.paths import ACCOUNT_HOMEKIT_DIR, LIVE_HOMEKIT_DIR, is_live

ACTION_CLASS_LABELS = {
    "MKFAppleMediaAccessoryPowerAction": "media power",
    "MKFCharacteristicWriteAction": "write",
    "MKFMatterCommandAction": "matter command",
    "MKFMediaPlaybackAction": "media playback",
    "MKFNaturalLightingAction": "adaptive lighting",
    "MKFShortcutAction": "shortcut",
}

TRIGGER_OWNED = "HMActionSetTypeTriggerOwned"
USER_SCENE = "HMActionSetTypeUserDefined"

# Every accessory has an information service, and HAP accessories a protocol
# service. The Home app shows neither as a tile.
HIDDEN_SERVICE_TYPES = frozenset(
    {
        bytes.fromhex("0000003E0000100080000026BB765291"),
        bytes.fromhex("000000A20000100080000026BB765291"),
    }
)

EVENT_CLASS_LABELS = {
    "MKFCalendarEvent": "calendar",
    "MKFCharacteristicEvent": "characteristic",
    "MKFCharacteristicRangeEvent": "range",
    "MKFCharacteristicValueEvent": "value",
    "MKFDurationEvent": "duration",
    "MKFLocationEvent": "location",
    "MKFPresenceEvent": "presence",
    "MKFSignificantTimeEvent": "sun",
    "MKFMatterAttributeEvent": "matter attribute",
    "MKFMatterAttributeValueEvent": "matter value",
}

TRIGGER_CLASS_LABELS = {
    "MKFEventTrigger": "event",
    "MKFTimerTrigger": "timer",
}

_REQUIRED_CLASSES = (
    "MKFCharacteristicWriteAction",
    "MKFShortcutAction",
    "MKFEventTrigger",
    "MKFTimerTrigger",
    "MKFActionSet",
)


@dataclass(frozen=True)
class MediaLink:
    """The table that links a media playback action to each speaker it controls."""

    table: str
    accessory_column: str
    action_column: str


@dataclass(frozen=True)
class StoreSchema:
    """Ids and the trigger-to-action-set link for one snapshot."""

    classes: dict[str, int]
    action_labels: dict[int, str]
    event_labels: dict[int, str]
    trigger_labels: dict[int, str]
    junction: str
    action_column: str
    trigger_column: str
    media: MediaLink | None = None

    def label(self, kind: str, entity_id: int | None) -> str:
        if entity_id is None:
            return "unknown"
        tables = {
            "action": self.action_labels,
            "event": self.event_labels,
            "trigger": self.trigger_labels,
        }
        return tables[kind].get(entity_id, f"ent_{entity_id}")


def quote_ident(name: str) -> str:
    """Quote a CoreData identifier. Reject names this store would not use."""
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
    if not name.startswith("Z") or any(char not in allowed for char in name):
        raise SnapshotError(f"The database has a name in it that homekit-map didn't expect: {name}")
    return '"' + name + '"'


def table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    """Column names of a table, or an empty set when the table is missing."""
    return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({quote_ident(table)})")}


def column_exists(connection: sqlite3.Connection, table: str, column: str) -> bool:
    return column in table_columns(connection, table)


def column_or_null(columns: set[str], alias: str, column: str) -> str:
    """A column for a SELECT, or NULL when this snapshot's table does not have it."""
    return f"{alias}.{column}" if column in columns else "NULL"


def numbered_columns(columns: AbstractSet[str], base: str) -> list[str]:
    """base1, base2, and so on in number order, then base itself, as far as the table has them.

    CoreData keeps every subclass in one table and gives each subclass that
    points at the same kind of row its own numbered column. How many there
    are, and which number each subclass gets, differs between stores.
    """
    pattern = re.compile(rf"^{re.escape(base)}(\d+)$")
    numbered = sorted((int(found[1]), name) for name in columns if (found := pattern.match(name)))
    names = [name for _number, name in numbered]
    if base in columns:
        names.append(base)
    return names


def first_column(alias: str, names: list[str]) -> str:
    """The first of these columns that is not NULL, for a SELECT. NULL when there are none."""
    quoted = [f"{alias}.{quote_ident(name)}" for name in names]
    if not quoted:
        return "NULL"
    if len(quoted) == 1:
        return quoted[0]
    return f"COALESCE({', '.join(quoted)})"


def model_key(model: object, pk: object) -> str:
    """HomeKit's model id, which survives a rename, else the row id."""
    if isinstance(model, bytes) and model:
        return model.hex()
    return f"pk:{pk}"


def table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def one_line(value: object) -> str:
    """Text with each line break turned into a space.

    A name never needs a line break. One inside a name would print as a
    separate line of the report, which could pass for a line the tool wrote.
    """
    return " ".join(str(value).splitlines())


def text_or_none(value: object) -> str | None:
    """Text on one line and stripped, or None when the value is missing or blank."""
    if value is None:
        return None
    text = one_line(value).strip()
    return text or None


def is_active(value: object) -> bool:
    """HomeKit leaves ZACTIVE empty on some triggers. Only an explicit 0 is disabled."""
    return value is None or bool(value)


def open_readonly(path: Path) -> sqlite3.Connection:
    """Open a snapshot read-only. Refuse the live HomeKit directory."""
    if path.is_symlink():
        raise SnapshotError(f"{path} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    try:
        resolved = path.expanduser().resolve(strict=True)
    except FileNotFoundError as exc:
        raise SnapshotError(
            f"There's no snapshot at {path}. "
            "To make one in data/, run bin/homekit-map backup from the homekit-map folder."
        ) from exc
    if is_live(resolved, LIVE_HOMEKIT_DIR, ACCOUNT_HOMEKIT_DIR):
        raise SnapshotError(
            "That's HomeKit's live database, and homekit-map only opens copies of it. "
            "Use the snapshot in data/core.sqlite."
        )
    connection = sqlite3.connect(_readonly_uri(resolved), uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    query_only = connection.execute("PRAGMA query_only").fetchone()
    if query_only is None or query_only[0] != 1:
        connection.close()
        raise SnapshotError("SQLite didn't keep the snapshot read-only, so homekit-map stopped.")
    return connection


def load_schema(connection: sqlite3.Connection) -> StoreSchema:
    """Read entity ids and the action-set junction from this snapshot."""
    try:
        rows = connection.execute("SELECT Z_ENT, Z_NAME FROM Z_PRIMARYKEY").fetchall()
    except sqlite3.OperationalError as exc:
        raise SnapshotError("This file isn't a HomeKit snapshot.") from exc
    classes = {str(row["Z_NAME"]): int(row["Z_ENT"]) for row in rows}
    missing = [name for name in _REQUIRED_CLASSES if name not in classes]
    if missing:
        raise SnapshotError(
            "This snapshot doesn't have everything homekit-map needs. Missing: " + ", ".join(missing)
        )
    junction, action_column, trigger_column = _junction(connection)
    return StoreSchema(
        classes=classes,
        action_labels=_labels(classes, ACTION_CLASS_LABELS),
        event_labels=_labels(classes, EVENT_CLASS_LABELS),
        trigger_labels=_labels(classes, TRIGGER_CLASS_LABELS),
        junction=junction,
        action_column=action_column,
        trigger_column=trigger_column,
        media=_media_link(connection),
    )


def _labels(classes: dict[str, int], names: dict[str, str]) -> dict[int, str]:
    return {
        classes[class_name]: label
        for class_name, label in names.items()
        if class_name in classes
    }


def _junction(connection: sqlite3.Connection) -> tuple[str, str, str]:
    tables = [
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'Z_%TRIGGERS_'"
        )
    ]
    matches: list[tuple[str, str, str]] = []
    for name in tables:
        columns = [
            str(row[1])
            for row in connection.execute(f"PRAGMA table_info({quote_ident(name)})")
        ]
        action_columns = [column for column in columns if "ACTIONSET" in column]
        trigger_columns = [
            column
            for column in columns
            if "TRIGGER" in column and "ACTIONSET" not in column
        ]
        if len(action_columns) == 1 and len(trigger_columns) == 1:
            matches.append((name, action_columns[0], trigger_columns[0]))
    if len(matches) != 1:
        found = ", ".join(tables) if tables else "none"
        raise SnapshotError(f"Couldn't find how this snapshot connects automations to their actions. Tables: {found}")
    return matches[0]


def _media_link(connection: sqlite3.Connection) -> MediaLink | None:
    """Find the accessory-to-media-action table. CoreData numbers its name per store."""
    found: list[MediaLink] = []
    for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'Z\\_%ACTIONMEDIAPLAYBACKS\\_' ESCAPE '\\'"
    ):
        name = str(row[0])
        columns = [str(item[1]) for item in connection.execute(f"PRAGMA table_info({quote_ident(name)})")]
        accessories = [column for column in columns if column.endswith("ACCESSORIES_")]
        actions = [column for column in columns if column.endswith("ACTIONMEDIAPLAYBACKS_")]
        if len(accessories) == 1 and len(actions) == 1:
            found.append(MediaLink(name, accessories[0], actions[0]))
    return found[0] if len(found) == 1 else None


def _readonly_uri(path: Path) -> str:
    quoted = quote(str(path), safe="/")
    return f"file://{quoted}?mode=ro"
