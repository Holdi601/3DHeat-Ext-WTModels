"""
A unit's materials: what each of its shader materials looks like, as one base-colour image and a colour.

LOCAL ONLY, like the rest of this tool: the images are the user's own install's textures and stay in the local pack.

Where it comes from (the Dagor Engine's BSD-3-Clause source and the files themselves; nothing disassembled):

- `content/base/res/dynModelDesc.bin` (and the patch folder's, which wins): a binary BLK, one block per model, with
  `tex` (the texture names the model uses, in order) and `matR` / `matS` (its rigid and skinned materials: `cls` the
  shader, `par` its parameters as `name=value` lines, `diff` a colour, `two_sided`, `t0`..`tN` indices into `tex`).
  A model's mesh element names its material by index in `matR` (`matS` for skins).
- Texture packs (`*.dxp.bin`, read with heat3d-ext-warthunder's `dxp`/`terrain` readers): a texture `name` in the
  base packs holds the top level up to 512 px, `name$hq` in content.hq the 2048 px one (its lower levels the game
  makes when it loads it).
- The shaders' slots: `t0` the colour map (`_c`, `_a`, `_d`) on every shader; on the painted vehicle shaders
  (`dynamic_masked_tank`, `dynamic_masked_ship`) `t1` is the camouflage, laid on with the second texture coordinates
  where the colour map's alpha says the surface is painted; `t2` the packed normal map (`_n`: R smoothness, G normal
  y, B metalness, A normal x; DirectX, green down - checked on the files: the curl of the stored normals has the
  DirectX sign on every sample); `t3` the ambient occlusion (`_ao`, grey). Alpha-tested shaders (`*_atest`, an
  `atest` parameter) cut the colour map's alpha at `atest`/255; glass shaders are see-through with their `opacity`.

What is baked: the colour map with the camouflage laid onto its painted area as the game's shader does it (the
Dagor Engine's ray-tracing surface code, rt_surface_params.dshl, BSD-3-Clause, spells the camouflage blend out:
in linear colour lerp(colour map, camo * lerp(0.5, 1, saturate(alpha + 0.25)^4), alpha); a skin's `camo_skin_tex`
picture over the camouflage where its alpha says). The normal map as a glTF one (green flipped, z rebuilt) and a
metallic-roughness map (R occlusion, G 1 - smoothness, B metalness; the paint's own smoothness and no metal where
painted), both at most 512 px, finest level only. Skins (skins.py) as material variants: the materials a skin
changes baked again with its textures. Detail maps are left out. Effects, blur discs and helper shaders are not
drawn at all.
"""

from __future__ import annotations

import gzip
import io
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ._deps import vromfs  # noqa: F401  (heat3d-ext-warthunder on the path)

# Shaders the game draws as nothing the viewer should show: helpers, effects, damage overlays, blur discs.
SKIP_SHADERS = {
    "dynamic_null", "water_cut_mask", "hatching", "hatching_vcolor", "glass_crack", "aces_weapon_fire",
    "dynamic_lightning_bolt", "propeller_front", "propeller_side", "dynamic_deferred_modulate2x_decal",
    "dynamic_modulate2x_diffuse_decal", "rendinst_modulate2x_diffuse_decal", "collimator", "dynamic_tele",
}
GLASS_SHADERS = {
    "dynamic_glass_chrome", "dynamic_pbr_glass", "dynamic_masked_glass_chrome", "dynamic_simple_glass",
    "dynamic_glass_tone", "dynamic_glass_chrome_helicopter", "dynamic_mirror",
}
PAINTED_SHADERS = {"dynamic_masked_tank", "dynamic_masked_ship"}
DECAL_SHADERS = {"dynamic_combined_detailed_decal", "dynamic_combined_decal", "dynamic_deferred_decal",
                 "dynamic_blend_diffuse_decal", "dynamic_combined_mixed_decal", "rendinst_blend_diffuse_decal"}
LIGHT_SHADERS = {"dynamic_illum", "dynamic_illum_anim", "dynamic_illum_frame", "dynamic_emissive",
                 "dynamic_tank_selfillum"}
CUTOUT_SHADERS = {"dynamic_tank_atest", "dynamic_tank_net_atest", "dynamic_translucency", "dynamic_tank_foliage",
                  "dynamic_alpha_blend", "dynamic_layered_atest", "dynamic_hair", "propeller_helicopter"}
# The light grey-blue the game's clear glass shows against the sky, where a glass material names no colour.
GLASS_COLOUR = (0.55, 0.62, 0.66)
GLASS_OPACITY = 0.35
# Longest side of a unit's images, and the encoded bytes all of a unit's images may take.
MAX_SIDE = 1024
BUDGET = 3_000_000
# The normal and metallic-roughness maps of a unit (finest level, at most NORMAL_SIDE px) may take this many bytes.
NORMAL_BUDGET = 2_000_000
NORMAL_SIDE = 512


def _blk_file(path: Path):
    """A standalone binary BLK file (form byte 1, or 2: a 24-bit size and a zstd frame)."""
    import zstandard

    b = path.read_bytes()
    if b[0] == 2:
        n = int.from_bytes(b[1:4], "little")
        inner = zstandard.ZstdDecompressor().decompressobj().decompress(b[4:4 + n])
        return vromfs.parse_blk_dump(inner[1:])
    if b[0] == 1:
        return vromfs.parse_blk_dump(b[1:])
    raise ValueError(f"{path.name}: BLK form {b[0]} not read")


def load_desc(res_root: Path) -> dict:
    """Model name -> its block in dynModelDesc.bin, the patch folder's entries first."""
    from .dynmodel import patch_root

    out: dict = {}
    roots = [patch_root(res_root), res_root]
    for root in roots:
        p = root / "dynModelDesc.bin" if root is not None else None
        if p is None or not p.is_file():
            continue
        try:
            blk = _blk_file(p)
        except Exception:  # noqa: BLE001  a desc we cannot read leaves the models colourless, not broken
            continue
        for b in blk.blocks:
            out.setdefault(b.name, b)
    return out


# --- the install's textures --------------------------------------------------------------------------------------


def _pack_files(game: Path) -> list[Path]:
    """Every texture pack, the patch folder's first, then the base packs, then the high-quality ones."""
    content = game / "content"
    hq = game / "content.hq"
    patch = game / "patch"
    out = []
    for root in (patch / "content", patch / "content.hq", content, hq):
        if root.is_dir():
            out += sorted(root.rglob("*.dxp.bin"))
    return out


class TextureIndex:
    """Texture name -> the pack holding it (the first pack naming it with data), cached beside the pack."""

    def __init__(self, game: Path, cache: Path | None = None, game_build: str = ""):
        self.game = Path(game)
        self.where: dict[str, str] = {}
        if cache is not None and cache.is_file():
            try:
                doc = json.loads(gzip.decompress(cache.read_bytes()))
                if doc.get("gameBuild") == game_build and doc.get("root") == str(self.game):
                    self.where = doc["where"]
            except (OSError, ValueError, KeyError):
                self.where = {}
        if not self.where:
            self._scan()
            if cache is not None:
                cache.parent.mkdir(parents=True, exist_ok=True)
                tmp = cache.with_suffix(".part")
                tmp.write_bytes(gzip.compress(json.dumps({"gameBuild": game_build, "root": str(self.game),
                                                          "where": self.where}).encode(), 6))
                tmp.replace(cache)
        self._packs: dict = {}

    def _scan(self) -> None:
        from heat3d_ext_warthunder.dxp import TexturePack

        for p in _pack_files(self.game):
            try:
                tp = TexturePack(p)
            except Exception:  # noqa: BLE001
                continue
            rel = str(p.relative_to(self.game))
            for n, (header, _ofs, packed) in tp.textures.items():
                w = struct.unpack_from("<H", header, 12)[0]
                if w and packed and n not in self.where:
                    self.where[n] = rel

    def has(self, name: str) -> bool:
        return name in self.where or name + "$hq" in self.where

    def image(self, name: str, max_side: int = MAX_SIDE) -> np.ndarray | None:
        """RGBA uint8, the largest version of the texture there is, longest side at most `max_side`; None when no
        pack holds it or it cannot be decoded."""
        from heat3d_ext_warthunder.dxp import TexturePack
        from heat3d_ext_warthunder.terrain import decode_ddsx

        for key in (name + "$hq", name):
            rel = self.where.get(key)
            if rel is None:
                continue
            p = self.game / rel
            try:
                tp = self._packs.get(p) or self._packs.setdefault(p, TexturePack(p))
                header, ofs, packed = tp.textures[key]
                with p.open("rb") as fh:
                    fh.seek(ofs)
                    blob = fh.read(packed)
                img = decode_ddsx(header, blob, 0)  # the top level (any heat3d-ext-warthunder version reads it)
                h, w = img.shape[:2]
                if max(h, w) > max_side:
                    k = max(h, w) / max_side
                    img = _resize(img, max(1, round(w / k)), max(1, round(h / k)))
                return img
            except Exception:  # noqa: BLE001  try the base version
                continue
        return None


# --- one model's materials ---------------------------------------------------------------------------------------


@dataclass
class Mat:
    shader: str
    params: dict
    tex: dict  # slot -> texture name (`*` and after removed)
    colour: tuple | None  # `diff`, 0..1 sRGB, or None
    two_sided: bool
    skip: bool = False
    kind: str = ""  # paint, glass, light, track, decal, emissive or ""
    alpha: str = "OPAQUE"
    cutoff: float = 0.5
    opacity: float = 1.0
    overlay: str | None = None  # a skin's picture over the camouflage (camo_skin_tex), first texture coordinates

    def normal(self) -> str | None:
        """The packed normal map (R smoothness, G normal y, B metalness, A normal x), if the shader has one."""
        n = self.tex.get("t2")
        return n if n and n.endswith("_n") and self.shader not in LAYERED_SHADERS else None

    def ao(self) -> str | None:
        a = self.tex.get("t3")
        return a if a and a.endswith("_ao") and self.shader not in LAYERED_SHADERS else None

    def look_key(self) -> tuple:
        camo = self.tex.get("t1") if self.shader in PAINTED_SHADERS else None
        return (self.tex.get("t0"), camo, self.overlay if camo else None, self.alpha)


# Shaders that blend several detail layers by masks: their t2.. are layers, not the colour map's own normal map.
LAYERED_SHADERS = {"dynamic_layered", "dynamic_perlin_layered", "dynamic_mask_layered", "dynamic_single_layer_overlay",
                   "dynamic_deformed"}


def _params(text: str) -> dict:
    out = {}
    for line in (text or "").replace("\r", "\n").split("\n"):
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _num(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def model_mats(desc_block, skin=None) -> dict[int, Mat]:
    """Material index (rigid as is, skinned from dynmodel.SKIN_MAT on) -> Mat, from a model's desc block; `skin`
    (skins.Skin) replaces textures by name and lays its pictures over the camouflage."""
    from .dynmodel import SKIN_MAT

    out: dict[int, Mat] = {}
    if desc_block is None:
        return out
    texb = desc_block.block("tex")
    names = [str(v).split("*")[0] for _k, v in texb.params] if texb is not None else []
    rep = skin.replace if skin is not None else {}
    ovl = skin.overlay if skin is not None else {}
    for list_name, base in (("matR", 0), ("matS", SKIN_MAT)):
        lb = desc_block.block(list_name)
        if lb is None:
            continue
        for i, m in enumerate(lb.blocks):
            shader = str(m.get("cls", ""))
            par = _params(m.get("par", ""))
            tex = {}
            for k, v in m.params:
                if k.startswith("t") and k[1:].isdigit() and isinstance(v, int) and 0 <= v < len(names):
                    tex[k] = names[v]
            overlay = ovl.get(tex.get("t0", ""))
            tex = {k: rep.get(v, v) for k, v in tex.items()}
            diff = m.get("diff")
            colour = tuple(float(c) for c in diff[:3]) if isinstance(diff, list) else None
            two = bool(m.get("two_sided", False)) or par.get("real_two_sided") == "1"
            mt = Mat(shader, par, tex, colour, two)
            if shader in SKIP_SHADERS:
                mt.skip = True
            elif shader in GLASS_SHADERS:
                mt.kind, mt.alpha, mt.two_sided = "glass", "BLEND", True
                mt.opacity = min(1.0, max(0.1, _num(par.get("opacity"), GLASS_OPACITY)))
            else:
                if shader in PAINTED_SHADERS:
                    mt.kind = "paint"
                    mt.overlay = overlay
                elif shader in DECAL_SHADERS:
                    mt.kind = "decal"
                elif shader in LIGHT_SHADERS:
                    mt.kind = "light"
                elif "track" in shader or par.get("texcoord_anim"):
                    mt.kind = "track"
                if "atest" in par or shader in CUTOUT_SHADERS or shader in DECAL_SHADERS:
                    mt.alpha = "MASK"
                    mt.cutoff = min(0.95, max(0.05, _num(par.get("atest"), 127) / 255.0))
            out[base + i] = mt
    return out


# --- baking ------------------------------------------------------------------------------------------------------

try:  # numba is optional (the `fast` extra): without it the camouflage is laid on as its average colour
    import numba  # type: ignore

    @numba.njit(cache=False)
    def _raster_uv(uv0, uv1, faces, camo, out, hit):
        """Draws every triangle in the first texture coordinates' space, each pixel the camouflage at the second ones."""
        H, W = out.shape[0], out.shape[1]
        ch, cw, nc = camo.shape[0], camo.shape[1], camo.shape[2]
        for t in range(faces.shape[0]):
            a, b, c = faces[t, 0], faces[t, 1], faces[t, 2]
            x0 = uv0[a, 0] * W - 0.5
            y0 = uv0[a, 1] * H - 0.5
            x1 = uv0[b, 0] * W - 0.5
            y1 = uv0[b, 1] * H - 0.5
            x2 = uv0[c, 0] * W - 0.5
            y2 = uv0[c, 1] * H - 0.5
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if abs(area) < 1e-12:
                continue
            minx = max(int(np.floor(min(x0, min(x1, x2)))), 0)
            maxx = min(int(np.ceil(max(x0, max(x1, x2)))), W - 1)
            miny = max(int(np.floor(min(y0, min(y1, y2)))), 0)
            maxy = min(int(np.ceil(max(y0, max(y1, y2)))), H - 1)
            if maxx - minx > W or maxy - miny > H:
                continue
            for py in range(miny, maxy + 1):
                for px in range(minx, maxx + 1):
                    w0 = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) / area
                    w1 = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) / area
                    w2 = 1.0 - w0 - w1
                    e = -0.02
                    if w0 < e or w1 < e or w2 < e:
                        continue
                    u = w0 * uv1[a, 0] + w1 * uv1[b, 0] + w2 * uv1[c, 0]
                    v = w0 * uv1[a, 1] + w1 * uv1[b, 1] + w2 * uv1[c, 1]
                    u = u - np.floor(u)
                    v = v - np.floor(v)
                    sx = min(int(u * cw), cw - 1)
                    sy = min(int(v * ch), ch - 1)
                    for k in range(nc):
                        out[py, px, k] = camo[sy, sx, k]
                    hit[py, px] = 1

    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    HAVE_NUMBA = False


def _resize(img: np.ndarray, w: int, h: int) -> np.ndarray:
    from PIL import Image

    if img.shape[1] == w and img.shape[0] == h:
        return img
    shrink = w <= img.shape[1] and h <= img.shape[0]
    return np.asarray(Image.fromarray(img).resize((w, h), Image.BOX if shrink else Image.BILINEAR))


def _fit(img: np.ndarray, h: int, w: int) -> np.ndarray:
    return _resize(np.ascontiguousarray(img), w, h)


def _dilate(img: np.ndarray, hit: np.ndarray, steps: int = 6) -> None:
    """Pixels no triangle covers take a covered neighbour's value (a few pixels out from each island's edge)."""
    for _ in range(steps):
        miss = ~hit
        if not miss.any():
            return
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            src = np.roll(np.roll(hit, dy, 0), dx, 1)
            take = miss & src
            if take.any():
                img[take] = np.roll(np.roll(img, dy, 0), dx, 1)[take]
                hit = hit | take
                miss = ~hit


def _to_lin(c: np.ndarray) -> np.ndarray:
    c = c.astype(np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055) * 255.0


def _camo_part(base: np.ndarray, overlay: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
    """(painted share, the colour map's own alpha) per pixel, 0..1: the alpha, raised to 1 where a skin's picture
    covers it."""
    a = base[:, :, 3].astype(np.float32) / 255.0
    part = a
    if overlay is not None:
        oa = overlay[:, :, 3].astype(np.float32) / 255.0
        part = a + (1.0 - a) * oa
    return part, a


def _painted(base: np.ndarray, camo: np.ndarray, overlay: np.ndarray | None = None) -> np.ndarray:
    """The colour map with the camouflage (per pixel, RGBA sRGB) laid on as the game's tank and ship shaders do
    (Dagor Engine, rt_surface_params.dshl, BSD-3-Clause): in linear colour,
    albedo = lerp(colour map, camo * lerp(0.5, 1, saturate(alpha + 0.25)^4), painted share), the painted share the
    colour map's alpha; a skin's picture (camo_skin_tex) over the camouflage where its alpha says."""
    rgb = _to_lin(base[:, :, :3])
    cam = _to_lin(camo[:, :, :3])
    if overlay is not None:
        oa = overlay[:, :, 3:4].astype(np.float32) / 255.0
        cam = cam * (1 - oa) + _to_lin(overlay[:, :, :3]) * oa
    part, a = _camo_part(base, overlay)
    shade = 0.5 + 0.5 * np.clip(a + 0.25, 0.0, 1.0) ** 4
    out = rgb * (1 - part[:, :, None]) + cam * (shade * part)[:, :, None]
    return np.dstack([_to_srgb(out), np.full(out.shape[:2], 255, np.float32)]).astype(np.uint8)


def _normal_rgb(n: np.ndarray) -> np.ndarray:
    """The game's packed normal map (x in A, y in G, DirectX: green down) as a glTF normal map (RGB, green up, z
    rebuilt)."""
    x = n[:, :, 3].astype(np.float32) / 127.5 - 1.0
    y = 1.0 - n[:, :, 1].astype(np.float32) / 127.5
    z = np.sqrt(np.clip(1.0 - x * x - y * y, 0.0, 1.0))
    return np.clip(np.dstack([x, y, z]) * 127.5 + 127.5, 0, 255).astype(np.uint8)


def _mr(n: np.ndarray, ao: np.ndarray | None, part: np.ndarray | None = None, camo_a: np.ndarray | None = None):
    """glTF metallic-roughness (R occlusion or 255, G roughness, B metalness) from the packed normal map's R
    (smoothness) and B (metalness); on a painted surface the paint's smoothness (camo alpha) and no metal, as the
    game's shader: smooth = lerp(s, s/2 + camo.a/2, part), metal = lerp(m, 0, part^4)."""
    s = n[:, :, 0].astype(np.float32) / 255.0
    m = n[:, :, 2].astype(np.float32) / 255.0
    if part is not None:
        ca = camo_a if camo_a is not None else s
        s = s + (s * 0.5 + ca * 0.5 - s) * part
        m = m * (1.0 - part ** 4)
    r = ao[:, :, 1] if ao is not None else np.full(s.shape, 255, np.uint8)
    return np.dstack([r, np.clip((1.0 - s) * 255.0 + 0.5, 0, 255).astype(np.uint8),
                      np.clip(m * 255.0 + 0.5, 0, 255).astype(np.uint8)])


@dataclass
class Baked:
    """One material's look: its image (RGBA uint8, or None: colour only) and colour (sRGB 0..1)."""

    image: np.ndarray | None
    colour: tuple
    alpha: float = 1.0


@dataclass
class Variant:
    """A skin of the unit: the materials that look different in it (material -> image index / Baked)."""

    skin: object
    image_of: dict = field(default_factory=dict)
    baked: dict = field(default_factory=dict)


@dataclass
class UnitLook:
    mats: dict  # material index -> Mat
    baked: dict = field(default_factory=dict)  # material index -> Baked
    images: list = field(default_factory=list)  # distinct images (RGBA arrays)
    image_of: dict = field(default_factory=dict)  # material index -> index in images
    failed: list = field(default_factory=list)  # texture names that could not be read
    group: list = field(default_factory=list)  # per image: 0 the default look, i + 1 variants[i]
    normals: list = field(default_factory=list)  # glTF normal maps (RGB arrays, finest level only)
    normal_of: dict = field(default_factory=dict)
    mrs: list = field(default_factory=list)  # glTF metallic-roughness maps (RGB arrays)
    mr_of: dict = field(default_factory=dict)
    mr_ao: set = field(default_factory=set)  # mrs whose R is the game's ambient occlusion
    factors: dict = field(default_factory=dict)  # material index -> (roughness, metalness), the map's average
    variants: list = field(default_factory=list)  # Variant, in the order written after the default
    default_skin: object = None

    def skip(self, mat: int) -> bool:
        m = self.mats.get(mat)
        return bool(m and m.skip)



def bake_unit(model, desc_block, tex: TextureIndex, max_side: int = MAX_SIDE, default_skin=None, skins=(),
              normals: bool = True) -> UnitLook:
    """Every material of `model` that its finest level uses (and the coarser ones), baked: the default look (the
    unit's `default_skin` on its model), each of `skins` as a variant (only the materials it changes), and the
    normal and metallic-roughness maps of the finest level."""
    look = UnitLook(model_mats(desc_block, default_skin), default_skin=default_skin)
    used: dict[int, list] = {}
    for lod in model.lods:
        for e in lod:
            if getattr(e, "mat", -1) >= 0:
                used.setdefault(e.mat, [])
    for e in (model.lods[0] if model.lods else []):
        if getattr(e, "mat", -1) >= 0:
            used[e.mat].append(e)
    raw: dict[tuple, np.ndarray | None] = {}

    def texture(name: str | None, side: int = max_side) -> np.ndarray | None:
        if not name:
            return None
        k = (name, side)
        if k not in raw:
            raw[k] = tex.image(name, side)
            if raw[k] is None:
                look.failed.append(name)
        return raw[k]

    keyed: dict[tuple, int] = {}
    camo_px: dict[tuple, tuple] = {}  # look key -> (camouflage per pixel RGBA, painted share) for the MR map

    def bake_set(mats: dict, group: int, only=None) -> tuple[dict, dict]:
        image_of, baked = {}, {}
        # Materials sharing a colour map and camouflage share one image, painted through all their triangles.
        elems_of: dict[tuple, list] = {}
        for mi in used:
            m = mats.get(mi)
            if m is not None and not m.skip and m.kind != "glass":
                elems_of.setdefault(m.look_key(), []).extend(used[mi])
        for mi in sorted(used):
            if only is not None and mi not in only:
                continue
            m = mats.get(mi)
            if m is None or m.skip:
                continue
            if m.kind == "glass":
                c = m.colour if m.colour and max(m.colour) > 0.05 else GLASS_COLOUR
                t = texture(m.tex.get("t0"), 64)
                if t is not None and (m.colour is None):
                    tc = t[:, :, :3].reshape(-1, 3).mean(0) / 255.0
                    c = tuple(float(0.5 * a + 0.5 * b) for a, b in zip(c, tc))
                baked[mi] = Baked(None, tuple(c), m.opacity)
                continue
            base = texture(m.tex.get("t0"))
            if base is None:
                c = m.colour or (0.5, 0.5, 0.5)
                baked[mi] = Baked(None, tuple(c), 1.0)
                continue
            key = m.look_key()
            if key not in keyed:
                img = base
                camo_name = key[1]
                if camo_name:
                    camo = texture(camo_name, 512)
                    if camo is not None:
                        ov = texture(m.overlay) if m.overlay else None
                        if ov is not None:
                            ov = _fit(ov, *base.shape[:2])
                        per_px = _camo_layout(base, camo, elems_of.get(key, []))
                        img = _painted(base, per_px, ov)
                        camo_px[key] = (per_px, _camo_part(base, ov)[0])
                if m.alpha == "OPAQUE":
                    img = img.copy()
                    img[:, :, 3] = 255
                keyed[key] = len(look.images)
                look.images.append(img)
                look.group.append(group)
            image_of[mi] = keyed[key]
            img = look.images[keyed[key]]
            rgb = img[:, :, :3].reshape(-1, 3).astype(np.float32)
            if m.alpha == "MASK":
                keep = img[:, :, 3].reshape(-1) >= m.cutoff * 255
                rgb = rgb[keep] if keep.any() else rgb
            baked[mi] = Baked(img, tuple((rgb.mean(0) / 255.0).tolist()), 1.0)
        return image_of, baked

    look.image_of, look.baked = bake_set(look.mats, 0)

    # Normal and metallic-roughness maps (the default look's; a variant keeps them).
    if normals:
        nkeyed: dict[str, int] = {}
        mkeyed: dict[tuple, int] = {}
        for mi in sorted(look.image_of):
            m = look.mats[mi]
            nn = m.normal()
            if not nn or not used.get(mi):
                continue
            n = texture(nn, NORMAL_SIDE)
            if n is None:
                continue
            if nn not in nkeyed:
                nkeyed[nn] = len(look.normals)
                look.normals.append(_normal_rgb(n))
            look.normal_of[mi] = nkeyed[nn]
            key = m.look_key()
            mk = (nn, m.ao(), key if key in camo_px else None)
            if mk not in mkeyed:
                h, w = n.shape[:2]
                ao = texture(m.ao(), NORMAL_SIDE) if m.ao() else None
                ao = _fit(ao, h, w) if ao is not None else None
                part = ca = None
                if key in camo_px:
                    per_px, share = camo_px[key]
                    part = _fit((share * 255).astype(np.uint8), h, w).astype(np.float32) / 255.0
                    ca = _fit(per_px[:, :, 3], h, w).astype(np.float32) / 255.0
                mkeyed[mk] = len(look.mrs)
                look.mrs.append(_mr(n, ao, part, ca))
                if ao is not None:
                    look.mr_ao.add(mkeyed[mk])
            look.mr_of[mi] = mkeyed[mk]
        for mi, k in look.mr_of.items():
            mr = look.mrs[k]
            look.factors[mi] = (round(float(mr[:, :, 1].mean()) / 255.0, 3), round(float(mr[:, :, 2].mean()) / 255.0, 3))

    # Variants: the materials whose look a skin changes, baked again with its textures.
    for i, skin in enumerate(skins or ()):
        mats = model_mats(desc_block, skin)
        changed = {mi for mi in look.image_of
                   if mi in mats and mats[mi].look_key() != look.mats[mi].look_key()}
        if not changed:
            continue
        image_of, baked = bake_set(mats, i + 1, changed)
        image_of = {mi: k for mi, k in image_of.items() if k != look.image_of.get(mi)}
        if image_of:
            look.variants.append(Variant(skin, image_of, {mi: baked[mi] for mi in image_of}))
    return look


def _camo_layout(base: np.ndarray, camo: np.ndarray, elems: list) -> np.ndarray:
    """The camouflage (RGBA) per pixel of the colour map's layout, sampled through the second texture coordinates
    where the material's triangles have them (and numba is there), else its average."""
    H, W = base.shape[:2]
    c4 = np.ascontiguousarray(camo[:, :, :4])
    mean = c4.reshape(-1, 4).mean(0)
    flat = float(c4[:, :, :3].reshape(-1, 3).std(0).max()) < 6.0
    per_px = np.empty((H, W, 4), np.uint8)
    per_px[:] = mean.astype(np.uint8)
    if HAVE_NUMBA and not flat:
        hit = np.zeros((H, W), np.uint8)
        for e in elems:
            if e.uv is None or e.uv1 is None or not len(e[2]):
                continue
            _raster_uv(e.uv.astype(np.float64), e.uv1.astype(np.float64), np.asarray(e[2], np.int64), c4, per_px, hit)
        if hit.any():
            _dilate(per_px, hit.astype(bool))
    return per_px


# --- encoding ----------------------------------------------------------------------------------------------------


def encode_images(images: list, alpha_used: list, budget: int = BUDGET, quality: int = 85) -> list[tuple[bytes, str]]:
    """Each image as (bytes, mime): JPEG when opaque (RGB images always), PNG when its alpha is used; the largest
    halved until all fit `budget` bytes."""
    from PIL import Image

    cur = list(images)

    def enc(img, alpha):
        bio = io.BytesIO()
        if alpha:
            Image.fromarray(img, "RGBA").save(bio, "PNG", optimize=False, compress_level=6)
            return bio.getvalue(), "image/png"
        Image.fromarray(np.ascontiguousarray(img[:, :, :3]), "RGB").save(bio, "JPEG", quality=quality, optimize=True)
        return bio.getvalue(), "image/jpeg"

    out = [enc(im, a) for im, a in zip(cur, alpha_used)]
    for _ in range(16):
        total = sum(len(b) for b, _ in out)
        if total <= budget or not out:
            break
        k = max(range(len(cur)), key=lambda i: len(out[i][0]))
        h, w = cur[k].shape[:2]
        if max(h, w) <= 64:
            break
        cur[k] = _resize(cur[k], max(1, w // 2), max(1, h // 2))
        out[k] = enc(cur[k], alpha_used[k])
    return out
