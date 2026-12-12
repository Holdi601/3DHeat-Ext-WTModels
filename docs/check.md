---
title: check
nav_order: 3
---

# `check`: what is found, what is missing

**What it does:** looks for everything a [`build`](build.md) needs and says what
it found. It reads nothing else and writes nothing.

```bash
heat3d-wt-models check
heat3d-wt-models check --game "D:\Games\War Thunder" --out D:\3DHeat\levels\model-packs\warthunder
```

```text
War Thunder: D:\Games\War Thunder
Oodle:       D:\Games\War Thunder\<oodle library>
output:      D:\3DHeat\levels\model-packs\warthunder
```

It checks:

| What | Found from | When it is missing |
|---|---|---|
| the game | `--game`, `HEAT3D_WT_GAME`, Steam libraries, the usual folders | give the folder with `aces.vromfs.bin` |
| the Oodle library | your own War Thunder install, or `HEAT3D_OODLE` | point `HEAT3D_OODLE` at the file in your install |
| the mesh simplifier | `fast-simplification` (installed with the tool) | `pip install fast-simplification` |
| the output folder | `--out`, or `HEAT3D_LEVELS` | give `--out <folder>` or set `HEAT3D_LEVELS` |

Each missing piece is one `MISSING  ...` line; the exit status is 0 when nothing
is missing, 1 otherwise.

The standalone program answers the same as JSON for scripts and the 3DHeat
app: `heat3d-wt-models --check --json`.
