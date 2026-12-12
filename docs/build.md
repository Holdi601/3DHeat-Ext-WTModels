---
title: build
nav_order: 2
---

# `build`: the model pack

**What it does:** reads every unit of your install - ground vehicles first, then
aircraft, then ships - and writes each one as a `.glb` file into the pack
folder, with the index `model-pack.json` and `hit-parts.json`.

```bash
heat3d-wt-models build                                  # every unit
heat3d-wt-models build --units <unit>,<unit>            # just these (the game's unit ids)
heat3d-wt-models build --domains air --limit 50         # the first 50 aircraft
heat3d-wt-models build --rank <3dheat-index.jsonl.gz>   # the units your converted replays show, most played first
heat3d-wt-models build --jobs 4                         # four units at once
```

It finds the game by itself (Steam libraries and the usual folders), or takes
`--game <folder>` or `HEAT3D_WT_GAME`; it writes to
`<HEAT3D_LEVELS>/model-packs/warthunder`, or `--out <folder>`. Anything missing is
named (as [`check`](check.md) does) and the run stops.

## How long, how big

All units (about 4,000) take a few hours and 10 GB of disk or more. The first
build with textures indexes the install's texture packs once (about 90 s) into
`<pack>/.cache/`. The index is saved every 25 units, so a stopped run goes on
where it stopped.

## Runs after a game update

Units already built from the same game build by the same tool version are
skipped, so a run after a game update rebuilds only what changed. `--force`
rebuilds everything. Units with the same model and look share one file.

## Options

| Option | What it does |
|---|---|
| `--units a,b` | only these units (a wrong id gets a "did you mean" list) |
| `--domains ground,air,sea` | only these kinds of unit |
| `--rank <index>` | the units in a converted-replay index (`3dheat-index.jsonl.gz`), most played first; with `--all` every unit, ranked ones first |
| `--limit N` | at most N units |
| `--jobs N` | N units built at once (processes; each needs memory) |
| `--no-textures` | geometry only: no colours, materials or images (smaller) |
| `--force` | rebuild units already in the pack |
| `--verbose` | say more about each unit |

## What it writes

- `<unit>.glb` per unit: the game's own levels of detail (`lod0` the finest,
  whole), parts that move (`turret`, `gun`, a ship's `turret.N`/`gun.N`, an
  aircraft's `rotor.N` and `gear.N`), and `dm` with every damage-model part and
  its armour. Its look: base colours baked from the game's textures with the
  unit's camouflage, normal and metal/roughness maps on the finest level, and
  up to three of its free skins by map climate as material variants.
- `model-pack.json`: unit id -> file, kind, domain, size, parts, triangles per
  level of detail, armour range, turret limits, skins; `levelEnv`: the climates
  each level's vehicles wear.
- `hit-parts.json`: the part names War Thunder replays number hits by.

At the end it prints `done <n>, unchanged <n>, failed <n>` and the size written.
It exits 0 when every unit was built (or some were and others failed), 1 when
all failed, 2 when something was missing.
