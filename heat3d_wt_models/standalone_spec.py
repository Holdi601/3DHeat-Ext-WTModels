"""
The standalone app's description of this tool: the War Thunder install it reads, the checks before the model
pack can be built, and the pack itself as one content entry (`models`). The window, `--check`, `status`, `extract`
and the updates come from the shared 3DHeat extractor kit that the War Thunder reader (heat3d-ext-warthunder)
carries. `python -m heat3d_wt_models.standalone_spec` runs the app from a checkout; the release executables run
the same.
"""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

from heat3d_ext_warthunder.app.spec import Check, GameSpec, MapSource, Spec

from . import __version__

#: The pack's index, written last by a build: the content entry's output.
INDEX = "model-pack.json"
#: The install files whose change means a game update (new or changed units, models or skins).
_SOURCES = ("aces.vromfs.bin", "char.vromfs.bin", "content/pkg_main.ver", "version")


def _find(given: str | None) -> Path | None:
    from heat3d_ext_warthunder.install import find_game

    return find_game(given)


def _build(game: Path) -> str | None:
    for name in ("content/pkg_main.ver", "version"):
        try:
            text = (game / name).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if text:
            return text.splitlines()[0][:40]
    return None


def _contents(game: Path) -> list[MapSource]:
    sources = [game / f for f in _SOURCES if (game / f).is_file()]
    if not sources:
        return []
    return [MapSource("models", "Vehicle, aircraft and ship models", sources, kind="models")]


class _Lines(io.TextIOBase):
    """stdout of the build, line by line into the app's log (with --progress-json stdout carries JSON only)."""

    def __init__(self, log):
        self.log, self.buf = log, ""

    def write(self, s: str) -> int:
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                self.log(line)
        return len(s)

    def flush(self) -> None:
        if self.buf.strip():
            self.log(self.buf)
        self.buf = ""


def _extract_content(game: Path, m: MapSource, out: Path, log) -> list[Path]:
    if m.id != "models":
        raise ValueError(f"no content {m.id!r}")
    from .cli import main

    sink = _Lines(log)
    with contextlib.redirect_stdout(sink):
        code = main(["build", "--game", str(game), "--out", str(out)])
    sink.flush()
    index = out / INDEX
    if code != 0 or not index.is_file():
        raise RuntimeError(f"heat3d-wt-models build exited {code}")
    return [index]


def _existing(out: Path, m: MapSource) -> list[Path]:
    return [out / INDEX]


def _checks(found: dict, levels: Path) -> list[Check]:
    from heat3d_ext_warthunder.oodle import find_oodle

    game = found.get("warthunder")
    lib = find_oodle(game) if game else None
    checks = [Check(
        "oodle", "Oodle library (from your own War Thunder install)", lib is not None,
        str(lib) if lib else "not found; the models need it. Set HEAT3D_OODLE to the file in your install.",
    )]
    try:
        import fast_simplification  # noqa: F401

        checks.append(Check("simplify", "Mesh simplifier (fast-simplification)", True, "found"))
    except ImportError:
        checks.append(Check("simplify", "Mesh simplifier (fast-simplification)", False,
                            "missing: pip install fast-simplification"))
    return checks


SPEC = Spec(
    id="heat3d-wt-models",
    name="3DHeat War Thunder models",
    repo="Holdi601/3DHeat-Ext-WTModels",
    version=__version__,
    tools={"heat3d-wt-models": "heat3d_wt_models.cli:main"},
    default_tool="heat3d-wt-models",
    description="War Thunder vehicle, aircraft and ship models from your own install, for the 3DHeat viewer",
    module="heat3d_wt_models.standalone_spec",
    games=[GameSpec(
        key="warthunder", label="War Thunder", find=_find, subdir="model-packs/warthunder", build=_build,
        contents=_contents, extract_content=_extract_content, existing_outputs=_existing,
        output_version="0.5.0",
        platforms=("windows-x64", "linux-x64", "macos-arm64"),
    )],
    checks=_checks,
    min_free_gb=15.0,
    notice="Not affiliated with or endorsed by Gaijin Entertainment.",
)

if __name__ == "__main__":
    from heat3d_ext_warthunder.app.entry import main

    raise SystemExit(main(SPEC))
