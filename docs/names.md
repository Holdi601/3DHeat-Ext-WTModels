---
title: names
nav_order: 5
---

# `names`: real names into a built pack

**What it does:** writes each unit's real name, from the game's own English
text, into a built pack's `model-pack.json`: `name` the short one, `names` the
long one when it differs. [`build`](build.md) does this at its end already; run
`names` alone to refresh them without building anything.

```bash
heat3d-wt-models names
```

```text
names for <n> of <m> units
```

It needs the game and a built pack (`model-pack.json` in the pack folder); it
exits 2 when either is missing.
