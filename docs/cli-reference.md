---
title: Command reference
nav_order: 90
---

# Command reference

This page is generated from the code by `tools/gen_docs_reference.py`; do not edit it by hand.
The other pages explain each command step by step.

## `heat3d-wt-models`

heat3d-wt-models: the local War Thunder model pack, from the user's own install.

`heat3d-wt-models <command> [options]`, one of:

| Command | What it does | Page |
|---|---|---|
| `build` | build the model pack: every unit, ground first, then air, then ships | [build](build.md) |
| `check` | say what is found (the game, the Oodle library, the output folder) and what is missing | [check](check.md) |
| `names` | write the units' real names into a built pack's model-pack.json | [names](names.md) |
| `hitparts` | write hit-parts.json alone: the part names replays number hits by | [hitparts](hitparts.md) |
| `catalog` | write &lt;levels>/warthunder/catalog.json: every unit with its name, class, nation, rank and battle ratings | [catalog](catalog.md) |
| `report` | list a built pack's units with pieces standing apart or over their triangle budget | [report](report.md) |
| `dmparts` | put a built pack's armour plates on the part they move with, without a rebuild | [dmparts](dmparts.md) |

`heat3d-wt-models --help` and `heat3d-wt-models <command> --help` print the same in the terminal.

It reads the files of your own install; the pack it writes stays on your machine.

## `heat3d-wt-models build`

Build the model pack: every unit, ground first, then air, then ships.

`heat3d-wt-models build [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |
| `--units` | `UNITS` | comma-separated unit ids |
| `--rank` | `RANK` | a converted-replay index (3dheat-index.jsonl.gz): the units in it, most played first |
| `--all` | - | with --rank: every unit, ranked ones first |
| `--domains` | `DOMAINS` | ground,air,sea (default all) |
| `--limit` | `LIMIT` (a number) | build at most this many units (0: all) (default 0) |
| `--force` | - | rebuild units already in the pack |
| `--verbose`, `-v` | - | say more about each unit |
| `--jobs`, `-j` | `JOBS` (a number) | units built at once (processes) (default 1) |
| `--no-textures` | - | geometry only: no materials, colours or images (smaller, as before 0.4.0) |

## `heat3d-wt-models check`

Say what is found (the game, the Oodle library, the output folder) and what is missing.

`heat3d-wt-models check [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |

## `heat3d-wt-models names`

Write the units' real names into a built pack's model-pack.json.

`heat3d-wt-models names [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |

## `heat3d-wt-models hitparts`

Write hit-parts.json alone: the part names replays number hits by.

`heat3d-wt-models hitparts [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |

## `heat3d-wt-models catalog`

Write &lt;levels>/warthunder/catalog.json: every unit with its name, class, nation, rank and battle ratings.

`heat3d-wt-models catalog [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |

## `heat3d-wt-models report`

List a built pack's units with pieces standing apart or over their triangle budget.

`heat3d-wt-models report [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |

## `heat3d-wt-models dmparts`

Put a built pack's armour plates on the part they move with, without a rebuild.

`heat3d-wt-models dmparts [options]`

| Option | Value | What it does |
|---|---|---|
| `--game` | `GAME` | the War Thunder folder (found by itself when left out) |
| `--out`, `-o` | `OUT` | the pack folder (default &lt;HEAT3D_LEVELS>/model-packs/warthunder) |
