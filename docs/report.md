---
title: report
nav_order: 7
---

# `report`: units to look at

**What it does:** reads a built pack's `model-pack.json` and lists the units
whose finest level of detail has pieces standing apart from the model
(`floating`) or more triangles than its budget (`over`). It reads no game
files and changes nothing.

```bash
heat3d-wt-models report
```

```text
floating  <unit>: hull 2
over      <unit>: <n> triangles
<n> units: <a> with floating pieces, <b> over budget, <c> from another tool version
```

A few floating pieces are usually details the game itself places a little away
from the body. Units "from another tool version" were built by an older
version; [`build`](build.md) rebuilds them. It exits 2 when there is no pack.
