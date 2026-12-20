# Contributing to homekit-map

Thanks for helping. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Issues

Check [existing issues](https://github.com/tbaur/homekit-map/issues) first, then use the bug or feature template. Include your macOS and Python versions and the command you ran.

**Never paste a raw snapshot or export.** The HomeKit database holds pairing material and the names of your home. Replace room, accessory, and person names with placeholders such as `Zone One` or `Outlet A` before you paste any output.

## Development

You need macOS, Python 3.11 or newer, and Git. Tests use a generated fixture database, so they also run on Linux and do not need Full Disk Access.

```bash
git clone git@github.com:tbaur/homekit-map.git
cd homekit-map
make check
```

| Target | What it does |
|---|---|
| `make install` | Checks that `python3` can run the tool. Downloads nothing. |
| `make dev` | Builds `.venv` with the development tools pinned in `requirements-dev.txt` |
| `make lock` | Re-pins `requirements-dev.txt` to the newest releases that are at least 3 days old, with hashes |
| `make lint` | Ruff |
| `make typecheck` | mypy in strict mode |
| `make test` | pytest with the coverage gate (`fail_under` in `pyproject.toml`) |
| `make audit` | pip-audit on the pinned development tools |
| `make check` | `lint`, `typecheck`, and `test` |
| `make clean` | Removes `.venv`, build output, and caches |

The tool has no runtime dependencies. The development tools are listed in `requirements-dev.in`. `make lock` pins them, and everything they need, to exact versions with hashes in `requirements-dev.txt`. It skips any release that is less than 3 days old. `make dev` installs only those files, with `--require-hashes`, into a fresh `.venv`. Dependabot proposes updates to the lock. `PYTHON3=python3.13 make check` runs the checks with another Python.

CI runs the tool, `make lint`, `make typecheck`, `make test`, and `make audit` on Python 3.11 to 3.15 on Linux, and on Python 3.14 on macOS. A final `Tests passed` job is the required check.

Test data must be placeholders. Use the names already in `tests/fixture.py`, and never copy values from your own snapshot.

## Pull requests

1. Branch from `main`, for example `fix/short-description`.
2. Add or update tests when behavior changes.
3. Update [README.md](README.md), [docs/query.md](docs/query.md), or [docs/safety.md](docs/safety.md) when what users see changes.
4. Give the PR a [Conventional Commit](https://conventionalcommits.org) title. The title sets the next version (see [RELEASING.md](RELEASING.md)).

| Prefix | Release |
|---|---|
| `fix:` | patch |
| `feat:` | minor |
| `feat!:` or a `BREAKING CHANGE:` footer | major |
| `docs:`, `test:`, `refactor:`, `chore:`, `ci:` | none |

Do not edit `CHANGELOG.md` or version strings by hand. release-please manages them.

## Project layout

```
homekit-map/
├── bin/homekit-map        # runs this checkout with the standard library
├── requirements-dev.in    # development tools; make lock pins them
├── requirements-dev.txt   # the pinned tools, with hashes
├── src/homekit_map/       # the package
│   ├── cli.py             # argument parsing and command dispatch
│   ├── backup.py          # read-only copy of the live database
│   ├── query.py, about.py, day.py, gaps.py, diff.py, extract.py
│   ├── model.py, events.py, names.py   # automations, events, and names read once
│   ├── terminal.py        # escapes characters in names that a terminal would act on
│   └── decode.py, predicate.py, schema.py
├── tests/                 # unittest-style tests run by pytest
└── docs/                  # query fields and backup safety
```
