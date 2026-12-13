"""The unit table: which files of the game's archive are units, and their kind and domain (made-up file names)."""

from __future__ import annotations

from heat3d_wt_models import units


def test_structures_only_the_ones_replays_record(monkeypatch):
    """Of the structures folder only airfield radars and barrage balloons are units (replays record them as units of
    their own); buildings and bunkers are level scenery. A balloon floats: domain air."""

    class Archive:
        def __init__(self, path):
            self.files = ["gamedata/units/structures/test_airfield_radar.blk",
                          "gamedata/units/structures/test_barrage_balloon.blk",
                          "gamedata/units/structures/test_bunker.blk",
                          "gamedata/units/tankmodels/test_tank.blk",
                          "gamedata/units/structures/sub/test_radar.blk"]

    monkeypatch.setattr(units.vromfs, "Vromfs", Archive)
    t = units.UnitTable(units.Path("."))
    assert t.ids() == ["test_airfield_radar", "test_barrage_balloon", "test_tank"]
    assert t.paths["test_airfield_radar"][1] == "structure"
    radar = units.Unit("test_airfield_radar", "", "structure", "")
    balloon = units.Unit("test_barrage_balloon", "", "structure", "")
    assert (radar.domain, balloon.domain) == ("ground", "air")
