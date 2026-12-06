"""
Writes a unit's model as `.glb`, in the layout the viewer's model pack loader reads:

- the scene's root node `unit` carries `extras` {unit, kind, domain, anchor, box, pivots};
- children `lod0`, `lod1`, `lod2` (full, coarse, far), each with one mesh node per part: `hull`, `gear` (running
  gear, drawn in the track colour), `turret` (extras {joint: 'yaw', pivot}) and `gun` (extras {joint: 'pitch',
  pivot, parent: 'turret' or none}); a ship's `turret.N` (extras {joint: 'yaw', pivot, rest}: the yaw it was built
  facing, PI for an after turret) and `gun.N` (parent `turret.N`); an aircraft's `rotor.N` (a propeller or rotor:
  extras {spin: 'rotor', pivot, axis, diameter});
- child `dm`: one node per damage-model part, `dm:<name>`, extras {part, group, class, mm, through, hp}.

Positions are float32 in the figure frame (x forward, y up, z right, metres); indices u16 where they fit, else u32.
`asset.extras` holds {source, version, game, gameBuild, unit, scale}.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np


class _Bin:
    def __init__(self):
        self.chunks: list[bytes] = []
        self.size = 0
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def add(self, data: bytes, target: int) -> int:
        pad = (-self.size) % 4
        if pad:
            self.chunks.append(b"\0" * pad)
            self.size += pad
        self.views.append({"buffer": 0, "byteOffset": self.size, "byteLength": len(data), "target": target})
        self.chunks.append(data)
        self.size += len(data)
        return len(self.views) - 1

    def mesh(self, v: np.ndarray, f: np.ndarray) -> dict:
        v = np.ascontiguousarray(v, np.float32)
        pv = self.add(v.tobytes(), 34962)
        self.accessors.append({"bufferView": pv, "componentType": 5126, "count": len(v), "type": "VEC3",
                               "min": v.min(0).tolist(), "max": v.max(0).tolist()})
        pa = len(self.accessors) - 1
        idx = np.ascontiguousarray(f.reshape(-1), np.uint16 if len(v) < 65536 else np.uint32)
        iv = self.add(idx.tobytes(), 34963)
        self.accessors.append({"bufferView": iv, "componentType": 5123 if idx.dtype == np.uint16 else 5125,
                               "count": len(idx), "type": "SCALAR"})
        return {"primitives": [{"attributes": {"POSITION": pa}, "indices": len(self.accessors) - 1, "mode": 4}]}


def write_unit_glb(path: Path, built, meta: dict, asset_extras: dict) -> int:
    b = _Bin()
    meshes: list[dict] = []
    nodes: list[dict] = [{"name": "unit", "children": [], "extras": meta}]

    def add_node(name: str, parent: int, v=None, f=None, extras=None) -> int:
        n: dict = {"name": name}
        if v is not None and len(f):
            meshes.append(b.mesh(v, f))
            n["mesh"] = len(meshes) - 1
        if extras:
            n["extras"] = extras
        nodes.append(n)
        i = len(nodes) - 1
        nodes[parent].setdefault("children", []).append(i)
        return i

    for k, lod in enumerate(built.lods):
        li = add_node(f"lod{k}", 0, extras={"sourceLod": lod.source, "simplified": lod.simplified, "triangles": lod.tris})
        order = {"hull": 0, "gear": 1, "turret": 2, "gun": 3, "rotor": 4}

        def rank(n: str):
            base, _, k = n.partition(".")
            return (int(k) if k.isdigit() else 0, order.get(base, 9), n)

        for part in sorted(lod.parts, key=rank):
            v, f = lod.parts[part]
            add_node(part, li, v, f, built.joints.get(part))
    if built.dm:
        di = add_node("dm", 0)
        for name, v, f, arm, part in built.dm:
            add_node(f"dm:{name}", di, v, f, {"part": part, **arm})
    gltf = {
        "asset": {"version": "2.0", "generator": asset_extras.get("source", ""), "extras": asset_extras},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": meshes,
        "buffers": [{"byteLength": b.size}],
        "bufferViews": b.views,
        "accessors": b.accessors,
    }
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binb = b"".join(b.chunks)
    binb += b"\0" * ((-len(binb)) % 4)
    total = 12 + 8 + len(js) + 8 + len(binb)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".glb.part")
    with tmp.open("wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        fh.write(struct.pack("<II", len(binb), 0x004E4942) + binb)
    tmp.replace(path)
    return total
