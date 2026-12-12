---
title: catalog
nav_order: 4
---

# `catalog`: every unit as a list

**What it does:** writes `<levels>/warthunder/catalog.json`: every unit of your
install with its display name, class, nation, rank and battle ratings (arcade,
realistic, simulator), and the pack's model file where the unit has been
built. The viewer uses it for the units' names and classes in your War
Thunder matches.

```bash
heat3d-wt-models catalog
```

```text
<n> units (<m> with a model) in C:\Users\<you>\AppData\Local\3DHeat\levels\warthunder\catalog.json
```

It takes seconds and needs no [`build`](build.md); run it again after a build
so each unit points at its model. The file is written next to the pack's
folder: two levels up from `--out`, in `warthunder/`.

Each item: `id` (the game's unit id), `kind` `vehicle`, `name` (short name),
`longName` (when the long name differs), `domain` (`ground`, `air`, `sea`),
`type`, `class` (`tank`, `fighter`, `destroyer`, ...), `nation`, `rank`,
`br` {`ab`, `rb`, `sb`}, `key` and `model` (`model-packs/warthunder/<file>`).
