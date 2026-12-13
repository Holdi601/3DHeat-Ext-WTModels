# Changelog

## Unreleased

- Units: the airfield radars and barrage balloons of `gamedata/units/structures` (replays record them as units of
  their own; the folder's buildings and bunkers stay level scenery); a balloon is an air unit.
- Docs: a documentation site (https://holdi601.github.io/3DHeat-Ext-WTModels/) with a page per command and a
  command reference generated from the code (`tools/gen_docs_reference.py`, checked by the tests); each command's
  `--help` says what it does.

## 0.5.0

- First public release, with the standalone app of the other 3DHeat extractors: a window, `--check --json`,
  `status --json` and `extract content:models --progress-json` (the model pack as one content entry, built again when a
  game update changes it), updates from this repository's releases. Builds for Windows, Linux and macOS.
- Skins as material variants (`KHR_materials_variants`): the unit's own default look and up to three of its free
  skins the game picks by the map's climate; `levelEnv` in `model-pack.json` names the climates each level's
  vehicles wear.
- The camouflage blended as the game's shader does it (in linear colour, where the colour map's alpha says painted).
- The finest level's materials carry the game's normal map and a metallic-roughness map (with ambient occlusion
  where the game has it); the coarser levels carry their average as factors.

## 0.4.0

- Materials and textures: one primitive per material, base colours baked from the game's own textures with the
  default camouflage, alpha-tested parts as MASK, glass as BLEND, vertex colours on every level of detail.

## 0.3.0

- The game's own levels of detail (the finest one whole), every visual piece kept, damage-model parts with their
  armour, turret and gun joints, rotors, aircraft gear; hit part names (`hit-parts.json`).
