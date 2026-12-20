# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Errors that stop a command without changing the live HomeKit store."""


from __future__ import annotations


class SnapshotError(Exception):
    """The operation did not finish. The live HomeKit database was not written."""


def os_error_text(exc: OSError) -> str:
    """A short message for a failed file operation: what went wrong and on which path."""
    reason = exc.strerror or exc.__class__.__name__
    if exc.filename is None:
        return reason
    if exc.filename2 is not None:
        return f"{reason}: {exc.filename} -> {exc.filename2}"
    return f"{reason}: {exc.filename}"
