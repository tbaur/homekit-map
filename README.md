# homekit-map

[![Tests](https://github.com/tbaur/homekit-map/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/tbaur/homekit-map/actions/workflows/test.yml?query=branch%3Amain)
[![CodeQL](https://github.com/tbaur/homekit-map/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/tbaur/homekit-map/actions/workflows/codeql.yml?query=branch%3Amain)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![macOS](https://img.shields.io/badge/platform-macOS-lightgrey.svg)](https://www.apple.com/macos/)
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](pyproject.toml)

A map of your HomeKit home: the accessories, rooms, automations, and scenes in it, and how they connect.

## Why it exists

The Home app shows you one thing at a time. You can open an automation and see what it does, but you can't ask the reverse: which automations turn this light on, what runs on a Tuesday evening, or which accessories nothing uses. Once you have a few dozen accessories and automations, it's hard to say why a light came on, or what will break if you take a device out. The answers are already on your Mac, in HomeKit's own database.

## What it does

homekit-map copies that database without writing to it, and answers your questions from the copy:

- **Search** for any accessory, room, automation, or scene. For an accessory, you see every automation and scene that touches it: what starts it, its conditions, the value it sets, and when it turns off.
- **Schedule** shows what runs by time of day, sunrise, sunset, and presence, for the whole week or for one day.
- **Unused** finds accessories that no automation or scene uses, automations that are turned off or can never do anything, and scenes that nothing runs.
- **Diff** shows what changed between two backups: what was added, removed, renamed, moved to another room, or turned on or off, and what changed inside an automation or scene.
- **Extract** writes every accessory, and what uses it, to a JSON file for your own scripts.

It only reads. It never changes your home, and it never talks to your accessories or to Apple.

## Where the data lives

HomeKit keeps its live database in `~/Library/HomeKit`, and it stays there. `backup` puts a copy in this project's `data/` folder, and every other command reads that copy. The copy holds pairing material and the names of your rooms and accessories, so Git ignores the whole folder.

## Setup

You need a Mac with the Home app set up, and Python 3.11 or newer. The tool doesn't depend on anything else.

The terminal you run `backup` in needs Full Disk Access. You can turn that on in System Settings, under Privacy & Security, Full Disk Access.

```bash
git clone https://github.com/tbaur/homekit-map.git
cd homekit-map
bin/homekit-map backup
```

`bin/homekit-map` runs straight from this folder with your `python3`. It only uses Python's standard library, so it doesn't install or download anything, and you can start it from any folder. If you want to check your Python version first, run `make install`. That's all it does.

Run `backup` again whenever you want a fresh copy. The first time it finds an earlier copy, it keeps that one in `data/versions/`. After that, it only keeps another version when something has changed. A backup never replaces HomeKit's live database.

## Example

```text
$ bin/homekit-map search accessory Example Outlet
accessories: 1

accessory 1: Example Outlet
  provided: Outlet B
  room: Zone One
  device: Example Strip
  automations:
    Evening [enabled]
      trigger  16:00
      condition  between sunset and sunrise
      action  service=Example Outlet  characteristic=Power State  target=true
      turn off  after 1 hour
      also:
        Lamp
  scenes:
    Away
      action  service=Example Outlet  target=false
  triggers: none
  notifications: none
```

The Evening automation starts at 16:00, but it only runs between sunset and sunrise. It turns this outlet on, and controls Lamp too. An hour later it turns them off again. The Away scene turns the outlet off. The outlet doesn't start any automations, and it doesn't send notifications. `provided` is the name the accessory came with, before it was renamed in the Home app.

[docs/query.md](docs/query.md) has an example of every kind of answer.

## Search

```bash
bin/homekit-map search Outlet A
bin/homekit-map search day tuesday
bin/homekit-map search unused
```

Whatever you type after `search` is your question. You only need quotes if a name has an apostrophe in it, or another character that your shell treats as special. `search Outlet A` looks through accessories, automations, scenes, and rooms.

To look for one kind of thing, start with `room`, `accessory`, `automation`, `scene`, or `maker`. `search room Zone One` finds the Zone One room. If that doesn't find anything, the first word counts as part of the name, so `search Room Sensor` still finds Room Sensor.

`search day` shows the schedule, and `search day tuesday` shows the automations that run on Tuesday. `search unused` shows the accessories that no automation or scene uses, the automations that are turned off, the scenes that nothing runs, and the automations that don't do anything.

When you search for an accessory, each automation is listed once. You see what starts it, its conditions, what it does to this accessory, when it turns off, and which other accessories it changes. A condition can be a time window, such as between sunset and sunrise, or a test on another accessory. Scenes, triggers, and notifications have their own lists. If the accessory's tiles have names of their own, like the outlets of a power strip, you see those too.

For an automation, you see what starts it, its conditions, when it turns off, and what it changes. A scene shows its actions and the automations that run it. A room shows the accessories in it.

The schedule covers clock times, sunrise, sunset, and presence. If you ask for a weekday, daily automations are included, and weekend-only ones aren't. In the full schedule, an automation that only runs on weekends or weekdays says so. A Turn Off time is when an automation ends, so it isn't in the schedule.

## Diff

```bash
bin/homekit-map diff
bin/homekit-map diff versions
```

`diff` compares your current snapshot with the newest one in `data/versions/`. Give it one version to compare that with the current snapshot, or two versions, the older one first, to compare them with each other. You only have to type the start of a version's name, and `current` works too. The names are UTC times, such as `20260101-000000Z`. `diff versions` lists them all, with `current` at the end. If nothing has changed, `diff` says `no changes`.

It covers accessories, services, rooms, automations, and scenes, including HomePods, Apple TVs, and AirPlay speakers. A service is one tile of an accessory in the Home app, such as one outlet of a power strip. When you rename a tile, often only the service changes, so a renamed service is shown with `accessory=` and the name of its accessory. If you rename a room, you get one line for the room, and its accessories don't show up as moved. Everything is matched by HomeKit's own id, so a rename shows up as a rename, and not as something removed and something added.

For an `edited` automation or scene, you see what changed inside it. A line that starts with `-` was there before, and a line that starts with `+` is there now. Renaming an accessory doesn't mark the automations that use it as edited.

## Extract

```bash
bin/homekit-map extract
```

This writes `data/export.json`. The file doesn't say where your database is.

## What a value means

`true` and `false` mean on and off, for power and for other settings that are either on or off. Where the meaning is known, you see a word, such as `single press`, `open`, or `locked`. A number with `%` is a percentage, such as brightness. `°` is hue, `°C` is a temperature, and `lux` is a light level. Any other number is shown the way HomeKit stores it. The name of a characteristic comes from the service that the action belongs to.

Some shortcuts refer to an accessory only by an internal id. Those ids don't match the ones in the database, so the tool can't tell which accessory they mean. If the shortcut has the accessory's name in it, you still see it.

A play or pause action lists each speaker it controls. It doesn't say whether it plays or pauses, because HomeKit doesn't document how it stores that.

## Commands

| Command | Reads | Writes |
|---|---|---|
| `backup` | HomeKit's live database, read-only | `data/core.sqlite`, and `data/versions/` when it keeps a copy |
| `search` | the snapshot | nothing |
| `diff` | two snapshots, or the list of versions | nothing |
| `extract` | the snapshot | `data/export.json` |

If you run `homekit-map` on its own, or with a command it doesn't know, it prints its help. `search` on its own shows the questions you can ask.

`search`, `diff`, and `extract` won't open `~/Library/HomeKit`. To use a snapshot somewhere else, add `--db`. To write somewhere else, use `--dest` with `backup` and `--output` with `extract`. Neither one can point inside HomeKit's live folder.

[docs/safety.md](docs/safety.md) explains why the copy is safe, and [docs/query.md](docs/query.md) explains every line you can get back.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) covers the setup, the checks, and pull request titles, and [RELEASING.md](RELEASING.md) covers how a release is made. If you find a security problem, please report it privately. [SECURITY.md](SECURITY.md) explains how.

## Trademarks

homekit-map is an independent project. It is not affiliated with or endorsed by Apple. Apple, AirPlay, Apple TV, HomeKit, HomePod, Mac, and macOS are trademarks of Apple Inc.

## License

Copyright 2026 tbaur

Licensed under the Apache License, Version 2.0. See the [LICENSE](LICENSE) file for details.
