"""The standalone app's spec, the plugin manifest and the version: no game files needed."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from heat3d_wt_models import __version__, cli
from heat3d_wt_models import standalone_spec as S

ROOT = Path(__file__).resolve().parents[1]


def _builder():
    spec = importlib.util.spec_from_file_location("build_standalone", ROOT / "tools" / "build_standalone.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_one_version_everywhere():
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == __version__ == S.SPEC.version
    assert f'version = "{__version__}"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f"## {__version__}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_spec_names_this_repository_and_its_tool():
    s = S.SPEC
    assert s.id == "heat3d-wt-models" and s.repo == "Holdi601/3DHeat-Ext-WTModels"
    assert s.has_content() and not s.has_maps()
    assert s.tools == {"heat3d-wt-models": "heat3d_wt_models.cli:main"}
    assert "Not affiliated" in s.notice


def test_plugin_manifest_matches_the_spec():
    m = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    _builder().check_plugin(m, S.SPEC)
    assert "models" in m["capabilities"]


def test_contents_one_entry_from_the_install_files(tmp_path):
    assert S._contents(tmp_path) == []
    (tmp_path / "aces.vromfs.bin").write_bytes(b"x")
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "pkg_main.ver").write_text("2.99.0.1\n", encoding="utf-8")
    [m] = S._contents(tmp_path)
    assert m.id == "models" and m.kind == "models" and len(m.sources) == 2
    assert S._build(tmp_path) == "2.99.0.1"
    assert S._existing(tmp_path / "out", m) == [tmp_path / "out" / "model-pack.json"]


def test_unknown_content_is_refused(tmp_path):
    from heat3d_ext_warthunder.app.spec import MapSource

    with pytest.raises(ValueError):
        S._extract_content(tmp_path, MapSource("catalog", "x", [], kind="catalog"), tmp_path, print)


def test_build_output_goes_to_the_log_line_by_line():
    got = []
    w = S._Lines(got.append)
    w.write("first line\nsecond")
    w.write(" half\n\n")
    w.write("tail")
    w.flush()
    assert got == ["first line", "second half", "tail"]


def test_cli_help_and_no_verb(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    assert cli.main([]) == 1
    assert "build" in capsys.readouterr().out


def test_build_without_a_game_names_what_is_missing(tmp_path, monkeypatch, capsys):
    from heat3d_ext_warthunder import install

    monkeypatch.setattr(install, "find_game", lambda given=None: None)  # as on a computer without the game
    code = cli.main(["check", "--game", str(tmp_path / "nowhere"), "--out", str(tmp_path / "pack")])
    assert code == 1
    assert "War Thunder" in capsys.readouterr().out
    assert not (tmp_path / "pack" / "model-pack.json").exists()
