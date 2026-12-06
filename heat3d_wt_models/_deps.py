"""The War Thunder reading package (heat3d-ext-warthunder): installed, or the sibling checkout beside this one."""

from __future__ import annotations

import sys
from pathlib import Path

try:
    from heat3d_ext_warthunder import collision, install, names, oodle, vromfs  # noqa: F401
except ImportError:  # not installed: the checkout next to this one (exporters/ext/warthunder-replay)
    here = Path(__file__).resolve().parents[2] / "warthunder-replay"
    if not (here / "heat3d_ext_warthunder").is_dir():
        raise SystemExit(
            "heat3d-wt-models needs the War Thunder reader heat3d-ext-warthunder: install it "
            "(pip install -e exporters/ext/warthunder-replay) or keep its checkout beside this one."
        )
    sys.path.append(str(here))
    from heat3d_ext_warthunder import collision, install, names, oodle, vromfs  # noqa: F401
