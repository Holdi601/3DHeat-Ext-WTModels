"""Format helpers on synthetic data: the .glb buffers, hit part numbers and names, colour conversion."""

from __future__ import annotations

import numpy as np
import pytest

from heat3d_wt_models import glbout, hitparts


def test_primitive_accessors_and_alignment():
    b = glbout._Bin()
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0]], np.float32)
    f = np.array([[0, 1, 2]], np.int64)
    p = b.prim(v, f, uv=np.zeros((3, 2)), colour=[10, 20, 30, 255], material=0)
    assert set(p["attributes"]) == {"POSITION", "TEXCOORD_0", "COLOR_0"} and p["material"] == 0
    pos = b.accessors[p["attributes"]["POSITION"]]
    assert pos["count"] == 3 and pos["min"] == [0, 0, 0] and pos["max"] == [1, 2, 0]
    col = b.accessors[p["attributes"]["COLOR_0"]]
    assert col["componentType"] == 5121 and col["normalized"]
    idx = b.accessors[p["indices"]]
    assert idx["componentType"] == 5123 and idx["count"] == 3  # u16 while it fits
    assert all(view["byteOffset"] % 4 == 0 for view in b.views)
    assert sum(len(c) for c in b.chunks) == b.size


def test_wide_indices_past_65535_vertices():
    b = glbout._Bin()
    v = np.zeros((70000, 3), np.float32)
    m = b.mesh(v, np.array([[0, 1, 69999]]))
    assert b.accessors[m["primitives"][0]["indices"]]["componentType"] == 5125


def test_colour_helpers():
    assert glbout._srgb8([1.0, 0.5, -1.0]) == [255, 128, 0, 255]
    assert glbout._lin(0.0) == 0.0 and glbout._lin(1.0) == pytest.approx(1.0)
    assert glbout._lin(0.5) == pytest.approx(0.2140, abs=1e-3)


def test_part_number_from_the_part_word():
    assert hitparts.part_number(0x0002) == 1  # bit 0 is a flag, bits 1-6 the low bits
    assert hitparts.part_number(0x007E) == 63
    assert hitparts.part_number(0x0180) == 64  # bit 7 says byte 1 carries bits 6+
    assert hitparts.part_number(0x0300) == 0  # without bit 7 byte 1 is not read


def test_template_names_expand_with_their_width():
    assert hitparts._expand("track_r") == ["track_r"]
    assert hitparts._expand("wheel_#3#_l") == ["wheel_1_l", "wheel_2_l", "wheel_3_l"]
    assert hitparts._expand("ammo_#08:10#") == ["ammo_08", "ammo_09", "ammo_10"]
    assert len(hitparts._expand("a_#2#_#3#")) == 6


class _Blk:
    def __init__(self, name, blocks=(), **values):
        self.name, self.blocks, self.values = name, list(blocks), values

    def get(self, k):
        return self.values.get(k)


def test_names_in_replay_order_without_repeats():
    root = _Blk("root", [
        _Blk("default", [_Blk("x")]),
        _Blk("tank", [_Blk("body_front"), _Blk("wheels", template="wheel_#2#"), _Blk("body_front")]),
    ])
    assert hitparts.names_of(root) == ["default", "body_front", "wheel_1", "wheel_2"]
