---
title: Home
nav_order: 1
---

# 3DHeat War Thunder models

**What is it?** This tool reads the vehicles, aircraft and ships of **your own**
War Thunder install and writes them as a *model pack* for the
[3DHeat](https://github.com/Holdi601/3DHeat) viewer
([documentation](https://holdi601.github.io/3DHeat/)): every unit as a `.glb`
file in the game's own shape, with its levels of detail, colours, camouflage
and skins, turrets and guns that turn, rotors that spin, and its armour by
damage-model part.

**Why would I use it?** So your War Thunder replays in 3DHeat show each unit as
it looks in the game instead of a simple figure, and hits land on the part they
hit.

**Example:** `heat3d-wt-models build` -> a folder
`<levels>/model-packs/warthunder/` with one `.glb` per unit and the index
`model-pack.json`, where the viewer finds it.

The pack is written on your computer, into your 3DHeat levels folder. Nothing is
uploaded, and the tool only reads the game's files: it never changes them and
never touches the running game. It uses the War Thunder reader
[3DHeat-Ext-WarThunder](https://holdi601.github.io/3DHeat-Ext-WarThunder/),
which it installs with itself.

Not affiliated with or endorsed by Gaijin Entertainment. War Thunder is a
trademark of its owner.

## The standalone program (no Python needed)

Each [release](https://github.com/Holdi601/3DHeat-Ext-WTModels/releases/latest)
has a ready-to-run program for Windows
(`heat3d-wt-models-<version>-windows-x64.zip`), Linux
(`...-linux-x64.tar.gz`) and macOS on Apple silicon (`...-macos-arm64.tar.gz`),
with a `SHA256SUMS` file to check the download. Unpack it anywhere and start
`heat3d-wt-models`.

Started without arguments it opens a window that:

- finds your War Thunder install (the Steam libraries and the usual folders),
  or lets you choose its folder;
- says what is missing: the game, the Oodle library (it comes from your own
  War Thunder install), free disk space (about 15 GB);
- shows whether the pack is new, changed by a game update, built by an older
  version, or up to date, and builds it into the 3DHeat levels folder
  (`HEAT3D_LEVELS`, by default `%LOCALAPPDATA%\3DHeat\levels`), under
  `model-packs/warthunder/`;
- checks for updates and asks before installing one, unless you tick
  *Update automatically*.

The same program runs every command on these pages:
`heat3d-wt-models build`, `heat3d-wt-models catalog`, ... For scripts and the
3DHeat app it also answers `--check --json` (what is found and missing),
`status --json` (is the pack new, current or changed by a game update) and
`extract content:models [--progress-json]` (build it). The 3DHeat app's
Extractors panel installs, updates and starts it for you;
[`plugin.json`](https://github.com/Holdi601/3DHeat-Ext-WTModels/blob/main/plugin.json)
tells it what the tool does. `HEAT3D_NO_UPDATE=1` switches the update check off.

## Quick start (Python)

You need Python 3.10 or later ("Add python.exe to PATH" ticked in its
installer), the game installed and 10 GB of disk or more; no Git. New to the
command line? Read [Before you start](before-you-start.md) first.

```bash
python -m pip install https://github.com/Holdi601/3DHeat-Ext-WTModels/archive/refs/tags/v0.6.0.zip
heat3d-wt-models check                         # what is found, what is missing
heat3d-wt-models build                         # every unit: ground, then air, then ships
heat3d-wt-models build --units <unit>,<unit>   # just these units
heat3d-wt-models catalog                       # the list of every unit, for the viewer
```

The first build of every unit (about 4,000) takes a few hours; later runs build
only what a game update changed.

## The commands

| Command | What it does |
|---|---|
| [`build`](build.md) | builds the model pack |
| [`check`](check.md) | says what is found and what is missing |
| [`catalog`](catalog.md) | writes the list of every unit: name, class, nation, rank, battle ratings |
| [`names`](names.md) | writes the units' real names into a built pack |
| [`hitparts`](hitparts.md) | writes the part names replays number hits by |
| [`report`](report.md) | lists units with pieces standing apart or too many triangles |
| [`dmparts`](dmparts.md) | puts a built pack's armour plates on the part they move with |

Every option of every command: [Command reference](cli-reference.md).

## In the viewer

3DHeat finds the pack in its levels folder
(`model-packs/warthunder/model-pack.json`) on its own. Units in your War
Thunder replays are then drawn with their own model; skins follow the map's
climate (winter, desert, ...) where the unit has one.
