"""
One unit's local model: its render model split into the parts the viewer moves (hull, turret on the yaw bone, gun
on the pitch bone, running gear; a ship's turrets and guns each their own; an aircraft's propellers and rotors), at
three levels of detail (the model's own LODs, simplified piece by piece only where they are over budget), and its
damage-model parts with their armour, written as one `.glb`.

Frame: the viewer's figure frame (x forward, y up, z right, metres) about the model's own origin, which is where
the game puts the unit: War Thunder's model space has z to the left, so z is mirrored and the winding turned.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from .dynmodel import Model
from .units import Unit

# Triangles per level of detail: full (None: the game's finest LOD whole, never simplified), coarse, far. The viewer
# draws the full one from about 120 px on screen, the coarse one from 40 px, the far one below.
BUDGET = {"ground": (None, 12000, 1500), "air": (None, 12000, 1500), "sea": (None, 30000, 4000)}
# The viewer packs a part's positions in 16 bits and its indices in u16: a part holds at most this many vertices
# (a static part over it is split in chunks `hull`, `hull.2`, ...; a jointed one is simplified just enough).
VERT_CAP = 65000
# The far level: the game's first level after the coarse one with at least this many triangles.
FAR_MIN = 600

# What the game never shows as part of the unit: damaged-state copies, effect emitters (fire, flames, the blur
# meshes a propeller or rotor shows at speed), the water-culling helper, crew figures.
_SKIP_ALL = (
    r"_dmg$|_dmg\d|_dmg_|^(skin:)?(fire|flame|smoke|spark)s?(\d+|_\d+)?$|^(skin:)?fire_?fx|jet_flame|flame_|_flame|"
    r"^(skin:)?prop0?[23]_\d+$|blur|_disk$|^disc|water_cull|^skin:.*(gunner|crew|human)"
)
# An aircraft's stores and their pylons come and go with the loadout (the game shows none without one): left out.
_AIR_LOADOUT = (
    r"pylon|^lau|_lau|launcher|^apu_|^aku_|^aero_\d|^ub_|^upk_|^guv_|^b8|^s\d+_|rocket|bomb|torpedo|missile|^aim|"
    r"drop_tank|gal_tank|fueltank|fuel_tank|^ptb|_ptb|^tank\d|^fuel_[lr]|dispenser|container|adapter|holder|upor|"
    r"^dgp|^ecm|^ltc|sniper|litening|damocles|lantirn|tiald|^bdz|^mbd|^pbs|^sppu|^boz|^mfrl|"
    r"^(us|uk|su|ru|de|fr|it|jp|cn|hj|apk|gb|ge|ger|ussr|sw|il)_|phimat|chaff|_pod|pod_|^pod|gunpod|chute|ladder|ledder|"
    r"^flare\d*$|prop_side|^passive_prop"
)
_AIR_SKIP = re.compile(_SKIP_ALL + "|" + _AIR_LOADOUT, re.I)
_GROUND_SKIP = re.compile(_SKIP_ALL, re.I)
_SEA_SKIP = re.compile(_SKIP_ALL, re.I)
# Thin parts that stand off the body (whips, wires, ropes, flags): drawn as `aerial` where they sit on the hull (left
# out of the figure's size); on a turret or a gun mount they turn with it. A radar named `antenna_*` is a rigid
# body of its own and stays in its part.
_AERIAL = re.compile(r"^skin:.*(antenna|anthena|aerial|wire|rope|flag)|^(antenna|anthena|aerial)_?\d*$|^wire|wires|^rope|rope_|flag", re.I)
_AIR_AERIAL = re.compile(r"antenna|aerial|anthena|^wire|wires", re.I)
# An aircraft's landing gear (legs, wheels, doors): `gear.N` per leg, folded into its pivot by the viewer in flight.
_AIR_GEAR = re.compile(r"^(skin:)?(gear|wheel|undercarriage|chassis)(?!.*bay)", re.I)
_GEAR_SIDE = re.compile(r"^(?:skin:)?(?:gear|wheel|undercarriage|chassis)_?([lrcfb])?", re.I)
_GEAR = re.compile(r"^(skin:)?(wheel|track|suspension|sprocket|idler|roller|bogie|caterpillar)", re.I)
_DETACHED_MARGIN = 0.3
_PROP = re.compile(r"^(?:skin:)?prop0?1_(\d+)$", re.I)
# The full LOD's budget is this many times the domain's for sources over four times it (`build`).
LARGE_SOURCE = 3
# Double-sided twins are kept and counted: which of a pair faces out is not known from the mesh alone (a ship's
# deck, a hull's skirt), and the viewer draws a pair once, the side facing the eye (`meshfig.ts`).
KEEP_TWINS = True
# A piece of a part further than this from every other piece of it (box to box, m) is reported as floating.
FLOAT_GAP = 0.3


# Named like a store but part of the airframe (the F-111's crew capsule is its cockpit).
_AIR_KEEP = re.compile(r"^escape_pod", re.I)


def skip_rule(domain: str):
    rx = _AIR_SKIP if domain == "air" else _SEA_SKIP if domain == "sea" else _GROUND_SKIP
    if domain == "air":
        return lambda n: bool(rx.search(n)) and not _AIR_KEEP.search(n)
    return lambda n: bool(rx.search(n))


class Piece(tuple):
    """(verts, faces), unpacking as before, with the look of its surface: `uv` per vertex ((n, 2) float32, NaN where
    a vertex has none; None: no texture coordinates at all) and `mat` per face (the model's material index, int32;
    None: not known)."""

    def __new__(cls, v, f, uv=None, mat=None):
        t = tuple.__new__(cls, (v, f))
        t.uv, t.mat = uv, mat
        return t


def _carry(src, v2: np.ndarray, f2: np.ndarray) -> Piece:
    """A piece remade from `src` (simplified, or its corners snapped): each new vertex takes the texture coordinates
    of the source vertex nearest it, each new face the material of the source face whose middle is nearest."""
    uv, mat = getattr(src, "uv", None), getattr(src, "mat", None)
    if (uv is None and mat is None) or not len(f2):
        return Piece(v2, f2)
    from scipy.spatial import cKDTree

    sv, sf = np.asarray(src[0], np.float64), np.asarray(src[1])
    uv2 = mat2 = None
    if uv is not None:
        uv2 = uv[cKDTree(sv).query(np.asarray(v2, np.float64))[1]]
    if mat is not None:
        mat2 = mat[cKDTree(sv[sf].mean(1)).query(np.asarray(v2, np.float64)[f2].mean(1))[1]]
    return Piece(v2, f2, uv2, mat2)


@dataclass
class Lod:
    parts: dict  # part name -> (verts (n, 3) float32, faces (m, 3) int64), figure frame
    source: int  # the model's LOD it came from
    simplified: bool = False

    @property
    def tris(self) -> int:
        return sum(len(f) for _, f in self.parts.values())


@dataclass
class Built:
    lods: list
    pivots: dict = field(default_factory=dict)  # 'turret' / 'gun' -> xyz, figure frame
    joints: dict = field(default_factory=dict)  # part -> its glb extras (joint, pivot, parent, rest; spin, axis, diameter)
    dm: list = field(default_factory=list)  # (name, verts, faces, armour dict, part)
    box: tuple = None
    notes: list = field(default_factory=list)
    floating: dict = field(default_factory=dict)  # part -> pieces of the full LOD standing apart (FLOAT_GAP)
    twins: int = 0  # double-sided triangles dropped from the finest LOD (the inward one of each pair)


def to_frame(v: np.ndarray) -> np.ndarray:
    out = np.asarray(v, np.float64).copy()
    out[:, 2] = -out[:, 2]
    return out


def _mounts(unit: Unit, model: Model, domain: str) -> dict:
    """A ship's turret and gun bones -> ('turret' | 'gun', its number from 1): each turned weapon its own part."""
    if domain != "sea":
        return {}
    known = set(model.parents) | set(model.skeleton or {})
    out: dict = {}
    k = 0
    for head, gun, _yl, _pl in unit.mounts:
        if head not in known or head in out:
            continue
        k += 1
        out[head] = ("turret", k)
        if gun and gun in known and gun not in out:
            out[gun] = ("gun", k)
    return out


_GEAR_LEG = {"l": 1, "r": 2, "c": 3, "f": 3, "b": 4}


def _part_of(node: str, unit: Unit, parents: dict, domain: str, mounts: dict | None = None) -> str:
    part = _kinematic_part(node, unit, parents, domain, mounts)
    if domain == "air":
        if part == "hull" and _AIR_GEAR.search(node):
            m = _GEAR_SIDE.match(node)
            return f"gear.{_GEAR_LEG.get((m.group(1) or 'c').lower(), 3) if m else 3}"
        if part == "hull" and _AIR_AERIAL.search(node):
            return "aerial"
        return part
    if part in ("hull", "gear") and _AERIAL.search(node):
        return "aerial"
    return part


def _kinematic_part(node: str, unit: Unit, parents: dict, domain: str, mounts: dict | None = None) -> str:
    if domain == "air":
        m = _PROP.match(node)
        return f"rotor.{int(m.group(1))}" if m else "hull"
    bare = node[5:] if node.startswith("skin:") else node
    n, seen = bare, 0
    if domain == "sea":
        while n and seen < 64:
            if mounts and n in mounts:
                kind, k = mounts[n]
                return f"{kind}.{k}"
            n = parents.get(n)
            seen += 1
        return "hull"
    while n and seen < 64:
        if unit.pitch_bone and n == unit.pitch_bone:
            return "gun"
        if unit.yaw_bone and n == unit.yaw_bone:
            return "turret"
        n = parents.get(n)
        seen += 1
    return "gear" if _GEAR.search(node) else "hull"


def _weld(v: np.ndarray, f: np.ndarray, step: float = 1e-3, uv=None, mat=None) -> Piece:
    """Corners closer than `step` made one (with `uv`: only where their texture coordinates match too)."""
    if not len(f):
        return Piece(np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int64),
                     None if uv is None else np.zeros((0, 2), np.float32), None if mat is None else np.zeros(0, np.int32))
    q = np.round(v / step).astype(np.int64)
    if uv is not None:
        q = np.concatenate([q, np.round(np.nan_to_num(uv, nan=-9.0) * 16384).astype(np.int64)], 1)
    _, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    f2 = inv[f]
    ok = (f2[:, 0] != f2[:, 1]) & (f2[:, 1] != f2[:, 2]) & (f2[:, 0] != f2[:, 2])
    f2 = f2[ok]
    used, inv2 = np.unique(f2, return_inverse=True)
    return Piece(v[first][used].astype(np.float32), inv2.reshape(-1, 3),
                 None if uv is None else uv[first][used].astype(np.float32), None if mat is None else mat[ok])


def _untwin(v: np.ndarray, f: np.ndarray, centre: np.ndarray) -> tuple[np.ndarray, int]:
    """Drops the inward triangle of each double-sided pair (the same three corners, either winding): the one whose
    normal points towards the model's middle (a piece's own middle says nothing for a flat plate). Returns the faces
    left and how many were dropped."""
    if len(f) < 2:
        return f, 0
    key = np.sort(f, axis=1)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    dup = cnt[inv] > 1
    if not dup.any():
        return f, 0
    tri = v[f].astype(np.float64)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    outward = ((tri.mean(1) - centre) * n).sum(1)
    keep = np.ones(len(f), bool)
    best: dict = {}
    for i in np.nonzero(dup)[0]:
        g = inv[i]
        j = best.get(g)
        if j is None:
            best[g] = i
        elif outward[i] > outward[j]:
            keep[j] = False
            best[g] = i
        else:
            keep[i] = False
    return f[keep], int((~keep).sum())


def _lod_pieces(model: Model, li: int, unit: Unit, domain: str, skip, detached: set, mounts: dict,
                look=None) -> tuple[dict, int]:
    """Part -> its pieces (one a node: verts, faces), figure frame, welded, without double sides; and the twins dropped."""
    out: dict = {}
    twins = 0
    kept = [to_frame(v) for node, v, f in model.lods[li] if len(f) and not skip(node) and node not in detached]
    if not kept:
        return out, 0
    allv = np.concatenate(kept)
    centre = (allv.min(0) + allv.max(0)) / 2
    # A skinned piece standing clear of every rigid piece (by FLOAT_GAP, box to box) is at its bind pose, not where the
    # game shows it: left out. Rigid pieces sit on their nodes and are all kept.
    rigid = [to_frame(v) for node, v, f in model.lods[li]
             if len(f) and not node.startswith("skin:") and not skip(node) and node not in detached]
    rlo = np.array([v.min(0) for v in rigid]) if rigid else np.zeros((0, 3))
    rhi = np.array([v.max(0) for v in rigid]) if rigid else np.zeros((0, 3))
    for e in model.lods[li]:
        node, v, f = e
        if skip(node) or node in detached or not len(f):
            continue
        mat = getattr(e, "mat", -1)
        if look is not None and look.skip(mat):
            continue  # a shader the game draws as nothing (helpers, effects, blur discs)
        uv = getattr(e, "uv", None)
        if node.startswith("skin:") and len(rlo):
            fv = to_frame(v)
            lo, hi = fv.min(0), fv.max(0)
            gap = np.maximum(0, np.maximum(lo - rhi, rlo - hi)).max(1)
            if gap.min() > FLOAT_GAP:
                continue
        part = _part_of(node, unit, model.parents, domain, mounts)
        v = to_frame(v)
        f = np.asarray(f)[:, ::-1]  # mirrored: turn the winding back
        if domain == "ground":
            # Low-detail models carry a ground plate (huge flat triangles) in their body node.
            e = np.linalg.norm(v[f] - v[np.roll(f, 1, axis=1)], axis=2).max(1)
            if (e > 15).any() and (e <= 15).any():
                f = f[e <= 15]
        if domain == "sea":
            f = f[(v[f][:, :, 1] > -0.05).any(1)]  # what stands above the waterline
        pc = _weld(v, f, uv=uv, mat=np.full(len(f), mat, np.int32))
        v2, f2 = pc
        n = _untwin(v2, f2, centre)[1] if KEEP_TWINS else 0
        if not KEEP_TWINS:
            f2, n = _untwin(v2, f2, centre)
            pc = Piece(v2, f2, pc.uv, None)
        twins += n
        if len(f2):
            out.setdefault(part, []).append(pc)
    return out, twins


def _merge(pieces: list) -> Piece:
    vs, fs, uvs, mats, at = [], [], [], [], 0
    any_uv = any(getattr(p, "uv", None) is not None for p in pieces)
    any_mat = any(getattr(p, "mat", None) is not None for p in pieces)
    for p in pieces:
        v, f = p
        vs.append(v)
        fs.append(f + at)
        at += len(v)
        uv, mat = getattr(p, "uv", None), getattr(p, "mat", None)
        uvs.append(uv if uv is not None else np.full((len(v), 2), np.nan, np.float32))
        mats.append(mat if mat is not None else np.full(len(f), -1, np.int32))
    return Piece(np.concatenate(vs).astype(np.float32), np.concatenate(fs).astype(np.int64),
                 np.concatenate(uvs).astype(np.float32) if any_uv else None,
                 np.concatenate(mats).astype(np.int32) if any_mat else None)


def _detached(model: Model, skip) -> set:
    """Skinned pieces parked outside the rigid parts' box (ammo racks, skirt pieces): their bind pose is not where they show."""
    rigid = [v for n, v, _ in model.parts if not n.startswith("skin:") and not skip(n) and len(v)]
    if not rigid:
        return set()
    allv = np.concatenate(rigid)
    lo, hi = allv.min(0) - _DETACHED_MARGIN, allv.max(0) + _DETACHED_MARGIN
    return {n for n, v, _ in model.parts if n.startswith("skin:") and len(v) and ((v.max(0) < lo).any() or (v.min(0) > hi).any())}


def _decimate(v: np.ndarray, f: np.ndarray, want: int) -> tuple[np.ndarray, np.ndarray]:
    """One piece down to about `want` triangles. Quadric collapses can put a vertex far off: triangles using a vertex
    outside the piece's own box (plus 1%) are dropped; a piece that does not simplify stays as it is."""
    import fast_simplification

    if len(f) <= want:
        return v, f
    lo, hi = v.min(0), v.max(0)
    pad = 0.01 * float((hi - lo).max()) + 1e-3
    try:
        v2, f2 = fast_simplification.simplify(v.astype(np.float64), f.astype(np.int64), target_reduction=1 - want / len(f), agg=5)
    except Exception:  # noqa: BLE001
        return v, f
    if not len(f2):
        return v, f
    bad = ~((v2 >= lo - pad) & (v2 <= hi + pad)).all(1)
    if bad.any():
        f2 = f2[~bad[f2].any(1)]
    v2, f2 = _weld(v2.astype(np.float32), f2.astype(np.int64), 1e-5)
    if len(f2) > want * 1.5:
        # Open, many-edged pieces (an add-on plate, a stowage box) keep their rims under quadric collapses: their
        # corners snapped to a grid, finer first, until they are down to it.
        diag = float(np.linalg.norm(hi - lo)) or 1.0
        for k in (64, 32, 16, 8):
            v3, f3 = _weld(v, f, diag / k)
            if len(f3) and len(f3) < len(f2):
                v2, f2 = v3, f3
            if len(f2) <= want * 1.5:
                break
    return v2, f2



def _simplify(parts: dict, budget: int, size: float) -> dict:
    """Part -> pieces, down to about `budget` triangles in all, each piece on its own: collapses never join two pieces
    (one piece's edge pulled onto another's is what leaves spikes over a turret roof). The gun and turret keep more
    of theirs (a barrel is thin and long, the first thing simplification takes); the hull and running gear share what
    is left. Pieces under 1.5% of the model across are dropped where a part keeps under a quarter."""
    total = _tris(parts)
    if total <= budget:
        return parts
    weight = {"gun": 3.0, "turret": 1.5}
    ratio = budget / total
    keep = {n: min(1.0, ratio * weight[n.split(".")[0]]) for n in parts if n.split(".")[0] in weight}
    kept = sum(int(len(f) * keep[n]) for n, ps in parts.items() if n in keep for _, f in ps)
    rest = sum(len(f) for n, ps in parts.items() if n not in keep for _, f in ps)
    rest_ratio = max(0.02, (budget - kept) / rest) if rest else 1.0
    out = {}
    for name, ps in parts.items():
        r = keep.get(name, rest_ratio)
        out_ps = []
        for pc in ps:
            v, f = pc
            if r < 0.25 and float(np.linalg.norm(v.max(0) - v.min(0))) < 0.015 * size:
                continue
            v2, f2 = _decimate(v, f, max(4, int(round(len(f) * r))))
            if len(f2):
                out_ps.append(pc if v2 is v and f2 is f else _carry(pc, v2, f2))
        if out_ps:
            out[name] = out_ps
    return out


def _simplify_to(parts: dict, budget: int, size: float) -> dict:
    """`_simplify`, again on what it gives while that is still over the budget by more than a tenth (pieces that
    would not go as far as asked leave the others to go further)."""
    out = _simplify(parts, budget, size)
    for _ in range(5):
        if _tris(out) <= budget * 1.05:
            break
        out = _simplify(out, int(budget * budget / _tris(out)), size)
    return out


def _tris(parts: dict) -> int:
    return sum(len(f) for ps in parts.values() for _, f in ps)


def _floating(parts: dict) -> dict:
    """Part -> how many of its pieces stand apart from every other piece of the model, of any part, by more than
    FLOAT_GAP (box to box): a barrel beside its mount or a ship's twin gun is not floating, a stray piece is."""
    every = [(name, v) for name, ps in parts.items() for v, _ in ps]
    if len(every) < 2:
        return {}
    lo = np.array([v.min(0) for _, v in every])
    hi = np.array([v.max(0) for _, v in every])
    out: dict = {}
    for i, (name, _v) in enumerate(every):
        gap = np.maximum(0, np.maximum(lo[i] - hi, lo - hi[i])).max(1)
        gap[i] = np.inf
        if gap.min() > FLOAT_GAP:
            out[name] = out.get(name, 0) + 1
    return out


def _not_floating(parts: dict) -> dict:
    """The parts without their pieces that stand clear of every other piece of the model (FLOAT_GAP)."""
    every = [(name, k, v) for name, ps in parts.items() for k, (v, _) in enumerate(ps)]
    if len(every) < 2:
        return parts
    lo = np.array([v.min(0) for *_, v in every])
    hi = np.array([v.max(0) for *_, v in every])
    drop = set()
    for i, (name, k, _v) in enumerate(every):
        gap = np.maximum(0, np.maximum(lo[i] - hi, lo - hi[i])).max(1)
        gap[i] = np.inf
        if gap.min() > FLOAT_GAP:
            drop.add((name, k))
    out = {name: [pc for k, pc in enumerate(ps) if (name, k) not in drop] for name, ps in parts.items()}
    return {name: ps for name, ps in out.items() if ps}


def _fits16(parts: dict) -> bool:
    return all(len(v) < 65535 for v, _ in parts.values())


def _bone_at(sk: dict, bone: str) -> np.ndarray | None:
    m = sk.get(bone)
    return None if m is None else to_frame(np.asarray(m)[:3, 3][None])[0]


def dm_part(name: str, unit: Unit, domain: str, pivots: dict, joints: dict, mounts: dict, dm_parents: dict | None) -> str:
    """
    The model part a damage-model part moves with (`name` with its `_dm`). From the damage model's own node tree
    (`<model>_dm_skeleton`, `dm_parents`: node -> parent) where it holds the part: the gun when the gun's bone carries
    it, the turret when the turret's bone does (a ship: the mount whose bone does), else the hull - many plates named
    for the turret hang from the tree's root and stay where they are when the turret turns (a hit on them comes at
    the plate's place at rest, whatever the turret's yaw: checked on 36 ground battles, 23,319 hits, every turret and
    gun plate within 0.5 m of the plate it names but 1.6 % of gun hits). Where the tree is missing or does not hold
    the part: by the part's armour group and name.
    """
    if dm_parents and name in dm_parents:
        n, seen = dm_parents.get(name), 0
        while n and seen < 64:
            if domain == "ground":
                if n == unit.pitch_bone and "gun" in pivots:
                    return "gun"
                if n in (unit.pitch_bone, unit.yaw_bone) and "turret" in pivots:
                    return "turret"
            elif n in mounts and f"{mounts[n][0]}.{mounts[n][1]}" in joints:
                return f"{mounts[n][0]}.{mounts[n][1]}"
            n = dm_parents.get(n)
            seen += 1
        if domain == "ground":
            return "hull"
    arm = unit.armour.get(name, {})
    grp = arm.get("group", "")
    if domain == "ground":
        if "gun" in pivots and (grp == "gun" or re.search(r"gun|barrel|breech|mantlet|gun_mask", name)):
            return "gun"
        if "turret" in pivots and (grp == "turret" or "turret" in name):
            return "turret"
    elif name[:-3] in mounts and f"{mounts[name[:-3]][0]}.{mounts[name[:-3]][1]}" in joints:
        return f"{mounts[name[:-3]][0]}.{mounts[name[:-3]][1]}"
    return "hull"


def _chunks(pieces: list, cap: int) -> list:
    """Pieces (verts, faces) in groups of at most `cap` vertices each; a piece over it is cut by its faces."""
    out, cur, n = [], [], 0
    for pc in pieces:
        v, f = pc
        uv, mat = getattr(pc, "uv", None), getattr(pc, "mat", None)
        if len(v) > cap:
            k = 0
            while k < len(f):
                # As many faces as keep the piece's vertices they use under the cap.
                j = min(len(f), k + int(cap * 1.8))
                used = np.unique(f[k:j])
                while len(used) > cap and j - k > 1:
                    j = k + max(1, int((j - k) * 0.85))
                    used = np.unique(f[k:j])
                out.append([Piece(v[used], np.searchsorted(used, f[k:j]).astype(np.int64).reshape(-1, 3),
                                  None if uv is None else uv[used], None if mat is None else mat[k:j])])
                k = j
            continue
        if n + len(v) > cap and cur:
            out.append(cur)
            cur, n = [], 0
        cur.append(pc)
        n += len(v)
    if cur:
        out.append(cur)
    return out


def _fit_parts(pieces: dict, size: float) -> tuple[dict, bool]:
    """Part -> merged (verts, faces), every part under VERT_CAP vertices: a static part (hull, aerial, a ground unit's
    running gear) over it split in chunks (`hull`, `hull.2`, ...: the viewer draws them alike), a jointed one simplified
    just enough. Returns the parts and whether anything was simplified."""
    parts: dict = {}
    cut = False
    for name, ps in pieces.items():
        nv = sum(len(v) for v, _ in ps)
        if nv <= VERT_CAP:
            parts[name] = _merge(ps)
            continue
        base = name.split(".")[0]
        if base in ("hull", "aerial") or name == "gear":
            groups = _chunks(ps, VERT_CAP)
            for k, g in enumerate(groups):
                nm = name if k == 0 else f"{base}.{k + 1}" if "." not in name else f"{name}_{k + 1}"
                while k and (nm in pieces or nm in parts):
                    nm = f"{nm}_{k + 1}"
                parts[nm] = _merge(g)
            continue
        cur = {name: ps}
        for _ in range(4):
            nv = sum(len(v) for v, _ in cur[name])
            if nv <= VERT_CAP:
                break
            nxt = _simplify(cur, int(_tris(cur) * VERT_CAP / nv * 0.9), size)
            cut = True
            if name not in nxt or sum(len(v) for v, _ in nxt[name]) >= nv:
                break  # pieces that do not simplify further
            cur = nxt
        whole = _merge(cur[name])
        v, f = whole
        step = float(np.linalg.norm(v.max(0) - v.min(0))) / 4096 if len(v) else 1.0
        snapped = False
        while len(v) > VERT_CAP:
            # Last resort: corners snapped to a grid, finer first (always fewer vertices).
            v, f = _weld(v, f, step)
            step *= 2
            cut = snapped = True
        parts[name] = _carry(whole, v, f) if snapped else whole
    return parts, cut


def build(model: Model, unit: Unit, dm_nodes: list | None, dm_parents: dict | None = None, look=None) -> Built:
    """`look` (materials.UnitLook, optional): drops what the game draws as nothing and keeps each face's material and
    texture coordinates for the writer."""
    domain = unit.domain
    skip = skip_rule(domain)
    detached = _detached(model, skip)
    mounts = _mounts(unit, model, domain)
    budgets = BUDGET[domain]
    per_lod = []
    twins = 0
    for li in range(len(model.lods)):
        p, n = _lod_pieces(model, li, unit, domain, skip, detached, mounts, look)
        if p:
            if not per_lod:
                twins = n
            per_lod.append((li, p))
    if not per_lod:
        raise ValueError("no geometry left after the skip rules")
    allv = np.concatenate([v for ps in per_lod[0][1].values() for v, _ in ps])
    size = float(np.linalg.norm(allv.max(0) - allv.min(0)))
    lods: list[Lod] = []
    floating: dict = {}
    # The game's own chain of detail, as the game draws it by distance (its LOD0 up close, LOD1 from ~40 m, LOD2 from
    # ~180 m): full = LOD0 whole, coarse = LOD1, far = the next one with at least FAR_MIN triangles (else the smallest).
    # Only a model without such a level gets one simplified from the level before (`BUDGET`): simplification folds
    # open plates and tracks, the game's own levels do not.
    chain = [per_lod[0]]
    rest = [(li, p) for li, p in per_lod[1:] if _tris(p) < _tris(per_lod[0][1])]
    if rest:
        chain.append(rest[0])
        far = [(li, p) for li, p in rest[1:] if _tris(p) >= FAR_MIN]
        tail = [(li, p) for li, p in rest[1:]]
        if far:
            chain.append(far[0])
        elif tail:
            chain.append(tail[0])
    for k, budget in enumerate(budgets):
        if k < len(chain):
            src, pieces, simplified = chain[k][0], chain[k][1], False
        else:
            src = lods[-1].source
            pieces = _simplify_to(last_pieces, min(budget, max(12, _tris(last_pieces) // 3)), size)
            simplified = True
        last_pieces = pieces
        if not lods:
            floating = _floating(pieces)
        parts, cut = _fit_parts(pieces, size)
        simplified = simplified or cut
        lod = Lod(parts, src, simplified)
        if budget is not None and lod.simplified and "gun" in lod.parts:
            # A long thin barrel is what simplification breaks first: the gun is taken whole from the model's finest
            # LOD whose gun fits a fifth of the budget.
            cap = max(300, budget // 5)
            whole = next((_merge(p["gun"]) for _li, p in per_lod if "gun" in p and _tris({"gun": p["gun"]}) <= cap), None)
            if whole is not None:
                lod.parts["gun"] = whole
        lods.append(lod)
    b = Built(lods, twins=twins, floating=floating)
    b.look = look
    full = lods[0].parts
    allv = np.concatenate([v for v, _ in full.values()])
    b.box = (allv.min(0).tolist(), allv.max(0).tolist())
    sk = model.skeleton or {}
    for part, bone in (("turret", unit.yaw_bone), ("gun", unit.pitch_bone)):
        if domain == "ground" and bone and bone in sk and any(part in lod.parts for lod in lods):
            b.pivots[part] = to_frame(sk[bone][:3, 3][None])[0].round(4).tolist()
    if "gun" in b.pivots and "turret" not in b.pivots:
        b.notes.append("gun without a turret bone: drawn on the hull")
    if "turret" in b.pivots:
        b.joints["turret"] = {"joint": "yaw", "pivot": b.pivots["turret"]}
    if "gun" in b.pivots:
        b.joints["gun"] = {"joint": "pitch", "pivot": b.pivots["gun"], "parent": "turret" if "turret" in b.pivots else None}
    # A ship's turrets, each about its own bone, facing the way its muzzle points as built (aft turrets backwards).
    for bone, (kind, k) in mounts.items():
        name = f"{kind}.{k}"
        at = _bone_at(sk, bone)
        if at is None or name not in full:
            continue
        if kind == "turret":
            gun = full.get(f"gun.{k}")
            pts = (gun[0] if gun is not None else full[name][0]) - at
            c = pts[int(np.argmax(pts[:, 0] ** 2 + pts[:, 2] ** 2))]  # the muzzle: the gun's point furthest out
            rest = float(np.arctan2(c[2], c[0])) if abs(c[0]) + abs(c[2]) > 1e-3 else 0.0
            b.joints[name] = {"joint": "yaw", "pivot": at.round(4).tolist(), "rest": round(rest, 4)}
        else:
            b.joints[name] = {"joint": "pitch", "pivot": at.round(4).tolist(), "parent": f"turret.{k}"}
    for name in [n for n in b.joints if n.startswith("gun.")]:
        if b.joints[name].get("parent") not in b.joints:
            b.joints[name]["parent"] = None
    # Propellers and rotors: the hub (its bone, else the middle of the blades), the shaft along the blades' thinnest
    # extent, and the diameter.
    for name, (v, _f) in full.items():
        if not name.startswith("rotor."):
            continue
        lo, hi = v.min(0), v.max(0)
        ext = hi - lo
        at = _bone_at(sk, f"prop01_{name.split('.')[1]}")
        hub = at if at is not None and ((at >= lo - 0.05) & (at <= hi + 0.05)).all() else (lo + hi) / 2
        axis = [0.0, 0.0, 0.0]
        axis[int(np.argmin(ext))] = 1.0
        b.joints[name] = {"spin": "rotor", "pivot": np.asarray(hub, float).round(4).tolist(), "axis": axis,
                          "diameter": round(float(np.sort(ext)[1:].max()), 3)}
    # An aircraft's landing gear: each leg folds into its pivot in flight (the viewer's `retract`): the middle of the
    # leg's top, where it hangs from the wing or the fuselage.
    for name, (v, _f) in full.items():
        if domain != "air" or not name.startswith("gear.") or not len(v):
            continue
        y0, y1 = float(v[:, 1].min()), float(v[:, 1].max())
        top = v[v[:, 1] >= y1 - 0.15 * (y1 - y0)]
        b.joints[name] = {"retract": True, "pivot": np.asarray(top.mean(0), float).round(4).tolist()}
    for name, v, f in dm_nodes or []:
        if not name.endswith("_dm"):
            continue
        v2, f2 = _weld(to_frame(v), np.asarray(f)[:, ::-1])
        if not len(f2):
            continue
        arm = unit.armour.get(name, {})
        b.dm.append((name, v2, f2, arm, dm_part(name, unit, domain, b.pivots, b.joints, mounts, dm_parents)))
    return b
