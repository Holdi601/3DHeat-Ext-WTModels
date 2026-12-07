# heat3d-wt-models (local only)

Builds the local War Thunder model pack for the 3DHeat viewer from your own install. Local only: not a
repository, not published; the pack stays on this machine.

## One command

    pip install -e exporters/ext/wt-models          # once (needs exporters/ext/warthunder-replay beside it)
    heat3d-wt-models check                           # what is found, what is missing
    heat3d-wt-models build                           # every unit: ground, then air, then ships
    heat3d-wt-models catalog                         # <levels>/warthunder/catalog.json: every unit, class, nation, rank, BR
    heat3d-wt-models report                          # units with floating pieces or over budget
    heat3d-wt-models hitparts                        # hit-parts.json alone (build writes it too)
    heat3d-wt-models dmparts                         # a built pack's plates put on the part they move with (0.2.3; no rebuild)

It finds the game (Steam libraries, `HEAT3D_WT_GAME`, or `--game`) and an Oodle library (the game's own,
another game's, or `HEAT3D_OODLE`), and writes to `<HEAT3D_LEVELS>/model-packs/warthunder` (or `--out`).
Anything missing is named and the run stops. Units already built for the same game build are skipped, so a
run after a game update redoes only what changed; `--force` redoes everything.

Options: `--rank <3dheat-index.jsonl.gz> [--all]` (most-played units first, from a converted-replay index),
`--units a,b`, `--domains ground,air,sea`, `--limit N`, `--jobs N` (models built at once), `--no-textures`.
The first textured build indexes the install's texture packs (about 90 s) into `<pack>/.cache/`.

## What it writes

- `<unit>.glb` per unit (units with the same model and armour share one file): `lod0..2` = the game's own levels of
  detail as the game draws them by distance - `lod0` the finest level WHOLE (every visual piece: add-on armour,
  radars, fire directors, a ship's catapult aircraft, antennas and rigging as `aerial`), `lod1` the game's next level,
  `lod2` its first level with at least 600 triangles; only a model without such a level gets one simplified. Left out
  (0.3.0): damaged-state copies (`_dmg`), effect emitters (fire, flames, a propeller's blur meshes), the water-cull
  helper, crew figures, and an aircraft's loadout stores and pylons (the game shows them only with a loadout); a
  skinned piece standing clear of the model (its bind pose) is left out too. A static part over 65,000 vertices is
  split (`hull`, `hull.2`, ...: the viewer packs a part in 16 bits). Parts: `hull`, `aerial`, `gear` (a ground unit's
  running gear; an aircraft's `gear.N` per leg with `retract` and `pivot` - the model's rest pose has it stowed),
  `turret` (yaw), `gun` (pitch, on the turret); a ship's `turret.N` / `gun.N` (each turned weapon, `rest` its built
  yaw); an aircraft's `rotor.N` (`pivot`, `axis`, `diameter`); and `dm` with every damage-model part, in the model's
  frame, and its armour in `extras` (`part`: the model part it moves with, from `<model>_dm_skeleton`; `mm`, `class`,
  `group`, `through`, `hp`; aircraft: the thickness their group's name gives, armor8_5 = 8.5 mm). Positions (the viewer makes its own normals) and,
  since 0.4.0, the unit's look: one primitive per material with TEXCOORD_0 and COLOR_0 (the material's colour,
  sRGB-encoded bytes, on every primitive and level of detail), the materials (base colour image, alpha-tested parts
  as MASK, glass as BLEND, two-sided where the game draws both sides, `extras.kind` paint/glass/track/decal/light)
  and the images (JPEG, PNG where alpha cuts; at most 1024 px and about 3 MB a unit, shared by the three levels).
  The images are baked from the game's own textures (`dynModelDesc.bin` names each material's shader and textures;
  the packs in content and content.hq hold them): the colour map, with a painted vehicle's or ship's camouflage laid
  on its painted area through the camouflage's own texture coordinates, blended as the game's shader does it (since
  0.5.0: in linear colour, the paint's colour where the colour map's alpha says painted, a little darker where the
  paint thins; before, an approximation). Helper and effect shaders (blur discs, damage overlays, water cut) are
  left out; detail maps are not used. `--no-textures` builds geometry only, as before.
- Since 0.5.0 (index and file `materials: 2`): the finest level's materials carry the game's normal map
  (`normalTexture`, glTF convention: the game's DirectX green flipped, z rebuilt from its two channels) and a
  `metallicRoughnessTexture` (R the game's ambient occlusion, also `occlusionTexture`, else 255; G roughness =
  1 - the game's smoothness; B metalness; on paint the paint's smoothness and no metal, as the game's shader), at
  most 512 px and about 2 MB a unit; the coarser levels carry the map's average as `roughnessFactor` /
  `metallicFactor` only.
- Skins (0.5.0): the unit's own default look (`default_skin` in its unit file: a variant's colours or markings on a
  shared model; units that share a model but not a look get their own file) and up to three of its free skins the
  game picks by the map's climate, as `KHR_materials_variants` (a reader without the extension draws the default):
  variant 0 `default` (`extras.default: true`), then one skin per climate (winter, desert, forest, urban) with
  `extras` {`label` (the game's English name), `env` (`envs` when it has several), `source: "location"`}. Only skins
  that come with the unit or are earned in play (not bought with gold, not event skins) and whose camouflage the game
  tags with a climate in `config/skinsLocations.blk` (the game never picks an untagged skin by location); aircraft
  liveries are mostly not in the install (downloaded skins), so aircraft and ships usually have the default only.
  The index entry repeats them as `variants: [{name, label, env, default?, source}]`.
- `levelEnv` in `model-pack.json`: level name -> the climates its vehicles wear (`technicsSkins.groundSkin` of
  `levels/<level>.blk`, in the game's order, e.g. `["winter", "default"]`). The game's choice: the skin whose
  climates share most with that list; a list with no skin climate (`sand`, `snow`, `jungle`, `default` alone)
  keeps the default.
- `hit-parts.json`: the part names War Thunder replays number hits by (`hitparts.py`). Figure frame: x forward, y up, z right, metres,
  about the unit's own origin.
- `model-pack.json`: unit id -> file, kind, domain, type, size, parts, triangles per LOD, damage-model part
  counts, armour range, turret limits.

Point the viewer at it with `"modelPack": "<pack>/model-pack.json"` in `tools/local-data.json`.

Reads files only; never touches the game process. Encrypted content without a published key is skipped.
