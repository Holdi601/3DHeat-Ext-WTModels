---
title: Terms and licence
nav_order: 9
---

# Terms and licence

## The game

War Thunder belongs to Gaijin Entertainment. 3DHeat War Thunder models is not
affiliated with or endorsed by Gaijin Entertainment. War Thunder and related
names and trademarks belong to their owners.

This tool ships nothing of the game and downloads nothing of it: no models, no
textures, no game code, no libraries. It reads the files of the copy **you**
installed, on your machine, outside the game. It changes nothing in the game,
does not run alongside it and talks to no game server.

The pack it writes stays on your machine, in your 3DHeat levels folder, for
your own replays. The repository's `.gitignore` keeps game files and packs out
of version control by file type.

## Oodle is found, not bundled

Some of the game's data is Oodle-compressed. The tool loads the Oodle library
your War Thunder install already has (or the file `HEAT3D_OODLE` points at); it
never carries one of its own.

## Licence and sources

MIT ([`LICENSE`](https://github.com/Holdi601/3DHeat-Ext-WTModels/blob/main/LICENSE)):
use it, change it, ship it, commercially or not. It builds on the War Thunder
reader [3DHeat-Ext-WarThunder](https://github.com/Holdi601/3DHeat-Ext-WarThunder)
(MIT) and needs numpy (BSD-3-Clause), scipy (BSD-3-Clause), zstandard
(BSD-3-Clause), Pillow (MIT-CMU) and fast-simplification (MIT); the tests need
pytest (MIT).
