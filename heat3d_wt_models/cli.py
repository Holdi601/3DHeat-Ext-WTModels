"""
heat3d-wt-models: the local War Thunder model pack, from the user's own install.

    python -m heat3d_wt_models build                 # every unit, ground first, then air, then ships
    python -m heat3d_wt_models build --rank <3dheat-index.jsonl.gz> --limit 300
    python -m heat3d_wt_models build --units us_m2a4,germ_pzkpfw_IV_ausf_H
    python -m heat3d_wt_models check                 # what is found, what is missing
    python -m heat3d_wt_models names                 # (re)write the real vehicle names into the index
    python -m heat3d_wt_models hitparts              # (re)write the hit part names (hit-parts.json)
    python -m heat3d_wt_models catalog               # every unit with its name, class, nation, rank and BR
    python -m heat3d_wt_models report                # the pack's units with floating pieces or over budget
    python -m heat3d_wt_models dmparts               # put the armour plates of a built pack on the part they move with

The pack goes to `--out`, else `<HEAT3D_LEVELS>/model-packs/warthunder`. It is for this machine only: the tool
reads the game's files and never changes them, and nothing it writes is meant to be shared.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import struct
import sys
import time
import traceback
from pathlib import Path

from . import __version__

DOMAIN_ORDER = {"ground": 0, "air": 1, "sea": 2}
FORMAT = "3dheat-model-pack"
# What the units' looks hold: 1 base colours (0.4.0); 2 with normal and metallic-roughness maps and skins as
# KHR_materials_variants (0.5.0).
MATERIALS = 2


def _out_dir(given: str | None) -> Path | None:
    if given:
        return Path(given)
    lv = os.environ.get("HEAT3D_LEVELS")
    return Path(lv) / "model-packs" / "warthunder" if lv else None


def _check(args) -> tuple[Path | None, list[str]]:
    from ._deps import install, oodle

    missing: list[str] = []
    game = install.find_game(args.game)
    if game is None:
        missing.append("War Thunder: not found. Give --game <folder with aces.vromfs.bin> or set HEAT3D_WT_GAME.")
    try:
        oodle.load_oodle(game)
    except oodle.OodleUnavailable as e:
        missing.append(f"Oodle: {e}")
    try:
        import fast_simplification  # noqa: F401
    except ImportError:
        missing.append("fast-simplification: not installed (pip install fast-simplification); needed where a model's own LODs are over budget.")
    if _out_dir(args.out) is None:
        missing.append("output: give --out <folder> or set HEAT3D_LEVELS.")
    return game, missing


def _rank(path: str | None) -> dict[str, float]:
    """Unit id -> weight: player presence over the summaries of a converted-replay index (`3dheat-index.jsonl.gz`)."""
    if not path:
        return {}
    w: dict[str, float] = {}
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            try:
                h = json.loads(line).get("head") or {}
            except ValueError:
                continue
            for v in h.get("vehicles", []):
                if v.get("players"):
                    w[v["key"].lower()] = w.get(v["key"].lower(), 0.0) + float(v.get("presence") or 0) + 1.0
    return w


def _game_build(game: Path) -> str:
    st = (game / "aces.vromfs.bin").stat()
    return time.strftime("%Y-%m-%d", time.localtime(st.st_mtime)) + "-" + hashlib.sha1(f"{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:8]


def cmd_check(args) -> int:
    game, missing = _check(args)
    from ._deps import oodle

    print(f"War Thunder: {game or 'not found'}")
    print(f"Oodle:       {oodle.library_path() or 'not loaded'}")
    print(f"output:      {_out_dir(args.out) or 'not set'}")
    for m in missing:
        print("MISSING  " + m)
    return 1 if missing else 0


def cmd_build(args) -> int:
    game, missing = _check(args)
    if missing:
        for m in missing:
            print("MISSING  " + m, file=sys.stderr)
        return 2
    from .dmparts import read_named
    from .dynmodel import DYNMODEL, Packs
    from .glbout import write_unit_glb
    from .pack import build
    from .units import UnitTable

    out = _out_dir(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"reading the unit list from {game / 'aces.vromfs.bin'} ...", flush=True)
    table = UnitTable(game)
    print(f"indexing the model packs under {game / 'content' / 'base' / 'res'} and {game / 'patch'} ...", flush=True)
    packs = Packs(game / "content" / "base" / "res")
    gb = _game_build(game)
    index_path = out / "model-pack.json"
    index = {"format": FORMAT, "version": 1, "game": "warthunder", "gameBuild": gb, "source": f"heat3d-wt-models {__version__}",
             "materials": MATERIALS, "units": {}}
    if index_path.is_file():
        try:
            old = json.loads(index_path.read_text(encoding="utf-8"))
            if old.get("format") == FORMAT:
                index["units"] = old.get("units", {})
        except ValueError:
            pass
    weights = _rank(args.rank)
    if args.units:
        ids = [u.strip().lower() for u in args.units.split(",") if u.strip()]
    else:
        ids = sorted(weights, key=lambda k: -weights[k]) if args.rank and not args.all else table.ids()
        if args.rank and args.all:
            ids = sorted(ids, key=lambda k: -weights.get(k, 0.0))
    domains = set(args.domains.split(",")) if args.domains else None
    plan = []
    for uid in ids:
        u = table.get(uid)
        if u is None and args.units:
            near = sorted(k for k in table.ids() if uid.replace("-", "_") in k)[:5]
            print(f"  {uid}: not a unit of this install" + (f" (did you mean {', '.join(near)}?)" if near else ""), flush=True)
        if u is None or (domains and u.domain not in domains):
            continue
        plan.append(u)
    if not args.units:
        plan.sort(key=lambda u: (DOMAIN_ORDER[u.domain], -weights.get(u.id, 0.0), u.id))
    if args.limit:
        plan = plan[: args.limit]
    print(f"{len(plan)} units to do ({time.time() - t0:.0f} s to here)", flush=True)
    textures = not getattr(args, "no_textures", False)
    book = tex = None
    if textures and plan:
        from .materials import TextureIndex
        from .skins import SkinBook

        print("indexing the texture packs (once per game build) ...", flush=True)
        tex = TextureIndex(game, _tex_cache(out), gb)
        book = SkinBook(game, table.v)
        index["levelEnv"] = book.levels
    files: dict[str, str] = {}  # dedupe key -> file
    for e in index["units"].values():
        if e.get("key") and e.get("gameBuild") == gb and e.get("source") == index["source"]:
            files[e["key"]] = e["file"]
    done = skipped = failed = no_model = 0
    total_bytes = 0
    gate = getattr(args, "gate", None)  # a job's hook: called before each unit is handed out, may wait (a game runs)
    progress = getattr(args, "progress", None)  # a job's hook: (done, failed, total, last error)
    inflight = getattr(args, "inflight", None)  # a job's hook: the unit ids being built now
    # Units with the same model and armour share one file: one build per key, the others alias it.
    groups: dict[str, list] = {}
    for u in plan:
        have = index["units"].get(u.id)
        if have and not args.force and have.get("gameBuild") == gb and have.get("source") == index["source"] and (out / have["file"]).is_file():
            skipped += 1
            continue
        if (u.model, DYNMODEL) not in packs.where:
            # Not an error of the tool: the game ships no model under that name (base or patch packs).
            no_model += 1
            print(f"  {u.id}: skipped, the game has no model '{u.model}' in its packs (content or patch)", flush=True)
            continue
        u.skin_default, u.skins = None, []
        if book is not None:
            try:
                u.skin_default, u.skins = book.unit(u.id, table.v.blk(u.blk_path), tex.has)
            except Exception as e:  # noqa: BLE001  skins are a look; the model stands without them
                print(f"  {u.id}: skins not read ({e})", flush=True)
        looks = [u.skin_default.key() if u.skin_default else None, [k.key() for k in u.skins]]
        key = hashlib.sha1(json.dumps([u.model, u.domain, u.yaw_bone, u.pitch_bone, u.armour, u.mounts, looks], sort_keys=True).encode()).hexdigest()[:16]
        groups.setdefault(key, []).append(u)
    total = len(groups)
    last_error = None

    def record(key, us, meta, fname):
        for u in us:
            entry = {k: meta[k] for k in meta if k not in ("unit",)}
            entry.update({"file": fname, "key": key, "gameBuild": gb, "source": index["source"]})
            if u.id != meta.get("unit"):
                entry.update({"kind": u.kind, "type": u.type})
            index["units"][u.id] = entry
        for u in us:
            index["units"][u.id]["aliases"] = sorted({e2 for e2, x in index["units"].items() if x.get("file") == fname} - {u.id})

    jobs = max(1, int(getattr(args, "jobs", 1) or 1))
    todo = list(groups.items())
    n = 0
    _W["textures"] = textures
    if jobs == 1:
        _worker_init(str(game), gb, index["source"], str(out), textures)
        results = (( k, us, *_build_key(k, us)) for k, us in todo for _ in [gate() if gate else None])
    else:
        from concurrent.futures import ProcessPoolExecutor, FIRST_COMPLETED, wait

        def run_pool():
            with ProcessPoolExecutor(jobs, initializer=_worker_init,
                                     initargs=(str(game), gb, index["source"], str(out), textures)) as ex:
                pending = {}
                it = iter(todo)
                while True:
                    while len(pending) < jobs * 2:
                        nxt = next(it, None)
                        if nxt is None:
                            break
                        if gate:
                            gate()
                        pending[ex.submit(_build_key, *nxt)] = nxt
                        if inflight:
                            inflight([us[0].id for _k, us in pending.values()])
                    if not pending:
                        return
                    fin, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for f in fin:
                        k, us = pending.pop(f)
                        try:
                            yield (k, us, *f.result())
                        except Exception as e:  # noqa: BLE001  a worker that died
                            yield (k, us, None, None, f"worker: {e}")

        results = run_pool()
    for key, us, meta, fname, err in results:
        n += 1
        if err:
            failed += len(us)
            last_error = f"{us[0].id}: {err}"
            print(f"  {us[0].id}: FAILED {err}", flush=True)
        else:
            if key in files and fname != files[key] and (out / files[key]).is_file():
                pass
            files[key] = fname
            total_bytes += meta.pop("_bytes", 0)
            record(key, us, meta, fname)
            done += len(us)
        if n % 10 == 0 or n == total:
            print(f"[{n}/{total}] {us[0].id} ({us[0].domain})" + (f" tris {meta['tris']} dm {meta['dm']}" if not err else "") + f"  {time.time() - t0:.0f} s", flush=True)
        if progress:
            progress(n, failed, total, last_error)
        if n % 25 == 0:
            _write_index(index_path, index)
    try:
        _add_names(index, game)
    except Exception as e:  # noqa: BLE001  names are a convenience; the models stand without them
        print(f"names not read ({e})")
    _write_index(index_path, index)
    _write_hitparts(out, table.v, gb)
    print(f"done {done}, unchanged {skipped}, failed {failed}" + (f", without a model in the game {no_model}" if no_model else "")
          + f"; {total_bytes / 1e6:.0f} MB written; index {index_path}")
    return 0 if not failed or done else 1


_W: dict = {}


def _tex_cache(out: Path) -> Path:
    return Path(out) / ".cache" / "texture-index.json.gz"


def _worker_init(game: str, gb: str, source: str, out: str, textures: bool = True) -> None:
    from .dynmodel import Packs
    from .units import UnitTable

    g = Path(game)
    _W.update(packs=Packs(g / "content" / "base" / "res"), gb=gb, source=source, out=Path(out), look=None)
    if textures:
        from .materials import TextureIndex, load_desc

        _W["look"] = (load_desc(g / "content" / "base" / "res"), TextureIndex(g, _tex_cache(Path(out)), gb))
    if "table" not in _W:
        _W["table"] = None


def _build_key(key: str, us: list) -> tuple:
    """One shared file: built from the first unit of its group. Returns (meta, file name, error)."""
    from .dmparts import read_named
    from .glbout import write_unit_glb
    from .pack import build

    u = us[0]
    packs, out = _W["packs"], _W["out"]
    try:
        model = packs.load(u.model)
        dm = None
        cb = packs.blob(u.model + "_collision")
        if cb:
            try:
                dm = read_named(cb)
            except Exception as e:  # noqa: BLE001
                print(f"  {u.id}: damage model not read ({e})", flush=True)
        look = None
        if _W.get("look"):
            from .materials import bake_unit

            desc, tex = _W["look"]
            look = bake_unit(model, desc.get(u.model), tex, default_skin=getattr(u, "skin_default", None),
                             skins=getattr(u, "skins", []))
            if look.failed:
                print(f"  {u.id}: {len(set(look.failed))} texture(s) not read: {', '.join(sorted(set(look.failed))[:4])}", flush=True)
        b = build(model, u, dm, packs.dm_parents(u.model), look)
        fname = f"{u.id}.glb"
        lo, hi = b.box
        meta = {
            "unit": u.id, "kind": u.kind, "domain": u.domain, "type": u.type, "model": u.model,
            "anchor": "centre" if u.domain == "air" else "ground", "box": [*lo, *hi], "pivots": b.pivots,
            "length": round(hi[0] - lo[0], 3), "width": round(hi[2] - lo[2], 3), "height": round(hi[1] - lo[1], 3),
            "parts": sorted(b.lods[0].parts), "tris": [lod.tris for lod in b.lods],
            "sourceLods": [lod.source for lod in b.lods],
            "dm": len(b.dm), "armoured": sum(1 for d in b.dm if "mm" in d[3]),
            "notes": b.notes,
        }
        if look is not None:
            meta["materials"] = len(look.baked)
            meta["images"] = len(look.images)
            if look.normals:
                meta["normalMaps"] = len(look.normals)
            if look.variants:
                d = look.default_skin
                meta["variants"] = [{"name": "default", **(d.extras(True) if d is not None else {"default": True, "source": "default"})}] + [
                    {"name": v.skin.name, **v.skin.extras(False)} for v in look.variants]
        if b.joints:
            meta["joints"] = b.joints
        if b.floating:
            meta["floating"] = b.floating
        if b.twins:
            meta["twins"] = b.twins
        mm = [d[3]["mm"] for d in b.dm if "mm" in d[3]]
        if mm:
            meta["armourMm"] = [min(mm), max(mm)]
        if u.yaw_limits:
            meta["yawLimits"] = u.yaw_limits
        if u.pitch_limits:
            meta["pitchLimits"] = u.pitch_limits
        size = write_unit_glb(out / fname, b, meta, {"source": _W["source"], "version": 1, "game": "warthunder",
                                                     "gameBuild": _W["gb"], "unit": u.id, "scale": 1,
                                                     "materials": MATERIALS if look is not None else 0})
        meta["_bytes"] = size
        return meta, fname, None
    except Exception as e:  # noqa: BLE001
        return None, None, str(e) or type(e).__name__


def _add_names(index: dict, game: Path) -> int:
    """Each unit's real vehicle name, neutral over games, from the game's own localisation: `name` the short one
    ("M1A2 SEP", "T-80UD"), `names` the long one. Other games' packs match on `name`."""
    from ._deps import names as wtnames

    table = wtnames.load(game)
    n = 0
    for uid, e in index["units"].items():
        full, short, _key = table.lookup(uid)
        if short or full:
            e["name"] = (short or full).strip()
            e.pop("fullName", None)
            if full and full.strip() != e["name"]:
                e["names"] = [full.strip()]
            n += 1
    return n


def cmd_names(args) -> int:
    from ._deps import install

    game = install.find_game(args.game)
    out = _out_dir(args.out)
    if game is None or out is None or not (out / "model-pack.json").is_file():
        print("MISSING  the game or the pack (give --game / --out)", file=sys.stderr)
        return 2
    index = json.loads((out / "model-pack.json").read_text(encoding="utf-8"))
    n = _add_names(index, game)
    _write_index(out / "model-pack.json", index)
    print(f"names for {n} of {len(index['units'])} units")
    return 0


def _write_hitparts(out: Path, v, gb: str) -> int:
    """`hit-parts.json`: the damage-model part names replays number their hits by (`hitparts.py`), in that order."""
    from .hitparts import read

    names = read(v)
    doc = {"format": "3dheat-hit-parts", "version": 1, "game": "warthunder", "gameBuild": gb,
           "source": f"heat3d-wt-models {__version__}", "names": names}
    tmp = out / "hit-parts.json.part"
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out / "hit-parts.json")
    return len(names)


def cmd_hitparts(args) -> int:
    from ._deps import install, vromfs

    game = install.find_game(args.game)
    out = _out_dir(args.out)
    if game is None or out is None:
        print("MISSING  the game or the pack folder (give --game / --out)", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    n = _write_hitparts(out, vromfs.Vromfs(game / "aces.vromfs.bin"), _game_build(game))
    print(f"{n} hit part names in {out / 'hit-parts.json'}")
    return 0


CLASS = {"exp_tank": "tank", "exp_heavy_tank": "heavy_tank", "exp_tank_destroyer": "tank_destroyer",
         "exp_SPAA": "spaa", "exp_fighter": "fighter", "exp_assault": "attacker", "exp_bomber": "bomber",
         "exp_helicopter": "helicopter", "exp_torpedo_boat": "torpedo_boat", "exp_gun_boat": "gun_boat",
         "exp_torpedo_gun_boat": "torpedo_gun_boat", "exp_submarine_chaser": "submarine_chaser",
         "exp_destroyer": "destroyer", "exp_naval_ferry_barge": "barge", "exp_cruiser": "cruiser"}


def cmd_catalog(args) -> int:
    """`<levels>/warthunder/catalog.json`: every unit of the install with its display name, class, nation, rank,
    battle ratings (arcade, realistic, simulator), real vehicle key and the pack's model file where there is one."""
    from ._deps import install, names as wtnames, vromfs
    from .units import UnitTable

    game = install.find_game(args.game)
    out = _out_dir(args.out)
    if game is None or out is None:
        print("MISSING  the game or the pack folder (give --game / --out)", file=sys.stderr)
        return 2
    table = UnitTable(game)
    cost = vromfs.Vromfs(game / "char.vromfs.bin").blk("config/wpcost.blk")
    costs = {b.name.lower(): b for b in cost.blocks}
    lang = wtnames.load(game)
    pack = {}
    if (out / "model-pack.json").is_file():
        pack = json.loads((out / "model-pack.json").read_text(encoding="utf-8")).get("units", {})
    items = []
    for uid in table.ids():
        u = table.get(uid)
        c = costs.get(uid)
        if u is None and c is None:
            continue
        full, short, _k = lang.lookup(uid)
        it = {"id": uid, "kind": "vehicle", "name": (short or full or uid).strip()}
        if u is not None:
            it["domain"] = u.domain
            it["type"] = u.kind
        if c is not None:
            uc = str(c.get("unitClass") or "")
            it["class"] = CLASS.get(uc, uc.removeprefix("exp_").lower()) or (u.kind if u else "")
            nat = str(c.get("country") or "")
            if nat:
                it["nation"] = nat.removeprefix("country_")
            if isinstance(c.get("rank"), int):
                it["rank"] = c.get("rank")
            br = {}
            for mode, k in (("ab", "economicRankArcade"), ("rb", "economicRankHistorical"), ("sb", "economicRankSimulation")):
                r = c.get(k)
                if isinstance(r, (int, float)):
                    br[mode] = round(r / 3 + 1, 1)
            if br:
                it["br"] = br
        elif u is not None:
            it["class"] = u.kind
        if full and full.strip() != it["name"]:
            it["longName"] = full.strip()
        it["key"] = it["name"]
        e = pack.get(uid)
        if e and e.get("file"):
            it["model"] = f"model-packs/warthunder/{e['file']}"
        items.append(it)
    dest = out.parent.parent / "warthunder" / "catalog.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc = {"format": "3dheat-catalog", "version": 1, "game": "warthunder", "gameBuild": _game_build(game),
           "source": f"heat3d-wt-models {__version__}", "items": items}
    tmp = dest.with_suffix(".json.part")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(dest)
    print(f"{len(items)} units ({sum(1 for i in items if 'model' in i)} with a model) in {dest}")
    return 0


def cmd_report(args) -> int:
    """The pack's units whose full LOD has pieces standing apart (`floating`) or is over its budget."""
    from .pack import BUDGET, LARGE_SOURCE

    out = _out_dir(args.out)
    if out is None or not (out / "model-pack.json").is_file():
        print("MISSING  the pack (give --out)", file=sys.stderr)
        return 2
    units = json.loads((out / "model-pack.json").read_text(encoding="utf-8"))["units"]
    floating = {k: e["floating"] for k, e in units.items() if e.get("floating")}
    over = {k: e["tris"][0] for k, e in units.items() if e.get("tris") and e["tris"][0] > BUDGET.get(e.get("domain"), (1e9,))[0] * LARGE_SOURCE * 1.15}
    old = sum(1 for e in units.values() if e.get("source") != f"heat3d-wt-models {__version__}")
    for k, f in sorted(floating.items()):
        print(f"floating  {k}: " + ", ".join(f"{p} {n}" for p, n in sorted(f.items())))
    for k, t in sorted(over.items(), key=lambda x: -x[1]):
        print(f"over      {k}: {t} triangles")
    print(f"{len(units)} units: {len(floating)} with floating pieces, {len(over)} over budget, {old} from another tool version")
    return 0


def cmd_dmparts(args) -> int:
    """
    Every damage-model part of the pack's ground units and ships put on the part it moves with, from the damage
    model's own node tree (`pack.dm_part`), in the .glb files as they are: only their `part` extras change, so a pack
    built before 0.2.3 gets this without a rebuild. A unit whose parts all stay is left alone.
    """
    from types import SimpleNamespace

    from .dynmodel import Packs
    from .pack import _mounts, dm_part
    from .units import UnitTable

    game, missing = _check(args)
    out = _out_dir(args.out)
    if missing or out is None or not (out / "model-pack.json").is_file():
        for m in missing or ["the pack (give --out)"]:
            print("MISSING  " + m, file=sys.stderr)
        return 2
    index_path = out / "model-pack.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    table = UnitTable(game)
    packs = Packs(game / "content" / "base" / "res")
    seen: dict[str, str] = {}
    files = moved = parts = 0
    for uid, e in sorted(index["units"].items()):
        u = table.get(uid)
        if u is None or u.domain == "air" or not e.get("dm") or e["file"] in seen:
            continue
        seen[e["file"]] = uid
        tree = packs.dm_parents(u.model)
        if not tree:
            continue
        sk, par = packs.skeleton(u.model)
        mounts = _mounts(u, SimpleNamespace(parents=par, skeleton=sk), u.domain)
        p = out / e["file"]
        blob = p.read_bytes()
        (n,) = struct.unpack_from("<I", blob, 12)
        g = json.loads(blob[20:20 + n])
        root = g["nodes"][0].get("extras") or {}
        changed = 0
        for nd in g["nodes"]:
            nm = nd.get("name", "")
            if not nm.startswith("dm:"):
                continue
            x = nd.setdefault("extras", {})
            part = dm_part(nm[3:], u, u.domain, root.get("pivots") or {}, root.get("joints") or {}, mounts, tree)
            if x.get("part", "hull") != part:
                x["part"] = part
                changed += 1
        if changed:
            g["asset"].setdefault("extras", {})["dmParts"] = f"heat3d-wt-models {__version__}"
            js = json.dumps(g, separators=(",", ":")).encode()
            js += b" " * ((-len(js)) % 4)
            rest = blob[20 + n:]
            tmp = p.with_suffix(".glb.part")
            tmp.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + len(rest)) + struct.pack("<II", len(js), 0x4E4F534A) + js + rest)
            tmp.replace(p)
            moved += 1
            parts += changed
        files += 1
        if files % 100 == 0:
            print(f"{files} files, {moved} changed ({parts} parts)", flush=True)
    for e in index["units"].values():
        if e.get("file") in seen and e.get("domain") != "air":
            e["dmParts"] = f"heat3d-wt-models {__version__}"
    _write_index(index_path, index)
    print(f"{files} files with a damage-model tree: {moved} changed, {parts} parts moved to the part they move with")
    return 0


def _write_index(p: Path, index: dict) -> None:
    tmp = p.with_suffix(".json.part")
    tmp.write_text(json.dumps(index, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(p)


#: The commands, with what each does (their `--help`, and the docs' command reference).
COMMANDS = {
    "build": "build the model pack: every unit, ground first, then air, then ships",
    "check": "say what is found (the game, the Oodle library, the output folder) and what is missing",
    "names": "write the units' real names into a built pack's model-pack.json",
    "hitparts": "write hit-parts.json alone: the part names replays number hits by",
    "catalog": "write <levels>/warthunder/catalog.json: every unit with its name, class, nation, rank and battle ratings",
    "report": "list a built pack's units with pieces standing apart or over their triangle budget",
    "dmparts": "put a built pack's armour plates on the part they move with, without a rebuild",
}


def parser() -> argparse.ArgumentParser:
    """The command line: every command and its options (also what tools/gen_docs_reference.py documents)."""
    ap = argparse.ArgumentParser(prog="heat3d-wt-models", description=__doc__.split("\n\n")[0],
                                 epilog="It reads the files of your own install; the pack it writes stays on your machine.")
    sub = ap.add_subparsers(dest="cmd")
    for name, what in COMMANDS.items():
        s = sub.add_parser(name, help=what, description=what[0].upper() + what[1:] + ".")
        s.add_argument("--game", help="the War Thunder folder (found by itself when left out)")
        s.add_argument("--out", "-o", help="the pack folder (default <HEAT3D_LEVELS>/model-packs/warthunder)")
        if name == "build":
            s.add_argument("--units", help="comma-separated unit ids")
            s.add_argument("--rank", help="a converted-replay index (3dheat-index.jsonl.gz): the units in it, most played first")
            s.add_argument("--all", action="store_true", help="with --rank: every unit, ranked ones first")
            s.add_argument("--domains", help="ground,air,sea (default all)")
            s.add_argument("--limit", type=int, default=0, help="build at most this many units (0: all)")
            s.add_argument("--force", action="store_true", help="rebuild units already in the pack")
            s.add_argument("--verbose", "-v", action="store_true", help="say more about each unit")
            s.add_argument("--jobs", "-j", type=int, default=1, help="units built at once (processes)")
            s.add_argument("--no-textures", action="store_true",
                           help="geometry only: no materials, colours or images (smaller, as before 0.4.0)")
    return ap


def main(argv=None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "names":
        return cmd_names(args)
    if args.cmd == "hitparts":
        return cmd_hitparts(args)
    if args.cmd == "catalog":
        return cmd_catalog(args)
    if args.cmd == "report":
        return cmd_report(args)
    if args.cmd == "dmparts":
        return cmd_dmparts(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
