# Asking about the snapshot

Run these with `bin/homekit-map`, from any folder. If you run it on its own, or with a command it doesn't know, it prints its help.

```bash
bin/homekit-map search Outlet A
bin/homekit-map search day tuesday
bin/homekit-map search unused
bin/homekit-map diff
bin/homekit-map diff versions
bin/homekit-map extract
```

Whatever you type after `search` is one question. You only need quotes if a name has an apostrophe in it, or another character that your shell treats as special. `search Outlet A` looks for that name in accessories, automations, scenes, and rooms.

To look for one kind of thing, start with `room`, `accessory`, `automation`, `scene`, or `maker`. `search room Zone One` finds rooms, and `search maker Example` finds accessories from that manufacturer. Without one of those words, `search Zone One` still looks at every kind of name.

`search day` shows the whole schedule, and `search day tuesday` shows Tuesday. `search unused` shows what no automation or scene uses.

If a first word such as `room` or `day` doesn't find anything, everything you typed is searched as a name. That's why `search Room Sensor` finds an accessory named Room Sensor.

One search can find more than one kind of thing. Each kind gets its own section.

## Accessory

```text
accessory 1: Example Outlet
  provided: Outlet B
  room: Zone One
  device: Example Strip
  automations:
    Evening [enabled]
      trigger  16:00
      condition  Power State is false
      condition  between sunset and sunrise
      action  service=Example Outlet  characteristic=Power State  target=true
      turn off  after 1 hour
      also:
        Outlet A
  scenes:
    Away
      action  service=Example Outlet  target=false
  triggers: none
  notifications:
    Power State
```

For each automation, you see what starts it, its conditions, what it does to this accessory, and when it turns off.

**What starts it.** A `trigger` can be a time, sunrise or sunset, presence, or an accessory, such as `Outlet A  Power State is true`. If more than three accessories start it in the same way, they share one line with a count, such as `Leak Detected is true  (5 accessories)`. `trigger  none` means that nothing starts the automation, so it never runs.

**Conditions.** A condition has to be true for the automation to run. If it tests this accessory, the name is left out, so `Power State is false` means the automation doesn't run while this outlet is on. If it tests another accessory, the line starts with that accessory's name. A time condition looks like `between sunset and sunrise`, `between 19:00 and 01:00`, or `before 06:00`. If there are several condition lines, all of them have to be true. Tests that HomeKit joins with OR share one line, with `or` between them, and a test that has to be false is shown as `not (...)`. If the tool can't read a test, it shows `other condition (not decoded)`.

**What it does.** `also` lists the other accessories that the same automation changes. If the automation changes one tile of an accessory that has several, `also` uses the tile's name. Adaptive lighting has its own line, `adaptive lighting on` or `adaptive lighting off`. A play or pause action shows `media playback` on each speaker it controls. If the automation runs a scene, the actions from that scene start with `scene <name>`.

**When it turns off.** `turn off` is the Turn Off setting in the Home app, such as `after 1 hour`.

If the accessory's tiles have names of their own, you see a `services` list after the device line. Examples are the outlets of a power strip, or the temperature and humidity tiles of a sensor. A bridge shows `bridge:` and how many accessories it connects.

`triggers` lists the automations that this accessory starts, such as `when Power State is true`. If this accessory is what ends a Turn Off, the line says `turns off when ...`. If the tile that does it has a name of its own, the line ends with `service=`.

If two automations have the same name, you see both, each with its own state, conditions, and `also` list.

## Automation

```text
automation: Evening
  enabled
  type: event
  trigger:
    16:00
    Outlet A  Power State is true
  condition:
    Example Outlet  Power State is false
    between sunset and sunrise
  turn off:
    after 1 hour
  actions:
    Example Outlet  service=Example Outlet  characteristic=Power State  target=true
    scene Away  Lamp  adaptive lighting off
```

`trigger` lists every way the automation can start, one per line. A light sensor looks like `Current Light Level rises above 400 lux` or `drops below 50 lux`. A button looks like `Programmable Switch Event is single press`. `trigger: none` means that nothing starts the automation.

You only see `turn off` if the automation has a Turn Off setting. If the automation runs a scene, the actions from that scene start with `scene <name>`. A play or pause action has one line for each speaker, such as `Player A  media playback`.

## Scene

```text
scene: Away
  actions:
    Example Outlet  service=Example Outlet  target=false
    Lamp  adaptive lighting off
  used by: none
```

These are the scenes you see in the Home app, including the built-in ones for arriving and leaving home. HomeKit also keeps a hidden set of actions for each automation, often with a UUID for a name. Those aren't scenes, so a search doesn't show them.

## Room

```text
room: Zone One
  accessories:
    Example Outlet
    Example Strip
      Outlet C
      Outlet D
```

If an accessory's tiles have names of their own, they're listed under it.

If several outlets start with the same name, such as "Outlet A" and "Outlet A S1", a search for the shorter name finds all of them. Each one is a separate accessory with its own uses. A shortcut that only mentions "Outlet A S1" isn't listed for "Outlet A" as well.

## Day

```text
day: tuesday
  16:00
    Evening [enabled]
  sunset
    Morning [enabled]
```

`search day` shows the whole schedule. To see part of it, add a day, `weekends`, or `weekdays`. You can use the full name of a day or a short one, such as `tue`.

If you ask for a day, you also see the automations that run every day and the ones that aren't limited to certain days. A weekend-only automation doesn't show up on a Tuesday. In the full schedule, an automation that only runs on weekends or weekdays has `weekends` or `weekdays` next to it.

A Turn Off time, such as `after 1 hour`, is when an automation ends, so it isn't in the schedule. A timer trigger from an older home isn't in it either, but you see its time when you look at the automation.

If you type something that isn't a day, and nothing has that name, you see: `Nothing matches that. For a day, try tuesday, weekdays, or weekends.`

## Unused

```text
not in an automation or scene:
  Sensor  room=Zone One
disabled automations:
  Retired
scenes with no automation:
  Away
automations that do nothing:
  Retired  no trigger, no actions
```

An accessory counts as used if an automation or scene changes it, if it starts an automation, if a condition tests it, or if a shortcut mentions its name. Those are the same uses that `search` shows. A bridge without tiles of its own is left out, because it can never be part of an automation. If an accessory's tiles have names of their own, its line ends with `services=`.

The scenes here are ones that somebody made and that no automation runs. Built-in scenes are left out. `no trigger` means the automation never starts, and `no actions` means it doesn't change anything when it does.

## Versions and diff

```text
versions:
  20260101-000000Z
  current
```

```text
compared: 20260101-000000Z -> current
no changes
```

```text
compared: 20260101-000000Z -> current
accessories:
  renamed: Lamp -> Example Lamp
  moved: Example Lamp  Zone One -> Zone Two
services:
  renamed: Outlet A -> Outlet C  accessory=Example Strip
rooms:
  added: Zone Two
automations:
  changed: Evening  enabled -> disabled
  edited: Morning
    - trigger  16:00
    + trigger  17:30
scenes:
  edited: Away
    - action  Lamp  adaptive lighting off
    + action  Lamp  adaptive lighting on
```

`diff` on its own compares the newest version you've saved with `current`. If you give it one version, it compares that with `current`. If you give it two, it compares those two. Type the older one first. Either one can be `current`. You only have to type the start of a name, as long as just one version starts that way. `diff versions` lists the versions you've saved, with `current` at the end.

Versions are listed in the order they were made. A name ends in `Z` because the time is UTC.

Each change is one of these:

- `added` or `removed`
- `renamed`
- `moved`: an accessory is in another room
- `changed`: an automation was turned on or off
- `edited`: something inside an automation or scene is different

If you rename an accessory and also move it, you see both lines.

Under `edited`, a line that starts with `-` was there before, and a line that starts with `+` is there now. The change can be a trigger, a condition, a Turn Off setting, an action, or a scene that the automation runs. Renaming an accessory doesn't mark the automations that use it as edited.

A service is one tile of an accessory, such as one outlet of a power strip. If a tile gets a new name and its accessory keeps the old one, the line for the service shows the accessory with `accessory=`. If an accessory and its only tile get the same new name, you see that once, under accessories. If you rename a room, you get one line under `rooms`, and its accessories don't show up as moved.

Everything is matched by HomeKit's own id, so a rename doesn't look like something removed and something added. HomePods, Apple TVs, and AirPlay speakers are included. The scenes are the ones you see in the Home app, without the hidden sets of actions that belong to automations.

If you only have one snapshot, `diff` tells you to run `backup` again. That backup keeps the copy you have now as the first version.

## Roles

| Line | Meaning |
|---|---|
| automation, `trigger` | What starts the automation, or `none`. |
| automation, `condition` | Something that has to be true for the automation to run. |
| automation, `action` | The automation changes this accessory. |
| automation, `adaptive lighting` | The automation turns adaptive lighting on or off for this accessory. |
| automation, `media playback` | The automation plays or pauses audio on this speaker. |
| automation, `scene <name>` | The automation runs that scene, and the scene changes this accessory. |
| automation, `shortcut` | A shortcut in that automation mentions this accessory by name. |
| automation, `turn off` | The automation's Turn Off setting. |
| scene, `action` | A scene changes this accessory. You see the scene even if no automation runs it. |
| triggers, `when ...` | This accessory starts the automation. |

`target=true` and `target=false` mean on and off, for power and for other settings that are either on or off. Where the meaning is known, you see a word, such as `single press`, `open`, `locked`, or `heat`. A number with `%` is a percentage, such as brightness. `°` is hue, `°C` is a temperature, and `lux` is a light level. Any other number is shown the way HomeKit stores it. A value that the tool can't read is shown as hex.

The name of the characteristic comes from the service that the action belongs to. If the tool can't work out which one it is, it leaves the name out.

A play or pause action doesn't say which of the two it is. HomeKit doesn't document how it stores that, so the tool doesn't guess.

## JSON

`homekit-map extract` writes every accessory, and what uses it, to `data/export.json`. Each accessory has `configuredName`, `providedName`, `room`, `manufacturer`, `model`, `services`, `automations`, `scenes`, `triggers`, and `notifications`. `services` has the names of the accessory's tiles. If a use comes from a scene that an automation runs, it has a `scene` field with the name of that scene.

The file doesn't say where your snapshot is. Only you can read it (`0600`). It does have the names of everything in your home, so keep it out of issues and repos.

A shortcut is listed if the name of the accessory, or of one of its tiles, is in the shortcut's text. A name with accents still matches. The maker and model don't count. If a shortcut refers to an accessory only by an internal id, it isn't listed, because those ids aren't the ones in the database.
