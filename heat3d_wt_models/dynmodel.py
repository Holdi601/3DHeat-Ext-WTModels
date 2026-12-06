"""
War Thunder vehicle render models (DynModel resources, class 0xB4B7D9C4, in
content/base/res/{aircrafts,tanks,ships}/*.grp) as triangle soups, LOD0 only.

LOCAL ONLY. The geometry read here goes into the user's local model pack and
never leaves this machine: nothing derived from it goes into a repository or
anywhere published. Every level of detail is kept (`Model.lods`).

Format notes from the Dagor Engine's BSD-3-Clause source
(prog/engine/shaders/dynSceneRes.cpp, matVdataLoad.cpp, shaderMesh.cpp,
prog/dagorInclude/shaders/dag_shaderMesh.h, dag_dynSceneRes.h, geomTree):

  resource = int dumpSize, int[4] (-1, -1, vdataCount, matVdataHdrSz) when the
  materials live in dynModelDesc.bin (else texCount, matCount, ...),
  then the MatVdata: when hdrSz has 0xC0000000 set, a block (u32 size|tag<<30;
  Oodle: int rawSize, payload) holding the vdata header (mat tab, vdata tab of
  32-byte records: vertNum, stride|packedIb<<8, idxSize|packedHi<<28, flags,
  vDecl tab) and then, per vdata, the raw VB and the IB (meshopt index-sequence
  codec when VDATA_PACKED_IB).
  Then the LODs resource dump (lods tab, bbox, bpC254/bpC255 bound-pack offset
  and scale), the name map (int size + dump), per LOD the scene dump (rigids tab
  of 32-byte (mesh size, sphere, nodeId, uniqueRefId)) followed by each rigid's
  ShaderMesh dump (elems tab of 48-byte RElems: e, mat, vdata index, order, sv,
  numv, si, numf, baseVertex). With the materials in dynModelDesc.bin, `mat` is
  the material's index in the model's `matR` list there (`matS` for skins).
  Texture coordinates: vertex usage 3, usage index 0 (the textures) and 1 (the
  camouflage's own layout on painted vehicles), 16-bit integers in 1/4096.
  Skins (skinned meshes) follow after all LODs; they are not read (crew,
  some track belts): see `skins` in the result.

Nodes are placed with the `<name>_skeleton` resource (GeomNodeTree dump: per
node a 160-byte record: local tm 4x4, world tm 4x4, children tab, parent ptr,
name ptr).
"""

from __future__ import annotations

import struct
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ._deps import oodle  # noqa: E402

DYNMODEL = 0xB4B7D9C4
SKELETON = 0x56F81B6D
COLLISION = 0xACE50000
VDATA_PACKED_IB = 0x200
VDATA_I32 = 0x40


def grp_table(path: Path) -> list[tuple[str, int, int, int]]:
    """(name, class id, offset, size) of every resource in a GRP2/GRP3 pack."""
    with path.open("rb") as fh:
        head = fh.read(16)
        label, desc, _full, _rest = struct.unpack("<4sIII", head)
        if label not in (b"GRP2", b"GRP3"):
            return []
        d = head + fh.read(desc)
        fh.seek(0, 2)
        size = fh.tell()
    names_at, n_names = struct.unpack_from("<II", d, 16)
    res_at, n_res = struct.unpack_from("<II", d, 32)
    names = []
    for i in range(n_names):
        (o,) = struct.unpack_from("<i", d, names_at + 4 * i)
        names.append(d[o: d.index(b"\0", o)].decode("latin1") if o >= 0 else "")
    rows = []
    for i in range(n_res):
        cid, ofs, rid, _ = struct.unpack_from("<IIHH", d, res_at + 12 * i)
        if rid < len(names):
            rows.append((ofs, cid, names[rid]))
    rows.sort()
    out = []
    for k, (ofs, cid, name) in enumerate(rows):
        end = rows[k + 1][0] if k + 1 < len(rows) else size
        out.append((name, cid, ofs, end - ofs))
    return out


def _unpack_block(d: bytes, p: int) -> tuple[bytes, int]:
    (word,) = struct.unpack_from("<I", d, p)
    size, tag = word & 0x3FFFFFFF, word >> 30
    body = d[p + 4: p + 4 + size]
    if tag == 2:  # Oodle
        (raw,) = struct.unpack_from("<i", body, 0)
        return oodle.decompress(body[4:], raw), p + 4 + size
    if tag == 1:  # zstd
        import zstandard

        return zstandard.ZstdDecompressor().decompressobj().decompress(body), p + 4 + size
    return body, p + 4 + size


def _decode_index_sequence(ib: bytes, count: int, wide: bool) -> np.ndarray:
    """meshoptimizer's index sequence codec (header 0xD1, LEB128 zigzag deltas with two baselines)."""
    if ib[0] & 0xF0 != 0xD0:
        raise ValueError("not a meshopt index sequence")
    out = np.zeros(count, np.int64)
    q = 1
    last = [0, 0]
    mask = 0xFFFFFFFF if wide else 0xFFFF
    for i in range(count):
        v = 0
        sh = 0
        while True:
            g = ib[q]
            q += 1
            v |= (g & 127) << sh
            sh += 7
            if g < 128:
                break
        cur = v & 1
        v >>= 1
        dd = (v >> 1) ^ (-(v & 1))
        idx = (last[cur] + dd) & 0xFFFFFFFF
        last[cur] = idx
        out[i] = idx & mask
    return out


try:  # the pure-Python decode is slow on big models; numba is optional
    import numba  # type: ignore

    @numba.njit(cache=False)
    def _seq_nb(ib, count, mask):
        out = np.zeros(count, np.int64)
        q = 1
        l0 = 0
        l1 = 0
        for i in range(count):
            v = 0
            sh = 0
            while True:
                g = ib[q]
                q += 1
                v |= (g & 127) << sh
                sh += 7
                if g < 128:
                    break
            cur = v & 1
            v >>= 1
            dd = (v >> 1) ^ (-(v & 1))
            if cur == 0:
                idx = (l0 + dd) & 0xFFFFFFFF
                l0 = idx
            else:
                idx = (l1 + dd) & 0xFFFFFFFF
                l1 = idx
            out[i] = idx & mask
        return out

    def _decode_fast(ib: bytes, count: int, wide: bool) -> np.ndarray:
        if ib[0] & 0xF0 != 0xD0:
            raise ValueError("not a meshopt index sequence")
        return _seq_nb(np.frombuffer(ib, np.uint8), count, 0xFFFFFFFF if wide else 0xFFFF)
except Exception:  # pragma: no cover
    _decode_fast = _decode_index_sequence


class Elem(tuple):
    """One shader element of a node: (node, verts, faces) as before, with `mat` (the material's index: rigid ones as
    they are, skinned ones from SKIN_MAT on), `uv` and `uv1` (per vertex, (n, 2) float32, or None)."""

    def __new__(cls, node, verts, faces, mat=-1, uv=None, uv1=None):
        t = tuple.__new__(cls, (node, verts, faces))
        t.mat, t.uv, t.uv1 = mat, uv, uv1
        return t


# A skinned mesh's material index is its index in the skinned materials (`matS`) plus this.
SKIN_MAT = 1000


@dataclass
class VData:
    vert_num: int
    stride: int
    flags: int
    decl: list  # (reg, type, offset)
    vb: np.ndarray = None  # (n, stride) uint8
    ib: np.ndarray = None  # int64 indices


@dataclass
class Model:
    name: str
    parts: list = field(default_factory=list)  # LOD0: (node name, verts (n,3) float32 in model space, faces (m,3))
    lods: list = field(default_factory=list)  # per LOD, the same kind of list
    bbox: tuple = None
    skins: int = 0
    skin_error: str = ""
    nodes: list = field(default_factory=list)
    skeleton: dict = field(default_factory=dict)  # node -> world 4x4
    parents: dict = field(default_factory=dict)  # node -> parent node (None at the root)

    def soup(self, skip=None) -> tuple[np.ndarray, np.ndarray]:
        vs, fs, at = [], [], 0
        for node, v, f in self.parts:
            if skip and skip(node):
                continue
            vs.append(v)
            fs.append(f + at)
            at += len(v)
        if not vs:
            return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int64)
        return np.concatenate(vs), np.concatenate(fs)


_DECL_SIZE = {0: 4, 1: 8, 2: 12, 3: 16, 4: 4, 5: 4, 6: 4, 7: 8, 8: 4, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 14: 4, 15: 4, 16: 8}


def _positions(vd: VData, bp_ofs, bp_mul) -> np.ndarray:
    """Positions from the vertex declaration: 12-byte entries (type << 16, usage, usage index), packed in order."""
    off = 0
    for k in range(0, len(vd.decl), 3):
        typ, usage = (vd.decl[k] >> 16) & 31, vd.decl[k + 1]
        if usage == 0:
            raw = np.ascontiguousarray(vd.vb[:, off: off + _DECL_SIZE[typ]])
            if typ == 2:
                return raw.view("<f4").reshape(-1, 3).astype(np.float64)
            if typ == 3:
                return raw.view("<f4").reshape(-1, 4)[:, :3].astype(np.float64)
            if typ == 10:  # SHORT4N, bound-packed
                q = raw.view("<i2").reshape(-1, 4)[:, :3].astype(np.float64) / 32767.0
                return q * bp_mul + bp_ofs
            if typ == 16:
                return raw.view("<f2").reshape(-1, 4)[:, :3].astype(np.float64)
            raise ValueError(f"position type {typ} not read")
        off += _DECL_SIZE[typ]
    raise ValueError("no position in vertex declaration")


def _texcoords(vd: VData, used: np.ndarray, index: int) -> np.ndarray | None:
    """Texture coordinates `index` of the vertices `used` (glTF orientation: v = 0 at the image's top, as the game's
    own), or None. Usage 3 is a texture coordinate; 16-bit integers are 1/4096 units."""
    off = 0
    for k in range(0, len(vd.decl), 3):
        typ, usage, ui = (vd.decl[k] >> 16) & 31, vd.decl[k + 1], vd.decl[k + 2]
        size = _DECL_SIZE.get(typ)
        if size is None:
            return None
        if usage == 3 and ui == index:
            raw = np.ascontiguousarray(vd.vb[used, off: off + size])
            if typ == 6:
                return (raw.view("<i2").reshape(-1, 2) / 4096.0).astype(np.float32)
            if typ == 1:
                return raw.view("<f4").reshape(-1, 2).astype(np.float32)
            if typ == 15:
                return raw.view("<f2").reshape(-1, 2).astype(np.float32)
            if typ == 9:
                return (raw.view("<i2").reshape(-1, 2) / 32767.0).astype(np.float32)
            return None
        off += size
    return None


def read_skeleton(blob: bytes, parents: dict | None = None) -> dict[str, np.ndarray]:
    """Node name -> world 4x4 (column vectors) from a GeomNodeTree dump."""
    _sofs, scnt = struct.unpack_from("<II", blob, 0)
    # The node array sits at the dump's start (offset 0 of the patch space); parent and name are offsets in it.
    dump = blob[8:]
    out = {}
    tms, par, names = [], [], []
    for i in range(scnt):
        o = 160 * i
        tm = np.frombuffer(dump[o: o + 64], "<f4").reshape(4, 4)
        parent = struct.unpack_from("<Q", dump, o + 144)[0]
        nmo = struct.unpack_from("<Q", dump, o + 152)[0]
        nm = dump[nmo: dump.index(b"\0", nmo)].decode("latin1")
        pi = -1 if i == 0 else parent // 160
        tms.append(tm)
        par.append(pi)
        names.append(nm)
    wtm = []
    for i in range(scnt):
        m = np.eye(4)
        m[:3, :3] = tms[i][:3, :3].T
        m[:3, 3] = tms[i][3, :3]
        wtm.append(m if par[i] < 0 else wtm[par[i]] @ m)
        out[names[i]] = wtm[i]
        if parents is not None:
            parents[names[i]] = names[par[i]] if par[i] >= 0 else None
    return out


def _read_matvdata(buf: bytes, p: int, hdr_sz: int) -> tuple[list[VData], int]:
    """A MatVdata at `p` (header size word already read): its vertex/index buffers, and the position after it."""
    if hdr_sz & 0xE0000000 != 0xC0000000:
        raise ValueError(f"matVdata compression {hdr_sz:#x} not read")
    hdr_sz &= ~0xC0000000
    vdata, p = _unpack_block(buf, p)
    vo, vc = struct.unpack_from("<II", vdata, 16)
    vds: list[VData] = []
    for i in range(vc):
        vn, a, b, fl, do, dc = struct.unpack_from("<IIIIII", vdata, vo + 32 * i)
        stride, plo = a & 0xFF, a >> 8
        isz, phi = b & 0xFFFFFFF, b >> 28
        decl = list(struct.unpack_from(f"<{3 * dc}I", vdata, do))
        vd = VData(vn, stride, fl, decl)
        vd._psz = (plo | (phi << 24)) if fl & VDATA_PACKED_IB else isz
        vd._isz = isz
        vds.append(vd)
    q = hdr_sz
    for vd in vds:
        vd.vb = np.frombuffer(vdata, np.uint8, vd.vert_num * vd.stride, q).reshape(vd.vert_num, vd.stride)
        q += vd.vert_num * vd.stride
        ibb = vdata[q: q + vd._psz]
        q += vd._psz
        wide = bool(vd.flags & VDATA_I32)
        cnt = vd._isz // (4 if wide else 2)
        if vd.flags & VDATA_PACKED_IB:
            vd.ib = _decode_fast(ibb, cnt, wide)
        else:
            vd.ib = np.frombuffer(ibb, "<u4" if wide else "<u2").astype(np.int64)
    return vds, p


def _elem_tris(vds, vdi, si, numf, bv, c254, c255):
    if si < 0 or numf <= 0 or vdi >= len(vds):
        return None
    vd = vds[vdi]
    idx = vd.ib[si: si + numf * 3] + bv
    if len(idx) < numf * 3 or idx.max() >= vd.vert_num:
        return None
    if not hasattr(vd, "_pos"):
        vd._pos = _positions(vd, c254, c255)
    used, inv = np.unique(idx, return_inverse=True)
    return vd._pos[used], inv.reshape(-1, 3), _texcoords(vd, used, 0), _texcoords(vd, used, 1)


def read_dynmodel(blob: bytes, name: str = "", skeleton: dict | None = None, skins: bool = True) -> Model:
    res_sz, _t0, _t1, _n_vd, hdr_sz = struct.unpack_from("<iIIiI", blob, 0)
    vds, p = _read_matvdata(blob, 20, hdr_sz)
    rest = blob[p:]
    lods_ofs, nlod = struct.unpack_from("<II", rest, 0)
    bbox = (struct.unpack_from("<3f", rest, 16), struct.unpack_from("<3f", rest, 28))
    c254 = np.array(struct.unpack_from("<4f", rest, 40)[:3])
    c255 = np.array(struct.unpack_from("<4f", rest, 56)[:3])
    lods = [struct.unpack_from("<Iiff", rest, lods_ofs + 16 * i) for i in range(nlod)]
    q = res_sz
    (nsz,) = struct.unpack_from("<i", rest, q)
    nm = rest[q + 4: q + 4 + nsz]
    q += 4 + nsz
    mo, mc = struct.unpack_from("<II", nm, 0)
    io, ic = struct.unpack_from("<II", nm, 16)
    names = []
    for i in range(mc):
        (o,) = struct.unpack_from("<I", nm, mo + 8 * i)
        names.append(nm[o: nm.index(b"\0", o)].decode("latin1"))
    ids = struct.unpack_from(f"<{ic}H", nm, io)
    node = {ids[i]: names[i] for i in range(mc)}
    model = Model(name, bbox=bbox, nodes=[node[k] for k in sorted(node)])
    model.lods = [[] for _ in lods]
    skin_counts = []
    for li, lod in enumerate(lods):
        sc = rest[q: q + lod[0]]
        q += lod[0]
        ro, rc = struct.unpack_from("<II", sc, 0)
        _so, scn = struct.unpack_from("<II", sc, 16)
        skin_counts.append(scn)
        for i in range(rc):
            msz, _cx, _cy, _cz, _r, nid, _uid = struct.unpack_from("<Q4fiI", sc, ro + 32 * i)
            m = rest[q: q + msz]
            q += msz
            nn = node.get(nid, f"#{nid}")
            w = skeleton.get(nn) if skeleton else None
            (flag,) = struct.unpack_from("<I", m, 32)
            for t in ((0,) if flag & 0x80000000 else (0, 16)):
                eo, ec = struct.unpack_from("<II", m, t)
                for k in range(ec):
                    _e, mat, vdi, _order, _sv, _numv, si, numf, bv = struct.unpack_from("<QQQ6i", m, eo + 48 * k)
                    got = _elem_tris(vds, vdi, si, numf, bv, c254, c255)
                    if got is None:
                        continue
                    P, f, uv, uv1 = got
                    if w is not None:
                        P = P @ w[:3, :3].T + w[:3, 3]
                    model.lods[li].append(Elem(nn, P.astype(np.float32), f, int(mat), uv, uv1))
    model.parts = model.lods[0] if model.lods else []
    model.skins = skin_counts[0] if skin_counts else 0
    if skins and sum(skin_counts):
        try:
            _read_skins(rest, q, model, skin_counts, node, c254, c255)
        except Exception as e:  # noqa: BLE001  a skin we cannot read leaves the rigid parts
            model.skin_error = str(e)
    return model


def _read_skins(rest: bytes, q: int, model: Model, skin_counts, node, c254, c255):
    """Skinned meshes of LOD0 (track belts, crew, cables): vertices are in model space in the bind pose."""
    import zlib

    n_var, _size = struct.unpack_from("<ii", rest, q)
    q += 8
    for _ in range(n_var):
        _consts, vsize = struct.unpack_from("<ii", rest, q)
        q += 8
        break  # the first variant fits (the loader skips its own payload only)
    q += 0
    _a, _b, _n, hdr = struct.unpack_from("<iiiI", rest, q)
    q += 16
    vds, q = _read_matvdata(rest, q, hdr)
    z = zlib.decompressobj().decompress(rest[q:])
    off = 0
    for li, scn in enumerate(skin_counts):
        if not scn:
            continue
        skin_nodes = struct.unpack_from(f"<{scn}i", z, off)
        off += 4 * scn
        sizes = struct.unpack_from(f"<{scn}Q", z, off)
        off += 8 * scn
        for s, sn in zip(sizes, skin_nodes):
            sz = s & 0x3FFFFFFF
            m = z[off: off + sz]
            off += sz
            eo, ec = struct.unpack_from("<II", m, 56)
            for k in range(ec):
                _e, mat, vdi, _order, _sv, _numv, si, numf, bv = struct.unpack_from("<QQQ6i", m, eo + 48 * k)
                got = _elem_tris(vds, vdi, si, numf, bv, c254, c255)
                if got is None:
                    continue
                P, f, uv, uv1 = got
                model.lods[li].append(Elem("skin:" + node.get(sn, f"#{sn}"), P.astype(np.float32), f, SKIN_MAT + int(mat), uv, uv1))


def patch_root(res_root: Path) -> Path | None:
    """The game's patch folder for `<game>/content/base/res`: `<game>/patch/content/base/res`. The launcher puts
    resources added or changed since the last full build there (a new vehicle's whole pack, or one changed
    resource of an old one), and they take the place of the base ones."""
    if tuple(p.lower() for p in res_root.parts[-3:]) != ("content", "base", "res"):
        return None
    return res_root.parents[2] / "patch" / "content" / "base" / "res"


class Packs:
    """Every DynModel and skeleton in the vehicle folders, by resource name: the patch folder's packs first, then
    the base ones (first pack wins)."""

    def __init__(self, res_root: Path, subdirs=("tanks", "aircrafts", "ships"), patch: Path | None | bool = True):
        self.where: dict[tuple[str, int], tuple[Path, int, int, str]] = {}
        roots = [res_root]
        pr = patch_root(res_root) if patch is True else (patch or None)
        if pr is not None and pr.is_dir():
            roots.insert(0, pr)
        packs = []
        for root in roots:
            packs += [(pth, sub) for sub in subdirs for pth in sorted((root / sub).glob("*.grp"))]
            packs += [(pth, "root") for pth in sorted(root.glob("*.grp"))]  # helicopters live in heliaircrafts.grp
        for pth, sub in packs:
            if True:
                try:
                    for nm, cid, ofs, sz in grp_table(pth):
                        if cid in (DYNMODEL, SKELETON, COLLISION):
                            self.where.setdefault((nm, cid), (pth, ofs, sz, sub))
                except (OSError, struct.error, ValueError):
                    continue

    def models(self) -> list[tuple[str, str]]:
        return sorted((nm, w[3]) for (nm, cid), w in self.where.items() if cid == DYNMODEL)

    def _blob(self, nm: str, cid: int) -> bytes | None:
        w = self.where.get((nm, cid))
        if not w:
            return None
        with w[0].open("rb") as fh:
            fh.seek(w[1])
            return fh.read(w[2])

    def blob(self, nm: str) -> bytes | None:
        """A collision resource's bytes (`<model>_collision`), or None."""
        return self._blob(nm, COLLISION)

    def load(self, nm: str) -> Model:
        sk = self._blob(nm + "_skeleton", SKELETON)
        parents: dict = {}
        skel = read_skeleton(sk, parents) if sk else None
        m = read_dynmodel(self._blob(nm, DYNMODEL), nm, skel)
        m.skeleton = skel or {}
        m.parents = parents
        return m

    def dm_parents(self, nm: str) -> dict | None:
        """The damage model's node tree (`<model>_dm_skeleton`): node -> its parent, or None without one."""
        sk = self._blob(nm + "_dm_skeleton", SKELETON)
        if not sk:
            return None
        parents: dict = {}
        try:
            read_skeleton(sk, parents)
        except (struct.error, ValueError, IndexError):
            return None
        return parents

    def skeleton(self, nm: str) -> tuple[dict, dict]:
        """The model's own node tree (`<model>_skeleton`): node -> world matrix, and node -> parent."""
        sk = self._blob(nm + "_skeleton", SKELETON)
        parents: dict = {}
        return (read_skeleton(sk, parents) if sk else {}), parents

    def domain(self, nm: str) -> str | None:
        w = self.where.get((nm, DYNMODEL))
        return w[3] if w else None
