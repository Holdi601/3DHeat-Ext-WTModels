"""
Writes docs/cli-reference.md from the code itself - the command line's own parser: every command, its options and
their help - so the page cannot drift from the program.

    python tools/gen_docs_reference.py           # rewrite the page
    python tools/gen_docs_reference.py --check   # exit 1 when the page differs from what the code says

The page is built from the parser's objects, not from `--help` text, so it is the same on every Python version.
Run it before every release (docs/maintaining.md); tests/test_docs.py runs `--check`. Do not edit the page by hand.
"""

from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
OUT = os.path.join(ROOT, "docs", "cli-reference.md")
COMMAND = "heat3d-wt-models"
NOTE = "This page is generated from the code by `tools/gen_docs_reference.py`; do not edit it by hand."
#: The page that explains each command step by step.
PAGES = {"build": "build.md", "check": "check.md", "names": "names.md", "hitparts": "hitparts.md",
         "catalog": "catalog.md", "report": "report.md", "dmparts": "dmparts.md"}


def _cell(text: str) -> str:
    return text.strip().replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def _options(p: argparse.ArgumentParser) -> list[str]:
    rows = ["| Option | Value | What it does |", "|---|---|---|"]
    for a in p._actions:
        if isinstance(a, argparse._HelpAction) or not a.option_strings:
            continue
        names = ", ".join(f"`{o}`" for o in a.option_strings)
        if a.nargs == 0:
            value = "-"
        else:
            value = f"`{a.metavar or a.dest.upper()}`" + (" (a number)" if a.type is int else "")
        what = a.help or ""
        if a.nargs != 0 and a.default not in (None, argparse.SUPPRESS) and "default" not in what:
            what += f" (default {a.default})"
        rows.append(f"| {names} | {value} | {_cell(what)} |")
    return rows


def build() -> str:
    sys.path.insert(0, ROOT)
    from heat3d_wt_models import cli

    ap = cli.parser()
    sub = next(a for a in ap._actions if isinstance(a, argparse._SubParsersAction))
    out = ["---", "title: Command reference", "nav_order: 90", "---", "", "# Command reference", "", NOTE,
           "The other pages explain each command step by step.", "",
           f"## `{COMMAND}`", "", _cell(ap.description or ""), "", f"`{COMMAND} <command> [options]`, one of:", "",
           "| Command | What it does | Page |", "|---|---|---|"]
    helps = {c.dest: c.help for c in sub._choices_actions}
    for name in sub.choices:
        page = PAGES.get(name)
        out.append(f"| `{name}` | {_cell(helps.get(name) or '')} | {f'[{name}]({page})' if page else '-'} |")
    out += ["", f"`{COMMAND} --help` and `{COMMAND} <command> --help` print the same in the terminal.", ""]
    if ap.epilog:
        out += [_cell(ap.epilog), ""]
    for name, p in sub.choices.items():
        out += [f"## `{COMMAND} {name}`", "", _cell(p.description or ""), "", f"`{COMMAND} {name} [options]`", ""]
        out += _options(p) + [""]
    return "\n".join(out)


def main() -> int:
    text = build()
    if "--check" in sys.argv:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        if cur != text:
            print("out of date: docs/cli-reference.md - run python tools/gen_docs_reference.py")
            return 1
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("wrote", os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
