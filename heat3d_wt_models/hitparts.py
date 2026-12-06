"""
The names of the damage-model parts a replay's hits name by number.

A hit message carries its part as a variable-length number (byte 0: bit 0 a flag, bits 1-6 the low six bits, bit 7
set when byte 1 follows with the bits above). The number is the part's place in the game's list of part names, which
the client builds from `config/damagemodelparts.blk`: its blocks depth first, `default` and `default_v1` first; a block
with a `template` stands for the names it expands to (`name_#30#` -> name_01 .. name_30, the digits as wide as the
number is written; `name#1:8#` -> name1 .. name8), a block without blocks under it for its own name, a block with
blocks under it only for what is under it; a name already listed keeps its first place. Checked against the exact hit points of six server battles (converter 0.2.3: the points lie on the part hit, median
1 mm): of 4,249 hits with a point, 4,194 (98.7%) lie on the part their number names; the rest on a part touching it
(a gun mask and the turret front behind it). An earlier check on points read 2.5 times too close had suggested six
blocks numbered after the list (`LATE`, now empty); with exact points every block is in its place.
"""

from __future__ import annotations

import re

LATE: set = set()  # blocks numbered after the list: none known
_T = re.compile(r"#(\d+)(?::(\d+))?#")


def _expand(t: str) -> list[str]:
    m = _T.search(t)
    if not m:
        return [t]
    a, b = m.group(1), m.group(2)
    lo, hi = (1, int(a)) if b is None else (int(a), int(b))
    out: list[str] = []
    for i in range(lo, hi + 1):
        out += _expand(t[: m.start()] + f"{i:0{len(a)}d}" + t[m.end():])
    return out


def names_of(blk) -> list[str]:
    """The part names in the order replays number them, from the parsed `config/damagemodelparts.blk`."""
    names: list[str] = []

    def walk(b):
        for sub in b.blocks:
            if sub.name in LATE:
                continue
            t = sub.get("template")
            if isinstance(t, str):
                names.extend(_expand(t))
            elif sub.name in ("default", "default_v1") or not sub.blocks:
                names.append(sub.name)
            else:
                walk(sub)

    walk(blk)
    seen: set[str] = set()
    out = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def part_number(word: int) -> int:
    """The part number in a hit's part word (the two bytes as the replay converters write them, little-endian)."""
    lo = word & 0xFF
    return ((lo >> 1) & 63) | (((word >> 8) & 0x7F) << 6 if lo & 0x80 else 0)


def read(vromfs) -> list[str]:
    return names_of(vromfs.blk("config/damagemodelparts.blk"))
