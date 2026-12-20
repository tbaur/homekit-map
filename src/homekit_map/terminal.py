# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Write text to the terminal so the names in it cannot control the terminal.

Names come from the snapshot. A person, an app, or an accessory's own firmware
can set them, so a name can hold any character. An escape sequence in a name
could move the cursor, rewrite earlier lines, change the window title, or on
some terminals send keystrokes. Bidirectional controls could make a line read
in a different order than it is stored, and an invisible character could make
two different names look the same. Every such character is written as a
visible escape, such as ``\\x1b`` or ``\\u202e``, instead. Line breaks inside
a name are already folded into spaces when the name is read.
"""

from __future__ import annotations

import sys
from typing import TextIO

# Characters that reorder the text around them when a terminal displays it.
_BIDI_CONTROLS = frozenset(
    {0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)},
)
# Line and paragraph separators, which some terminals treat as line breaks.
_SEPARATORS = frozenset({0x2028, 0x2029})
# Characters that take no space, so two names that look the same could differ:
# soft hyphen, zero-width space, word joiner, and byte order mark. The joiners
# U+200C and U+200D stay, because scripts and emoji need them.
_INVISIBLE = frozenset({0x00AD, 0x200B, 0x2060, 0xFEFF})


def _unsafe(code: int) -> bool:
    if code < 0x20 or 0x7F <= code <= 0x9F:
        return code != 0x0A
    return code in _BIDI_CONTROLS or code in _SEPARATORS or code in _INVISIBLE


def printable(text: str) -> str:
    """The text with every character that could control a terminal escaped. Newlines stay."""
    if not any(_unsafe(ord(char)) for char in text):
        return text
    parts: list[str] = []
    for char in text:
        code = ord(char)
        if not _unsafe(code):
            parts.append(char)
        elif code <= 0xFF:
            parts.append(f"\\x{code:02x}")
        else:
            parts.append(f"\\u{code:04x}")
    return "".join(parts)


def out(text: str, stream: TextIO | None = None) -> None:
    """Write a report to standard output."""
    (stream or sys.stdout).write(printable(text))


def say(message: str) -> None:
    """Write one status or error line to standard error."""
    sys.stderr.write(printable(message) + "\n")
