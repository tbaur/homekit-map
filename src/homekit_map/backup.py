# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Copy the live HomeKit database without writing it.

The live file is opened read-only, and only when its -wal file already
exists. Opening a WAL database that has no -wal file makes SQLite create
that file, so that case is a byte copy instead. The snapshot is written
outside the live folder. A later backup may replace the snapshot. It
cannot replace the live database.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import sqlite3
import stat
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from homekit_map.errors import SnapshotError, os_error_text
from homekit_map.paths import ACCOUNT_HOMEKIT_DIR, LIVE_HOMEKIT_DIR, default_snapshot_path, is_live, is_within
from homekit_map.terminal import say

COPY_CHUNK = 1024 * 1024
SQLITE_MAGIC = b"SQLite format 3\x00"
# Each backup builds its copy in a fresh private folder next to the snapshot,
# so no file a killed run left behind, such as a rollback journal, can touch it.
WORK_PREFIX = ".homekit-map-work-"
# A work folder this old belongs to a run that was killed, not one in progress.
STALE_WORK_SECONDS = 3600
# Older versions built the copy next to the snapshot, as core.sqlite.partial,
# where SQLite could leave these files beside it.
LEGACY_PARTIAL_SUFFIXES = (".partial", ".partial-journal", ".partial-wal", ".partial-shm")


def sqlite_readonly_uri(path: Path) -> str:
    """Build a file URI that asks SQLite to open this path read-only."""
    quoted = quote(str(path), safe="/")
    return f"file://{quoted}?mode=ro"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(COPY_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def assert_regular_database(source: Path) -> None:
    info = source.lstat()
    if stat.S_ISLNK(info.st_mode):
        raise SnapshotError(f"{source} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    if not stat.S_ISREG(info.st_mode):
        raise SnapshotError(f"{source} isn't a file.")
    if info.st_size < len(SQLITE_MAGIC):
        raise SnapshotError(f"{source} is too small to be a SQLite database.")
    with source.open("rb") as handle:
        magic = handle.read(len(SQLITE_MAGIC))
    if magic != SQLITE_MAGIC:
        raise SnapshotError(f"{source} isn't a SQLite database.")


def assert_outside_live(path: Path, source_folder: Path) -> None:
    """Nothing is written in HomeKit's folder, or in the folder that holds the source.

    The two differ when --source is somewhere else, and both have to count.
    """
    if is_live(path, LIVE_HOMEKIT_DIR, ACCOUNT_HOMEKIT_DIR):
        raise SnapshotError(
            f"{path} is in HomeKit's own folder, and homekit-map never writes there. "
            "Use --dest to save the snapshot somewhere else."
        )
    if is_within(path, source_folder):
        raise SnapshotError(
            f"{path} is in the same folder as the database being copied, and homekit-map never writes there. "
            "Use --dest to save the snapshot somewhere else."
        )


def assert_destination_allowed(source: Path, dest: Path) -> None:
    """The snapshot must stay outside HomeKit's folder and the folder that holds the source."""
    if dest.is_symlink():
        raise SnapshotError(f"{dest} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    parent = dest.parent
    if not parent.is_dir():
        raise SnapshotError(f"There's no folder at {parent}.")
    if parent.is_symlink():
        raise SnapshotError(f"{parent} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    if dest.exists() and not dest.is_file():
        raise SnapshotError(f"Can't save the snapshot to {dest}, because that isn't a file.")

    live_dir = source.resolve().parent
    dest_resolved = parent.resolve() / dest.name
    source_resolved = source.resolve()
    if dest_resolved == source_resolved:
        raise SnapshotError("The snapshot can't replace the database it's copied from. Use --dest to save it somewhere else.")
    assert_outside_live(dest_resolved, live_dir)


def unlink_snapshot(path: Path, source: Path) -> None:
    """Delete a file this tool created. Refuse if it is in the live folder."""
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink():
        raise SnapshotError(f"{path} is a symlink, so homekit-map won't delete it.")
    resolved = path.resolve()
    live_dir = source.resolve().parent
    if is_live(resolved, LIVE_HOMEKIT_DIR, ACCOUNT_HOMEKIT_DIR) or is_within(resolved, live_dir):
        raise SnapshotError(f"{resolved} belongs to HomeKit, so homekit-map won't delete it.")
    path.unlink()


def flush_file(path: Path) -> None:
    """Wait until the file's bytes are on disk, so a crash cannot leave a renamed but empty file."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        # On macOS only F_FULLFSYNC asks the drive to write its cache out.
        # Some file systems do not support it, and then fsync is the best there is.
        full_fsync = getattr(fcntl, "F_FULLFSYNC", None)
        if full_fsync is None:
            os.fsync(fd)
        else:
            try:
                fcntl.fcntl(fd, full_fsync)
            except OSError:
                os.fsync(fd)
    finally:
        os.close(fd)


def flush_folder(path: Path) -> None:
    """Write a folder's entries to disk, so a rename in it survives a crash."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private_folder(path: Path) -> None:
    """Create a folder only this user can open, or make an existing one so."""
    if path.is_symlink():
        raise SnapshotError(f"{path} is a symlink, and homekit-map doesn't follow those. Replace it with a real folder.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def write_all(fd: int, chunk: bytes) -> None:
    view = memoryview(chunk)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise SnapshotError("Couldn't write the snapshot.")
        view = view[written:]


def copy_bytes(source: Path, dest: Path) -> None:
    """Read source once and write dest. Both opens refuse to follow a symlink."""
    source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(source_fd)
        if not stat.S_ISREG(info.st_mode):
            raise SnapshotError(f"{source} isn't a file.")
        dest_fd = os.open(dest, os.O_WRONLY | os.O_NOFOLLOW)
        try:
            while True:
                chunk = os.read(source_fd, COPY_CHUNK)
                if not chunk:
                    break
                write_all(dest_fd, chunk)
        finally:
            os.close(dest_fd)
    finally:
        os.close(source_fd)
    os.chmod(dest, 0o600)


def seal_snapshot(dest: Path, source: Path) -> None:
    """Make the snapshot one file and check it. dest is the copy, not the live store."""
    assert_destination_allowed(source, dest)
    connection = sqlite3.connect(dest)
    try:
        journal = connection.execute("PRAGMA journal_mode=DELETE").fetchone()
        if journal is None or str(journal[0]).lower() != "delete":
            raise SnapshotError(f"Couldn't finish the snapshot as a single file: {dest}")
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or integrity[0] != "ok":
            detail = integrity[0] if integrity else "no result"
            raise SnapshotError(f"The copy is damaged, so it wasn't kept: {detail}")
        # An empty database passes the integrity check. It must never replace a real snapshot.
        tables = connection.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()
        if tables is None or tables[0] == 0:
            raise SnapshotError("The copy has no tables in it, so it wasn't kept. Run this again.")
    finally:
        connection.close()
    os.chmod(dest, 0o600)


def _require_query_only(connection: sqlite3.Connection) -> None:
    query_only = connection.execute("PRAGMA query_only").fetchone()
    if query_only is None or query_only[0] != 1:
        raise SnapshotError("SQLite didn't keep HomeKit's database read-only, so homekit-map stopped.")


def backup_with_sqlite(source: Path, partial: Path) -> None:
    """Read a consistent snapshot from a live WAL database into partial."""
    assert_destination_allowed(source, partial)
    src = sqlite3.connect(sqlite_readonly_uri(source), uri=True)
    try:
        src.execute("PRAGMA query_only=ON")
        _require_query_only(src)
        dst = sqlite3.connect(partial)
        try:
            # One step copies every page under one read. A WAL reader does not
            # block HomeKit's writer, and a commit cannot restart the copy.
            src.backup(dst, pages=-1)
            _require_query_only(src)
        finally:
            dst.close()
    finally:
        src.close()


def create_partial(partial: Path) -> None:
    """Create an empty snapshot file. O_EXCL refuses to clobber or follow a symlink."""
    try:
        fd = os.open(partial, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise SnapshotError(f"{partial} already exists, and homekit-map won't overwrite it.") from exc
    os.close(fd)


def make_work_folder(folder: Path, source: Path) -> Path:
    """A new private folder next to the snapshot for one run's copies."""
    work = Path(tempfile.mkdtemp(prefix=WORK_PREFIX, dir=folder))
    try:
        assert_outside_live(work.resolve(), source.resolve().parent)
    except SnapshotError:
        work.rmdir()
        raise
    return work


def remove_work_folder(work: Path, source: Path) -> None:
    """Delete a work folder and the files in it. It only ever holds this tool's copies."""
    if work.is_symlink() or not work.is_dir():
        return
    for entry in work.iterdir():
        unlink_snapshot(entry, source)
    work.rmdir()


def clear_leftovers(dest: Path, source: Path) -> None:
    """Delete what a killed run left next to the snapshot. None of it is the live database.

    Only this tool's own names count. The folder can be any folder --dest names.
    """
    now = time.time()
    for work in dest.parent.glob(f"{WORK_PREFIX}*"):
        if work.is_dir() and not work.is_symlink() and now - work.lstat().st_mtime > STALE_WORK_SECONDS:
            remove_work_folder(work, source)
    for suffix in LEGACY_PARTIAL_SUFFIXES:
        unlink_snapshot(dest.parent / f"{dest.name}{suffix}", source)


def snapshot(source: Path, dest: Path) -> tuple[str, Path | None]:
    """Copy source to dest. Returns the mode and a path to the archived copy.

    Raises SnapshotError without deleting anything in the live folder.
    An existing different snapshot is kept under versions/ and then replaced.
    The first identical backup keeps the current copy so a later diff has a start.
    Later identical backups do not add another version.
    """
    source = source.expanduser()
    dest = dest.expanduser()
    if source.is_symlink():
        raise SnapshotError(f"{source} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    source = source.resolve(strict=True)
    assert_regular_database(source)
    assert_destination_allowed(source, dest)

    clear_leftovers(dest, source)
    work = make_work_folder(dest.parent, source)
    partial = work / dest.name
    wal = source.parent / f"{source.name}-wal"
    try:
        assert_destination_allowed(source, partial)
        create_partial(partial)
        if wal.exists():
            mode = "backup"
            backup_with_sqlite(source, partial)
        else:
            mode = "bytes"
            before = sha256_file(source)
            copy_bytes(source, partial)
            if wal.exists():
                raise SnapshotError(
                    "HomeKit started using its database while it was being copied, "
                    "so the copy wasn't kept. Run this again."
                )
            after = sha256_file(source)
            if before != after:
                raise SnapshotError(
                    "HomeKit's database changed while it was being copied, "
                    "so the copy wasn't kept. Run this again."
                )
        seal_snapshot(partial, source)
        archived = None
        if dest.is_file():
            if sha256_file(dest) == sha256_file(partial):
                os.chmod(dest, 0o600)
                return "same", _keep_baseline(dest, source, work)
            archived = _archive_snapshot(dest, source, work)
        flush_file(partial)
        os.replace(partial, dest)
        flush_folder(dest.parent)
    finally:
        remove_work_folder(work, source)
    return mode, archived


def _keep_baseline(dest: Path, source: Path, work: Path) -> Path | None:
    """Keep one copy of an unchanged snapshot when nothing older is saved."""
    versions = dest.parent / "versions"
    if versions.is_dir() and any(path.is_file() for path in versions.glob("*.sqlite")):
        return None
    return _archive_snapshot(dest, source, work)


def _archive_snapshot(dest: Path, source: Path, work: Path) -> Path:
    """Copy the current snapshot aside before it is replaced.

    The copy is made in the work folder and renamed into versions/ only when
    it is whole, so an interrupted run never leaves a short version file.
    """
    versions = dest.parent / "versions"
    # UTC, marked with Z, so versions sort in time order across clock changes and travel.
    stamp = datetime.fromtimestamp(dest.stat().st_mtime, tz=UTC).strftime("%Y%m%d-%H%M%SZ")
    live_dir = source.resolve().parent
    private_folder(versions)
    archive = _unique_version(versions, stamp)
    assert_outside_live(archive, live_dir)
    assert_destination_allowed(source, archive)
    copy = work / "version.sqlite"
    create_partial(copy)
    copy_bytes(dest, copy)
    flush_file(copy)
    os.replace(copy, archive)
    flush_folder(versions)
    return archive


def _unique_version(folder: Path, stamp: str) -> Path:
    candidate = folder / f"{stamp}.sqlite"
    number = 2
    while candidate.exists():
        candidate = folder / f"{stamp}-{number}.sqlite"
        number += 1
    return candidate


def report_live_files(source: Path, before: dict[str, str | None]) -> None:
    """Say whether the live database files changed. The lock index may change."""
    wal = source.parent / f"{source.name}-wal"
    shm = source.parent / f"{source.name}-shm"
    after = {
        "database": sha256_file(source),
        "wal": sha256_file(wal) if wal.exists() else None,
        "shm": sha256_file(shm) if shm.exists() else None,
    }
    database_same = before["database"] == after["database"]
    wal_same = before["wal"] == after["wal"]
    if database_same and wal_same:
        say("The backup didn't change the database it copied.")
    else:
        say(
            "HomeKit saved something while the snapshot was being taken. The snapshot is still "
            "complete, as of one moment. Run this again if you want the newest changes."
        )
    if before["shm"] != after["shm"]:
        say(
            "The lock file core.sqlite-shm changed. That's normal, because SQLite uses it to "
            "keep track of who's reading. It isn't the database."
        )


def resolved_destination(dest: Path) -> Path:
    """Resolve dest even when the last directory in the path does not exist yet."""
    dest = dest.expanduser()
    parent = dest.parent
    if parent.is_symlink():
        raise SnapshotError(f"{parent} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    if parent.exists():
        return parent.resolve() / dest.name
    cursor = parent
    tail: list[str] = []
    while not cursor.exists():
        tail.append(cursor.name)
        if cursor == cursor.parent:
            raise SnapshotError(f"There's no folder at {parent}.")
        cursor = cursor.parent
    if cursor.is_symlink():
        raise SnapshotError(f"{cursor} is a symlink, and homekit-map doesn't follow those. Use the real path.")
    resolved_parent = cursor.resolve()
    for name in reversed(tail):
        resolved_parent = resolved_parent / name
    return resolved_parent / dest.name


def _about_source(exc: OSError, source: Path) -> bool:
    """True when a failed file operation was on the live database or its folder."""
    if exc.filename is None:
        return True
    # Compare resolved paths: the error may name the resolved source, and on
    # macOS /var and /tmp are links to /private.
    failed = Path(os.fsdecode(exc.filename)).expanduser().resolve()
    database = source.expanduser().resolve()
    return failed == database or failed == database.parent or database.parent in failed.parents


def run_backup(source: Path, dest: Path) -> int:
    """Copy source to dest and print what happened. Returns a process status."""
    source = source.expanduser()
    dest = dest.expanduser()
    say(f"Source: {source}")
    say(f"Snapshot: {dest}")
    try:
        if source.is_symlink():
            raise SnapshotError(f"{source} is a symlink, and homekit-map doesn't follow those. Use the real path.")
        resolved = source.resolve(strict=True)
        assert_regular_database(resolved)
        landed = resolved_destination(dest)
        assert_outside_live(landed, resolved.parent)
        if not dest.parent.is_dir():
            private_folder(dest.parent)
        elif dest.parent.resolve() == default_snapshot_path().parent.resolve():
            private_folder(dest.parent)
        wal = resolved.parent / f"{resolved.name}-wal"
        shm = resolved.parent / f"{resolved.name}-shm"
        before = {
            "database": sha256_file(resolved),
            "wal": sha256_file(wal) if wal.exists() else None,
            "shm": sha256_file(shm) if shm.exists() else None,
        }
        mode, archived = snapshot(source, dest)
    except FileNotFoundError as exc:
        if _about_source(exc, source):
            say(f"There's no HomeKit database at {source}.")
        else:
            say(f"Couldn't write the snapshot: {os_error_text(exc)}")
        return 1
    except PermissionError as exc:
        if _about_source(exc, source):
            say(
                "Can't read the HomeKit database. Give Full Disk Access to the app you're running this in, "
                "such as Terminal, then try again."
            )
            return 2
        say(f"Couldn't write the snapshot: {os_error_text(exc)}")
        return 1
    except sqlite3.OperationalError as exc:
        say(f"Couldn't read the database: {exc}")
        if "unable to open" in str(exc).lower():
            say("Give Full Disk Access to the app you're running this in, such as Terminal, then try again.")
            return 2
        return 1
    except sqlite3.DatabaseError as exc:
        say(f"Couldn't read the database: {exc}")
        return 1
    except OSError as exc:
        say(f"Couldn't write the snapshot: {os_error_text(exc)}")
        return 1
    except SnapshotError as exc:
        say(str(exc))
        return 1

    if mode == "same" and archived is None:
        say("Nothing has changed since your last snapshot, so there's no new version.")
    elif mode == "same":
        say("Nothing has changed since your last snapshot.")
    elif mode == "backup":
        say("Copied with SQLite's backup API, because there's a -wal file.")
    else:
        say("Copied the file as it is, because there's no -wal file.")
    if archived is not None:
        say(f"Kept your last snapshot as versions/{archived.name}")
    report_live_files(resolved, before)
    say(f"Wrote {dest.resolve()}")
    return 0
