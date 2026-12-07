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

With the unit's materials (0.4.0): a part's mesh has one primitive per material, each with TEXCOORD_0 (float32;
v = 0 at the image's top) where it has a texture, and COLOR_0 (unsigned bytes, normalized, sRGB-encoded as the
viewer reads vertex colours) on every primitive: the material's colour, so an untextured or far draw is right too.
Materials: baseColorTexture (one baked base-colour image per colour map, JPEG, PNG where its alpha cuts), the
factor [1, 1, 1, a] with a texture and the colour (linear) without; alphaMode MASK + alphaCutoff for alpha-tested
parts, BLEND for glass; doubleSided where the game draws both sides; extras {kind, shader}. Images are shared by
every level of detail.

0.5.0: the finest level's materials add normalTexture and metallicRoughnessTexture (+ occlusionTexture where the game
has ambient occlusion), the coarser levels the map's average as roughness/metallic factors; the unit's skins as
KHR_materials_variants (root `variants`: `default` first, then the skins; per primitive `mappings` for the materials a
skin changes).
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
        view = {"buffer": 0, "byteOffset": self.size, "byteLength": len(data)}
        if target:
            view["target"] = target
        self.views.append(view)
        self.chunks.append(data)
        self.size += len(data)
        return len(self.views) - 1

    def prim(self, v: np.ndarray, f: np.ndarray, uv=None, colour=None, material=None) -> dict:
        v = np.ascontiguousarray(v, np.float32)
        pv = self.add(v.tobytes(), 34962)
        self.accessors.append({"bufferView": pv, "componentType": 5126, "count": len(v), "type": "VEC3",
                               "min": v.min(0).tolist(), "max": v.max(0).tolist()})
        attrs = {"POSITION": len(self.accessors) - 1}
        if uv is not None:
            tv = self.add(np.ascontiguousarray(uv, np.float32).tobytes(), 34962)
            self.accessors.append({"bufferView": tv, "componentType": 5126, "count": len(v), "type": "VEC2"})
            attrs["TEXCOORD_0"] = len(self.accessors) - 1
        if colour is not None:
            c = np.empty((len(v), 4), np.uint8)
            c[:] = np.asarray(colour, np.uint8)
            cv = self.add(c.tobytes(), 34962)
            self.accessors.append({"bufferView": cv, "componentType": 5121, "normalized": True, "count": len(v),
                                   "type": "VEC4"})
            attrs["COLOR_0"] = len(self.accessors) - 1
        idx = np.ascontiguousarray(f.reshape(-1), np.uint16 if len(v) < 65536 else np.uint32)
        iv = self.add(idx.tobytes(), 34963)
        self.accessors.append({"bufferView": iv, "componentType": 5123 if idx.dtype == np.uint16 else 5125,
                               "count": len(idx), "type": "SCALAR"})
        out = {"attributes": attrs, "indices": len(self.accessors) - 1, "mode": 4}
        if material is not None:
            out["material"] = material
        return out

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


def _srgb8(c) -> list[int]:
    return [int(round(min(1.0, max(0.0, float(x))) * 255)) for x in c[:3]] + [255]


def _lin(c: float) -> float:
    c = min(1.0, max(0.0, float(c)))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


class _Looks:
    """The unit's glTF materials, textures and images, made as the primitives ask for them."""

    def __init__(self, look, b: _Bin):
        self.look, self.b = look, b
        self.materials: list[dict] = []
        self.textures: list[dict] = []
        self.images: list[dict] = []
        self._mat: dict = {}
        self._tex: dict = {}
        self.encoded = None
        self.enc_n: list = []
        self.enc_mr: list = []
        if look is not None and look.images:
            from .materials import BUDGET, NORMAL_BUDGET, encode_images

            alpha = [False] * len(look.images)
            for mi, k in look.image_of.items():
                m = look.mats.get(mi)
                if m is not None and m.alpha != "OPAQUE":
                    alpha[k] = True
            for v in look.variants:
                for mi, k in v.image_of.items():
                    m = look.mats.get(mi)
                    if m is not None and m.alpha != "OPAQUE":
                        alpha[k] = True
            # The default look's images and each variant's take their own budget.
            self.encoded = [None] * len(look.images)
            groups = sorted(set(look.group)) if look.group else [0]
            for g in groups:
                ks = [k for k in range(len(look.images)) if (look.group[k] if look.group else 0) == g]
                for k, e in zip(ks, encode_images([look.images[k] for k in ks], [alpha[k] for k in ks], BUDGET)):
                    self.encoded[k] = e
            if look.normals or look.mrs:
                both = encode_images(list(look.normals) + list(look.mrs), [False] * (len(look.normals) + len(look.mrs)),
                                     NORMAL_BUDGET, 90)
                self.enc_n, self.enc_mr = both[: len(look.normals)], both[len(look.normals):]

    def texture(self, k: int, kind: str = "base") -> int:
        if (kind, k) not in self._tex:
            data, mime = (self.encoded if kind == "base" else self.enc_n if kind == "normal" else self.enc_mr)[k]
            view = self.b.add(data, None)
            self.images.append({"bufferView": view, "mimeType": mime})
            self.textures.append({"source": len(self.images) - 1, "sampler": 0})
            self._tex[(kind, k)] = len(self.textures) - 1
        return self._tex[(kind, k)]

    def material(self, mi: int, textured: bool, fine: bool = True, variant: int = -1) -> int:
        """`fine`: the finest level (normal and metallic-roughness maps); `variant`: index in look.variants."""
        look = self.look
        fine = bool(fine and textured and look is not None and (mi in look.normal_of or mi in look.mr_of))
        key = (mi, textured, fine, variant)
        if key in self._mat:
            return self._mat[key]
        m = look.mats.get(mi) if look is not None else None
        v = look.variants[variant] if look is not None and variant >= 0 else None
        baked = (v.baked if v is not None else look.baked).get(mi) if look is not None else None
        colour = baked.colour if baked is not None else (0.5, 0.5, 0.5)
        a = baked.alpha if baked is not None else 1.0
        rough, metal = look.factors.get(mi, (1.0, 0.0)) if look is not None else (1.0, 0.0)
        pbr: dict = {"metallicFactor": metal, "roughnessFactor": rough}
        if textured:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, a]
            k = (v.image_of if v is not None else look.image_of)[mi]
            pbr["baseColorTexture"] = {"index": self.texture(k)}
        else:
            pbr["baseColorFactor"] = [round(_lin(c), 5) for c in colour] + [a]
        out: dict = {"name": f"{m.shader if m else 'unknown'}#{mi}" + (f"@{v.skin.name}" if v is not None else ""),
                     "pbrMetallicRoughness": pbr}
        if fine:
            if mi in look.mr_of:
                k = look.mr_of[mi]
                pbr["metallicRoughnessTexture"] = {"index": self.texture(k, "mr")}
                pbr["metallicFactor"] = pbr["roughnessFactor"] = 1.0
                if k in look.mr_ao:
                    out["occlusionTexture"] = {"index": self.texture(k, "mr")}
            if mi in look.normal_of:
                out["normalTexture"] = {"index": self.texture(look.normal_of[mi], "normal"), "texCoord": 0, "scale": 1}
        if m is not None:
            if m.alpha == "BLEND":
                out["alphaMode"] = "BLEND"
            elif m.alpha == "MASK" and textured:
                out["alphaMode"] = "MASK"
                out["alphaCutoff"] = round(m.cutoff, 3)
            if m.two_sided:
                out["doubleSided"] = True
            ex = {"shader": m.shader}
            if m.kind:
                ex["kind"] = m.kind
            out["extras"] = ex
        self.materials.append(out)
        self._mat[key] = len(self.materials) - 1
        return self._mat[key]

    def colour(self, mi: int) -> list[int]:
        baked = self.look.baked.get(mi) if self.look is not None else None
        return _srgb8(baked.colour if baked is not None else (0.5, 0.5, 0.5))

    def mesh(self, piece, fine: bool = True) -> dict:
        v, f = piece
        mats, uv = getattr(piece, "mat", None), getattr(piece, "uv", None)
        if self.look is None or mats is None:
            return self.b.mesh(v, f)
        prims = []
        for mi in np.unique(mats):
            mi = int(mi)
            sel = f[mats == mi]
            used, inv = np.unique(sel, return_inverse=True)
            fv = inv.reshape(-1, 3)
            puv = uv[used] if uv is not None else None
            textured = (mi in self.look.image_of and puv is not None and bool(np.isfinite(puv).all()))
            p = self.b.prim(v[used], fv, puv if textured else None, self.colour(mi), self.material(mi, textured, fine))
            if textured:
                maps = [{"material": self.material(mi, True, fine, i), "variants": [i + 1]}
                        for i, var in enumerate(self.look.variants) if mi in var.image_of]
                if maps:
                    p["extensions"] = {"KHR_materials_variants": {"mappings": maps}}
            prims.append(p)
        return {"primitives": prims}

    def variants(self) -> list[dict]:
        """The root's KHR_materials_variants list: the default first (index 0), then the unit's skins."""
        if self.look is None or not self.look.variants:
            return []
        d = self.look.default_skin
        first = {"name": "default", "extras": d.extras(True) if d is not None else {"default": True, "source": "default"}}
        return [first] + [{"name": v.skin.name, "extras": v.skin.extras(False)} for v in self.look.variants]


def write_unit_glb(path: Path, built, meta: dict, asset_extras: dict) -> int:
    b = _Bin()
    looks = _Looks(getattr(built, "look", None), b)
    meshes: list[dict] = []
    nodes: list[dict] = [{"name": "unit", "children": [], "extras": meta}]

    def add_node(name: str, parent: int, v=None, f=None, extras=None, fine: bool = True) -> int:
        n: dict = {"name": name}
        if v is not None and (f is True or len(f)):
            meshes.append(looks.mesh(v, fine) if f is True else b.mesh(v, f))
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
            piece = lod.parts[part]
            if len(piece[1]):
                add_node(part, li, piece, True, built.joints.get(part), fine=k == 0)
            else:
                add_node(part, li, None, None, built.joints.get(part))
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
    if looks.materials:
        gltf["materials"] = looks.materials
    variants = looks.variants()
    if variants:
        gltf["extensionsUsed"] = ["KHR_materials_variants"]
        gltf["extensions"] = {"KHR_materials_variants": {"variants": variants}}
    if looks.images:
        gltf["images"] = looks.images
        gltf["textures"] = looks.textures
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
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
