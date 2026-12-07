"""
A unit's skins: its own default look and the game's free look-variants it picks by the map's climate.

Where it comes from (the install's files; read only):

- the unit's file (`aces.vromfs.bin`, e.g. `gamedata/units/tankmodels/<unit>.blk`): `default_skin` (the unit's own
  default, when it differs from its model's: a variant's colours, markings), and one `skin` block per skin with its
  `replace_tex { from, to }` (a texture of the model replaced by another, e.g. the camouflage) and
  `set_tex { from, to, param = 'camo_skin_tex' }` (a picture laid over the camouflage through the first texture
  coordinates on the materials whose colour map is `from`: markings, a painted pattern). `default_skin_tomoe` (a
  region's censored flags) is not used.
- `char.vromfs.bin` `config/skins.blk`: `<unit>/<skin>` with `costGold` (bought) and `unlock` (earned in play);
  a skin without an entry comes with the unit. `costGold = -1` / `hideUntilUnlocked`: event skins.
- `aces.vromfs.bin` `config/skinsLocations.blk`: `<unit>/<skin>` or `<skin>` -> its `camoType`s (forest, desert,
  winter, urban, fictional). A level's own file (`levels/<level>.blk`) names the climates its vehicles wear in
  `technicsSkins { groundSkin = ... }`; the game's "skin by location" choice takes, of the skins the player has,
  the one whose camoTypes share most with the level's list (`scripts/customization/skinLocations.nut`). A skin with
  no camoType is never picked by location.

Which variants a unit gets: the default, and of its skins that come with it or are earned in play (not bought,
not event skins) and whose textures the install has, those the game picks by location: one per climate (winter,
desert, forest, urban), at most `MAX_EXTRA`.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from ._deps import vromfs

ENV_ORDER = ("winter", "desert", "forest", "urban")
MAX_EXTRA = 3


def _strip(name) -> str:
    return str(name or "").split("*")[0]


@dataclass
class Skin:
    name: str
    replace: dict = field(default_factory=dict)  # model texture -> texture
    overlay: dict = field(default_factory=dict)  # colour map -> camo_skin_tex picture
    envs: list = field(default_factory=list)
    label: str = ""
    source: str = "default"  # default, location
    access: str = ""  # free (comes with the unit), unlock (earned in play), gold, event

    def key(self) -> list:
        return [self.name, sorted(self.replace.items()), sorted(self.overlay.items())]

    def extras(self, default: bool) -> dict:
        out: dict = {"default": True} if default else {}
        if self.label:
            out["label"] = self.label
        if self.envs:
            out["env"] = self.envs[0]
            if len(self.envs) > 1:
                out["envs"] = list(self.envs)
        out["source"] = self.source
        return out


def _texmap(block, want: str) -> dict:
    out = {}
    for r in block.blocks:
        if r.name != want:
            continue
        a, b = _strip(r.get("from")), _strip(r.get("to"))
        if a and b and (want == "replace_tex" or r.get("param") == "camo_skin_tex"):
            out[a] = b
    return out


class SkinBook:
    """The install's skin tables, read once."""

    def __init__(self, game, aces=None):
        from pathlib import Path

        g = Path(game)
        self.aces = aces if aces is not None else vromfs.Vromfs(g / "aces.vromfs.bin")
        self.cost: dict = {}
        self.where: dict = {}
        self.levels: dict = {}
        self.labels: dict = {}
        try:
            for b in vromfs.Vromfs(g / "char.vromfs.bin").blk("config/skins.blk").blocks:
                self.cost[b.name] = dict(b.params)
        except Exception:  # noqa: BLE001  without the table every skin counts as bought: default only
            self.cost = None
        try:
            for b in self.aces.blk("config/skinslocations.blk").blocks:
                if b.name not in ("camo_type_visible", "camo_type_icons"):
                    self.where[b.name] = [str(v) for k, v in b.params if k == "camoType"]
        except Exception:  # noqa: BLE001
            pass
        for n in self.aces.files:
            if n.startswith("levels/") and n.endswith(".blk") and n.count("/") == 1 and not n[7:].startswith("_"):
                try:
                    t = self.aces.blk(n).block("technicsSkins")
                except Exception:  # noqa: BLE001
                    continue
                if t is not None:
                    self.levels[n[7:-4]] = [str(v) for k, v in t.params if k == "groundSkin"]
        try:
            raw = vromfs.Vromfs(g / "lang.vromfs.bin").files.get("lang/unlocks_skins.csv")
            if raw:
                for row in csv.reader(io.StringIO(raw.decode("utf-8", "replace")), delimiter=";"):
                    if len(row) > 1:
                        self.labels.setdefault(row[0], row[1])
        except Exception:  # noqa: BLE001  labels are a convenience
            pass

    def access(self, uid: str, skin: str) -> str:
        if self.cost is None:
            return "gold"
        c = self.cost.get(f"{uid}/{skin}")
        if c is None:
            return "free"
        if c.get("costGold") == -1 or c.get("hideUntilUnlocked"):
            return "event"
        return "unlock" if c.get("unlock") else "gold"

    def unit(self, uid: str, blk, has_texture) -> tuple[Skin | None, list]:
        """(the unit's default_skin or None, its variants in the order to write them). `blk` is the unit's file,
        `has_texture(name)` says whether the install holds a texture."""
        default = None
        skins: list[Skin] = []
        for b in blk.blocks:
            if b.name == "default_skin":
                rep, ov = _texmap(b, "replace_tex"), _texmap(b, "set_tex")
                if rep or ov:
                    default = Skin("default", rep, ov)
            elif b.name == "skin" and b.get("name"):
                name = str(b.get("name"))
                s = Skin(name, _texmap(b, "replace_tex"), _texmap(b, "set_tex"), source="location")
                s.envs = [e for e in (self.where.get(f"{uid}/{name}") or self.where.get(name) or [])
                          if e != "fictional"]
                s.access = self.access(uid, name)
                loc = str(b.get("nameLocId") or f"skin/{name}")
                s.label = self.labels.get(loc, "")
                if (s.replace or s.overlay) and s.envs and s.access in ("free", "unlock") \
                        and all(has_texture(t) for t in [*s.replace.values(), *s.overlay.values()]):
                    skins.append(s)
        if default is not None:
            default.envs = [e for e in (self.where.get(f"{uid}/default") or []) if e != "fictional"]
        have = set(default.envs[:1]) if default is not None else set()
        picked: list[Skin] = []
        for env in ENV_ORDER:
            if env in have or len(picked) >= MAX_EXTRA:
                continue
            best = [s for s in skins if s.envs and s.envs[0] == env and s not in picked]
            best.sort(key=lambda s: (s.access != "free", len(s.envs)))
            if best:
                picked.append(best[0])
                have.add(env)
        return default, picked
