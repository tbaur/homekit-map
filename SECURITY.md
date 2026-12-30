# Security Policy

## Supported versions

Only the latest release gets fixes.

## Reporting a vulnerability

Please don't open a public issue. Go to the **Security** tab on GitHub and press **Report a vulnerability**. Only the maintainer can see your report. Say what you found, how to reproduce it, and what someone could do with it.

You should hear back within a week.

## What the tool protects

homekit-map reads a copy of the HomeKit database on your Mac. That database holds pairing material and the names of your home, rooms, and accessories, so the tool sticks to three rules:

- **It never writes to HomeKit's live database.** `backup` opens `~/Library/HomeKit/core.sqlite` read-only, and writes its copy to `data/`. The other commands won't open the live folder at all. [docs/safety.md](docs/safety.md) explains how that works.
- **The snapshot stays on your Mac.** Git ignores `data/`. The tool never uses the network, and it doesn't depend on anyone else's code.
- **A name can't take over your terminal.** A person, an app, or an accessory's firmware can put any character in a name, including ones that a terminal acts on, such as an escape sequence or a right-to-left override. The tool prints those as visible text, like `\x1b`. A line break in a name becomes a space, both on screen and in `export.json`. The export keeps every other character, and JSON escapes the control characters itself.

## Keeping your data private

- Don't commit `data/`, `*.sqlite`, or `export.json`, and don't attach them to issues.
- Before you paste output into an issue, take out the names of rooms, accessories, and people.
- The terminal you run `backup` in needs Full Disk Access. Give it to that terminal only, and turn it off again when you don't need it any more.
