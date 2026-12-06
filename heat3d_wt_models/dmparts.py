"""
The damage-model parts of a vehicle: the named nodes of its collision resource (`<model>_collision`), as triangles.

The resource layout is the one `heat3d_ext_warthunder.collision` reads (from the Dagor Engine's BSD-3-Clause
source); this reader also keeps each node's name, from the name pool (array 9; a node record's first word is its
offset there), so every `*_dm` part can be matched with its armour in the unit's `DamageParts`.
"""

from __future__ import annotations

import struct

import numpy as np

from ._deps import collision as C
from ._deps import oodle

_ARRAYS = 11


def read_named(blob: bytes) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """(node name, vertices (n, 3) in the model's space, triangles) of every node with geometry."""
    (label,) = struct.unpack_from("<I", blob, 0)
    if label & 0xFFFF0000 != C.COLLISION_CLASS or label & 0xFFFF != 3:
        raise C.CollisionError("not a collision resource this reader knows")
    (word,) = struct.unpack_from("<I", blob, 4)
    fmt, n = word >> 30, word & 0x3FFFFFFF
    body = blob[8: 8 + n]
    if fmt == 2:
        (src,) = struct.unpack_from("<i", body, 0)
        body = oodle.decompress(body[4:], src)
    elif fmt == 1:
        import zstandard

        body = zstandard.ZstdDecompressor().decompressobj().decompress(body)
    r = C._Reader(body)
    head = r.take(108)
    counts = struct.unpack_from(f"<{_ARRAYS}I", head, 64)
    n_nodes = counts[0]
    r.take(8 * n_nodes)
    nodes, tms, geo = [], [], {}
    pool = b""
    for aid in range(_ARRAYS):
        if aid == 0:
            for _ in range(n_nodes):
                rec = r.take(48)
                name_at, n_idx = struct.unpack_from("<II", rec, 0)
                ntype = rec[19]
                lo, hi = struct.unpack_from("<3f", rec, 20), struct.unpack_from("<3f", rec, 32)
                nodes.append((name_at, n_idx, ntype, lo, hi))
        elif aid == 1:
            tms = [np.frombuffer(r.take(48), "<f4").reshape(4, 3) for _ in range(n_nodes)]
        elif aid == 4:
            for k, (_na, n_idx, ntype, lo, hi) in enumerate(nodes):
                if n_idx:
                    # A mesh node's vertices are in its own frame (most swap y and z): its matrix puts them in the model's.
                    v, f = C._chunk(r)
                    if tms and len(v):
                        v = np.asarray(v, np.float64) @ tms[k][:3] + tms[k][3]
                    geo[k] = (v, f)
                elif ntype in (C.TYPE_BOX, C.TYPE_SPHERE, C.TYPE_CAPSULE) and C._sane(lo, hi) and all(a < b for a, b in zip(lo, hi)):
                    v, f = C._box(lo, hi)
                    if tms:
                        v = v @ tms[k][:3] + tms[k][3]
                    geo[k] = (v, f)
        elif aid == 9:
            pool = r.take(counts[9])
        elif aid != 5 and counts[aid]:
            r.take(counts[aid] * C._ELEM[aid])
    out = []
    for k, (name_at, _n, _t, _lo, _hi) in enumerate(nodes):
        if k not in geo or name_at >= len(pool):
            continue
        end = pool.find(b"\0", name_at)
        name = pool[name_at: end if end >= 0 else len(pool)].decode("latin1")
        v, f = geo[k]
        if len(v) and len(f) and np.isfinite(v).all() and np.abs(v).max() < 1e5:
            out.append((name, np.asarray(v, np.float32), np.asarray(f, np.int64)))
    return out
