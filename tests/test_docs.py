"""The documentation site: the command reference is what the code says, and every command has its page."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from heat3d_wt_models import cli

ROOT = Path(__file__).resolve().parents[1]


def test_command_reference_is_current():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "gen_docs_reference.py"), "--check"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_command_has_a_page_and_a_home_row():
    home = (ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    for name in cli.COMMANDS:
        page = ROOT / "docs" / f"{name}.md"
        assert page.is_file(), name
        assert f"`{name}`" in page.read_text(encoding="utf-8"), name
        assert f"[`{name}`]({name}.md)" in home, name
