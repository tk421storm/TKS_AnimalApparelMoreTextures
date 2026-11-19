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
4. **Head boxes.** The warp needs one landmark per direction: the head (body armor maps the silhouette minus the
   head, helmets map head to head). Silhouette shape alone can't find it on chunky animals, so
   `python -I tools/landmarks.py [SHEET_DIR]` writes `tools/landmarks.json` from donors' helmet sprites ("sprite"),
   carries those over to the other animals by silhouette similarity ("guess"), and applies
   `tools/landmark_overrides.json` ("manual"). `python -I tools/landmark_editor.py` writes
   `Export/landmark_editor.html`, a local drag-a-box page that saves that overrides file.
5. **Warp.** `python -I tools/warp.py [SHEET_DIR] [group|all] [Target,...]` writes
   `Export/Warped/<Body|Head>/<Tier>/<Target>/<Target>_<rot>.png` (+ `m` masks) at the donor sprite's resolution in
   the target's framing. Each direction uses a piecewise-linear map anchored on the silhouette box and the head box
   (helmets: head box only); where only one of the two animals shows its head, that head is left out of the map. The
   result is clipped to the target silhouette (fur fringe smoothed, grown 2px) and the cut edge is redrawn in the
   donor's outline colour. SHEET_DIR gets `warp_<group>_<n>.png`: donor wearing the armor beside the result.
6. Write `Textures/Things/Pawn/Animal/Apparel/...` and a patch adding `defName<X>` tags. *(to do)*

## tools/

- `targets.json` / `targets.py`: which animals we generate for (see step 2).
- `select_donors.py`, `donors.json`, `donor_overrides.json`: donor picks (see step 3).
- `landmarks.py`, `landmarks.json`, `landmark_overrides.json`, `landmark_editor.py`: head boxes (see step 4).
- `warp.py`: the warp (see step 5).
- `export_sheet.py targets|donors OUT.png [rot] [group]`: review sheets of the export; `donors` draws existing armor
  over each donor's exported body.
- `contact_sheet.py OUT.png Horse,Alpaca,...`: existing armor drawn over vanilla art (LudeonPublicArtAssets).
- `warp_prototype.py OUT.png`: first warp test (whole-silhouette, column by column). Fine for near-identical body
  plans (Horse → Donkey, Deer); covers heads and humps when they differ (Dromedary, Husky), hence the head boxes.
