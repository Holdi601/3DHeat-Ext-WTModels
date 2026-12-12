---
title: Maintaining these docs
nav_order: 91
---

# Maintaining these docs

A checklist for each release, so the pages never fall behind the code.

1. **Regenerate the reference.** `python tools/gen_docs_reference.py` rewrites
   [Command reference](cli-reference.md) from the program's own command line
   (`cli.parser()`). `python tools/gen_docs_reference.py --check` exits 1 when
   the committed page is stale; `tests/test_docs.py` runs it with the tests.
   A new command needs its own page and a row in `PAGES` of the generator.
2. **List what changed.** `git log v<VERSION>..HEAD --oneline`, where
   `<VERSION>` is the last released version. Give every new feature, option and
   output field a place on a page, and a line in
   [`CHANGELOG.md`](https://github.com/Holdi601/3DHeat-Ext-WTModels/blob/main/CHANGELOG.md).
3. **Review.** Someone who did not write the pages reads the README and every
   changed page: as a beginner who has never used a terminal, and as an expert
   who checks every option against `--help`. Examples use made-up names and
   numbers only.
4. **Run the tests** (`pytest`).

## Translations

The site is English for now. `tools/docs_i18n.py` (shared with the other 3DHeat
tools) keeps translations in `docs/<lang>/` with the English page's hash, once
there are any: `python tools/docs_i18n.py hashes` after an English change,
`status` and `todo --lang <xx>` for what to translate, `finish --lang <xx>` to
stamp translated pages. Generated reference pages stay English. The header's
language menu and the home page's browser-language redirect come from
`docs/_includes/`.
