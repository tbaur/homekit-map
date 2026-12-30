# Contributing to homekit-map

Thanks for helping out. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Issues

Have a look at the [existing issues](https://github.com/tbaur/homekit-map/issues) first. If yours isn't there, open one with the bug or feature template. Say which macOS and Python versions you have, and which command you ran. If it's a security problem, please report it privately instead. [SECURITY.md](SECURITY.md) explains how.

**Never paste a raw snapshot or export.** The HomeKit database holds pairing material and the names of everything in your home. Before you paste any output, swap the names of rooms, accessories, and people for made-up ones, such as `Zone One` or `Outlet A`.

## Development

You need a Mac, Python 3.11 or newer, and Git. The tests make their own database, so they don't need Full Disk Access, and they run on Linux too.

```bash
git clone git@github.com:tbaur/homekit-map.git
cd homekit-map
make check
```

| Target | What it does |
|---|---|
| `make install` | Checks that your `python3` can run the tool. It doesn't download anything. |
| `make dev` | Builds `.venv` with the development tools pinned in `requirements-dev.txt` |
| `make lock` | Re-pins `requirements-dev.txt` to the newest releases that are at least 3 days old, with hashes |
| `make lint` | Runs Ruff |
| `make typecheck` | Runs mypy in strict mode |
| `make test` | Runs pytest, and fails if too little of the code is covered (`fail_under` in `pyproject.toml`) |
| `make audit` | Runs pip-audit on the pinned development tools |
| `make check` | Runs `lint`, `typecheck`, and `test` |
| `make clean` | Removes `.venv`, build output, and caches |

The tool itself doesn't depend on anything. The development tools are listed in `requirements-dev.in`. `make lock` pins them, and everything they need, to exact versions with hashes in `requirements-dev.txt`, and skips any release that's less than 3 days old. `make dev` installs exactly those files, with `--require-hashes`, into a fresh `.venv`. Dependabot opens pull requests when there are updates.

To run the checks with another Python, use `PYTHON3=python3.13 make check`.

CI starts the tool and runs `make lint`, `make typecheck`, `make test`, and `make audit`. It does that on Linux with Python 3.11 to 3.15, and on macOS with Python 3.14. The `Tests passed` job at the end has to be green before a merge, and so does `Dependency review`.

Only use made-up names in tests. `tests/fixture.py` already has some you can use. Never copy anything from your own snapshot.

## Pull requests

1. Branch from `main`, with a name like `fix/short-description`.
2. If you change how something behaves, add or update a test.
3. If people will notice the change, update [README.md](README.md), [docs/query.md](docs/query.md), or [docs/safety.md](docs/safety.md).
4. Write the title as a [Conventional Commit](https://conventionalcommits.org). The title decides the next version, as [RELEASING.md](RELEASING.md) explains:

| Prefix | Release |
|---|---|
| `fix:` | patch |
| `feat:` | minor |
| `feat!:` or a `BREAKING CHANGE:` footer | major |
| `docs:`, `test:`, `refactor:`, `chore:`, `ci:` | none |

Leave `CHANGELOG.md` and the version numbers alone. release-please updates them.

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
