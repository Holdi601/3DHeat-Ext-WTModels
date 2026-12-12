---
title: dmparts
nav_order: 8
---

# `dmparts`: armour on the part it moves with

**What it does:** goes through a built pack's ground vehicles and ships and
puts each damage-model part (armour plates, modules) on the model part it
moves with - the hull, the turret, the gun - from the damage model's own
tree. Only the parts' `part` labels inside the `.glb` files change; nothing is
rebuilt. Use it on a pack built before 0.2.3; newer builds do this already.

```bash
heat3d-wt-models dmparts
```

```text
<n> files with a damage-model tree: <m> changed, <k> parts moved to the part they move with
```

It needs the game and a built pack, and exits 2 when either is missing.
Aircraft are left as they are.
