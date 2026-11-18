# Animal Apparel: More Textures

Generates Basic Armor sprites (Flak, Plate, Power; body and head) for medium and large animals that don't have them,
by warping the hand-painted sprite of a similar "donor" animal onto the target animal's body.

The framework looks up sprites at `<wornGraphicPath>/<DefName>/<DefName>_{east,north,south}`
(`AnimalGear.Graphics.RenderHelpers.TryGetGraphicApparelForAnimal`) and draws them on the animal's body mesh, so a
sprite must use the same framing as the animal's body texture. Any mod's `Textures/` folder can supply them.

## Pipeline

1. **Export bodies (in game).** Build the exporter (`dotnet build AnimalApparelMoreTextures.csproj -c 1.6`), enable
   the mod, start the game in dev mode, then Debug actions → *Animal Apparel: More Textures* → *Export animal body
   textures*. Writes `Export/Bodies/<DefName>/<variant>_{east,north,south}.png` and `Export/manifest.json` for
   - targets: bodySize ≥ 0.85 and missing at least one armor sprite,
   - donors: animals with at least one armor sprite.
2. **Choose targets.** `tools/targets.json` puts every exported target in one group: `quadruped`, `insect`, `bird`
   (generated), `hard` (later, maybe by hand) or `skip`. `python -I tools/targets.py` reports exported targets that
   aren't listed yet (new mods) and listed names that weren't exported.
3. **Pick donors.** `python -I tools/select_donors.py [SHEET_DIR]` writes `tools/donors.json`: for each missing slot
   of each generated target, the donor animal of the same family (quadruped / insect / bird) whose silhouette is
   most alike, preferring similar body size and keeping body + helmet of a tier from one donor. Ranked candidates are
   kept for review; `tools/donor_overrides.json` (`{"Target": {"Body/Plate": "Horse", "Head/Flak": null}}`) replaces
   picks. SHEET_DIR gets review sheets: each target beside its donors wearing the armor.
4. Mark body parts (torso / head / tail / hump boxes per direction), with a review sheet. *(to do)*
5. Warp each part, clip to the target silhouette, redraw outlines. *(to do)*
6. Write `Textures/Things/Pawn/Animal/Apparel/...` and a patch adding `defName<X>` tags. *(to do)*

## tools/

- `targets.json` / `targets.py`: which animals we generate for (see step 2).
- `select_donors.py`, `donors.json`, `donor_overrides.json`: donor picks (see step 3).
- `export_sheet.py targets|donors OUT.png [rot] [group]`: review sheets of the export; `donors` draws existing armor
  over each donor's exported body.
- `contact_sheet.py OUT.png Horse,Alpaca,...`: existing armor drawn over vanilla art (LudeonPublicArtAssets).
- `warp_prototype.py OUT.png`: first warp test (whole-silhouette, column by column). Fine for near-identical body
  plans (Horse → Donkey, Deer); covers heads and humps when they differ (Dromedary, Husky), hence step 4.
