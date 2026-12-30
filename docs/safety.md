# Why a backup can't change HomeKit's database

`homekit-map backup` copies `~/Library/HomeKit/core.sqlite` to `data/core.sqlite`. HomeKit can keep running while it does. The copy is the only file that the command ever replaces.

## When there's a `-wal` file

HomeKit's database uses SQLite's WAL mode, so the newest changes are in `core.sqlite-wal`, next to the database. The command opens the live file with SQLite's read-only URI and `PRAGMA query_only=ON`, then uses SQLite's backup API. That API reads one consistent moment, including the changes that are still in the `-wal` file.

A read-only connection can still update `core.sqlite-shm`. That's the lock index that lets HomeKit keep writing while someone reads. It isn't the database. The command tells you when the lock file has changed. It doesn't write to `core.sqlite` or `core.sqlite-wal`.

The command checks the read-only setting before the copy and again after it. If SQLite didn't keep the connection read-only, the command stops, and deletes only its own unfinished file.

## When there's no `-wal` file

If you open a WAL database that has no `-wal` file, SQLite creates one next to it. That would be a new file in HomeKit's live folder, so in this case the command doesn't open the database with SQLite. It reads the file's bytes and writes them to the snapshot. If the live file changes while it's being read, or a `-wal` file appears, the command throws away its unfinished copy and leaves the live folder alone. Just run it again.

## What the command won't do

- It won't follow a symlink for the source, the destination, or the destination folder.
- It won't write a file in HomeKit's live folder, or in the folder that holds the source if you use `--source`. That includes `core.sqlite`, `core.sqlite-wal`, and `core.sqlite-shm`. It compares the folders themselves as well as their names, so spelling the path with different capital letters doesn't get around this.
- It won't delete a file in either folder. The only files it deletes are its own unfinished copies, in folders named `.homekit-map-work-*` next to the snapshot, and the `core.sqlite.partial` files that older versions left there.
- It won't replace the destination if that's the same file as the source.

## How the copy is made

Each backup builds its copy in a new private folder next to the snapshot. If an earlier run was killed and left something behind, such as a SQLite journal, it can't affect the new copy. The next backup deletes that leftover folder once it's an hour old.

The command checks that the copy isn't damaged, and won't keep one that has no tables. If the copy differs from `data/core.sqlite`, the command first saves your current snapshot to `data/versions/`, and then renames the new copy into place. The destination is checked before the copy starts, and every copy is fully written to disk before it's renamed.

A version is named after the time its snapshot file was last changed, in UTC: `YYYYMMDD-HHMMSSZ`. If that name is taken, the next one ends in `-2`. Versions from before the `Z` was added are named in local time, and `diff` still puts old and new ones in the right order.

If the copy is the same as `data/core.sqlite`, nothing is replaced. If `data/versions/` is still empty, the command saves your current snapshot there, so you have something to compare with later. After that, another backup with the same contents doesn't add a version.

Each version is a full copy of the database. It's also built in the private folder and renamed into `data/versions/` only when it's complete, so an interrupted backup never leaves half a version behind. Only your user can open `data/` and `data/versions/`, and every snapshot file is `0600`. Nothing in HomeKit's live folder is ever deleted.

## The other commands

`search`, `diff`, and `extract` never open HomeKit's live folder. That's true for the one under `$HOME`, and for the one under your account's home if `HOME` points somewhere else. They open a snapshot with the same read-only URI and `query_only`. `diff versions` only lists file names in the snapshot folder.

`extract` won't write its JSON into the live folder either. It also won't write to a symlink, or over a SQLite database such as the snapshot itself. It writes the JSON to a private `0600` file next to the output and then renames it into place, so no other user can read a half-written export.

The snapshot is a full copy of HomeKit's database, so treat `data/` like a password file. Git ignores it. Don't force-add it.
