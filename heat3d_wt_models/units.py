"""
War Thunder units from the install's `aces.vromfs.bin`: each unit's render model, kind and type, the bones its main
gun turns on, and the armour of its damage-model parts (`DamageParts`: per part its thickness in mm and its armour
class, from the part's own block or the group above it).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ._deps import vromfs

FOLDERS = {
    "gamedata/units/tankmodels/": "tank",
    "gamedata/units/wheeled_vehicles/": "tank",
    "gamedata/units/tracked_vehicles/": "tank",
    "gamedata/units/air_defence/": "tank",
    "gamedata/flightmodels/": "aircraft",
    "gamedata/units/ships/": "ship",
    "gamedata/units/structures/": "structure",
}
DOMAIN = {"tank": "ground", "aircraft": "air", "helicopter": "air", "ship": "sea", "structure": "ground"}
#: The structures replays record as units of their own (airfield radars, barrage balloons): the rest of the folder
#: (buildings, bunkers, fences) is level scenery, drawn with the level.
STRUCTURE_UNITS = re.compile(r"radar|balloon")


_AIR_GROUP = re.compile(r"^(c_dural|c_wood|alum_alloy|boron_carbide|[a-z]+?)(\d+(?:_\d+)?)(?:_[a-z].*)?$")


@dataclass
class Unit:
    id: str
    blk_path: str
    kind: str  # tank, aircraft, helicopter, ship, structure (an airfield radar, a barrage balloon)
    model: str
    type: str = ""
    yaw_bone: str = ""
    pitch_bone: str = ""
    barrel_bone: str = ""
    yaw_limits: list = field(default_factory=list)
    pitch_limits: list = field(default_factory=list)
    armour: dict = field(default_factory=dict)  # dm part -> {mm, class, group, through?}
    # A ship's turned weapons: (turret bone, gun bone, yaw limits, pitch limits), one each turret, in the file's order.
    mounts: list = field(default_factory=list)

    @property
    def domain(self) -> str:
        if self.kind == "structure" and "balloon" in self.id:
            return "air"  # a barrage balloon floats: drawn on the replay's airship figure, not a ground one
        return DOMAIN[self.kind]


class UnitTable:
    def __init__(self, game: Path):
        self.v = vromfs.Vromfs(game / "aces.vromfs.bin")
        self.paths: dict[str, tuple[str, str]] = {}
        for name in self.v.files:
            for folder, kind in FOLDERS.items():
                if name.startswith(folder) and name.endswith(".blk") and "/" not in name[len(folder):]:
                    uid = name[len(folder):-4].lower()
                    if kind == "structure" and not STRUCTURE_UNITS.search(uid):
                        continue
                    self.paths.setdefault(uid, (name, kind))
        self._cache: dict[str, Unit | None] = {}

    def ids(self) -> list[str]:
        return sorted(self.paths)

    def get(self, uid: str) -> Unit | None:
        uid = uid.lower()
        if uid in self._cache:
            return self._cache[uid]
        u = None
        if uid in self.paths:
            try:
                u = self._read(uid, *self.paths[uid])
            except Exception:  # noqa: BLE001  a unit file that does not read is a missing unit
                u = None
        self._cache[uid] = u
        return u

    def _read(self, uid: str, path: str, kind: str) -> Unit | None:
        b = self.v.blk(path)
        model = b.get("model")
        if not isinstance(model, str) or not model:
            return None
        if kind == "aircraft" and b.block("helicopter") is not None:
            kind = "helicopter"
        u = Unit(uid, path, kind, model, type=str(b.get("type") or ""))
        cw = b.block("commonWeapons")
        if cw is not None:
            seen = set()
            for w in cw.blocks:
                t = w.block("turret") if w.name == "Weapon" else None
                if t is None or not t.get("head"):
                    continue
                head, gun = str(t.get("head") or ""), str(t.get("gun") or "")
                lim = w.block("limits")
                yl = list(lim.get("yaw") or []) if lim is not None else []
                pl = list(lim.get("pitch") or []) if lim is not None else []
                if not u.yaw_bone:
                    u.yaw_bone, u.pitch_bone, u.barrel_bone = head, gun, str(t.get("barrel") or "")
                    u.yaw_limits, u.pitch_limits = yl, pl
                if kind != "ship":
                    break
                if head not in seen:
                    seen.add(head)
                    u.mounts.append((head, gun, yl, pl))
        dp = b.block("DamageParts")
        if dp is not None:
            base_cls = dp.get("armorClass")
            for grp in dp.blocks:
                g_cls = grp.get("armorClass", base_cls)
                g_mm = grp.get("armorThickness")
                for part in grp.blocks:
                    if not part.name.endswith("_dm"):
                        continue
                    mm = part.get("armorThickness", g_mm)
                    e = {"group": grp.name, "class": part.get("armorClass", g_cls)}
                    if not isinstance(mm, (int, float)) and kind in ("aircraft", "helicopter"):
                        # An aircraft's parts sit in groups named by material and thickness: armor8_5 is 8.5 mm of
                        # armour, glass64 64 mm of glass, dural3_nb_wing 3 mm of duralumin; steel, dural: no thickness.
                        m = _AIR_GROUP.match(grp.name)
                        if m:
                            mm = float(m.group(2).replace("_", "."))
                            e["class"] = e["class"] or m.group(1)
                    if isinstance(mm, (int, float)):
                        e["mm"] = round(float(mm), 2)
                    th = part.get("armorThrough")
                    if isinstance(th, (int, float)):
                        e["through"] = round(float(th), 2)
                    hp = part.get("hp", grp.get("hp"))
                    if isinstance(hp, (int, float)):
                        e["hp"] = round(float(hp), 1)
                    u.armour[part.name] = e
        return u
