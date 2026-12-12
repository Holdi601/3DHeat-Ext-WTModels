---
title: hitparts
nav_order: 6
---

# `hitparts`: the names of hit parts

**What it does:** writes `hit-parts.json` into the pack folder: the
damage-model part names that War Thunder replays number their hits by, in
that order. With it the viewer can say which part a hit struck (engine,
turret ring, a crew member, ...). [`build`](build.md) writes it too; run
`hitparts` alone to get just this file, in seconds.

```bash
heat3d-wt-models hitparts
```

```text
<n> hit part names in <pack folder>\hit-parts.json
```

The file: `{"format": "3dheat-hit-parts", "version": 1, "game": "warthunder",
"gameBuild": ..., "names": [...]}`. It exits 2 when the game or the output
folder is missing.
