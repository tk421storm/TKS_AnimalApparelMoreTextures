using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using LudeonTK;
using RimWorld;
using UnityEngine;
using Verse;

namespace AnimalApparelMoreTextures
{
    /// <summary>
    /// Dev-mode exporter: writes each animal's adult body texture (east/north/south) to PNG, plus a manifest describing
    /// which Basic Armor sprites the animal already has. The Python tools in tools/ read this output to generate the
    /// missing armor sprites.
    ///
    /// Exports two groups:
    ///  - targets: animals with bodySize >= MinTargetBodySize that are missing at least one armor sprite;
    ///  - donors: animals that already have at least one armor sprite (their body is needed to warp that armor).
    /// </summary>
    public static class TextureExporter
    {
        const string Category = "Animal Apparel: More Textures";
        const string PackageId = "tk421storm.animalapparelmoretextures";
        const float MinTargetBodySize = 0.85f;

        // The Basic Armor defs; the cataphract pair only exists with Royalty, so missing defs are skipped.
        static readonly (string defName, string slot)[] ArmorDefs =
        {
            ("Apparel_FlakJacket_Animal", "Body/Flak"),
            ("Apparel_PlateArmor_Animal", "Body/Plate"),
            ("Apparel_ArmorCataphract_Animal", "Body/Power"),
            ("Apparel_AdvancedHelmet_Animal", "Head/Flak"),
            ("Apparel_SimpleHelmet_Animal", "Head/Plate"),
            ("Apparel_ArmorHelmetCataphract_Animal", "Head/Power"),
        };

        // West is drawn as the mirrored east sprite, so it is not exported. Names match the texture file suffixes.
        static readonly (Rot4 rot, string name)[] Rotations = { (Rot4.East, "east"), (Rot4.North, "north"), (Rot4.South, "south") };

        [DebugAction(Category, "Export animal body textures", allowedGameStates = AllowedGameStates.Invalid)]
        static void ExportBodyTextures()
        {
            ModContentPack mod = LoadedModManager.RunningModsListForReading.FirstOrDefault(m => m.PackageId == PackageId);
            if (mod == null)
            {
                Log.Error($"[{Category}] could not find own mod folder ({PackageId})");
                return;
            }
            string exportDir = Path.Combine(mod.RootDir, "Export");
            string bodiesDir = Path.Combine(exportDir, "Bodies");
            Directory.CreateDirectory(bodiesDir);

            var armor = ArmorDefs
                .Select(a => (def: DefDatabase<ThingDef>.GetNamedSilentFail(a.defName), a.slot))
                .Where(a => a.def?.apparel?.wornGraphicPath != null)
                .ToList();

            var json = new StringBuilder();
            json.Append("{\n \"gameVersion\": ").Append(Str(VersionControl.CurrentVersionStringWithRev))
                .Append(",\n \"minTargetBodySize\": ").Append(Num(MinTargetBodySize))
                .Append(",\n \"animals\": [");
            int targets = 0, donors = 0, files = 0, failures = 0;
            bool first = true;

            // Corpse defs carry the race's RaceProperties too, so keep pawn defs only.
            foreach (ThingDef race in DefDatabase<ThingDef>.AllDefsListForReading.Where(d => d.category == ThingCategory.Pawn && d.race != null && d.race.Animal))
            {
                try
                {
                    // Same path the framework looks up (RenderHelpers.TryGetGraphicApparelForAnimal).
                    string name = race.defName.CapitalizeFirst();
                    // Sprites this mod generated don't count: they would hide every target after the first install.
                    var slots = armor.Select(a =>
                    {
                        string spritePath = $"{a.def.apparel.wornGraphicPath}/{name}/{name}_east";
                        bool ours = File.Exists(Path.Combine(mod.RootDir, "Textures", spritePath + ".png"));
                        bool found = ContentFinder<Texture2D>.Get(spritePath, reportFailure: false) != null;
                        return (a.slot, hasSprite: found && !ours,
                            hasTag: a.def.apparel.tags?.Contains("defName" + race.defName) ?? false);
                    }).ToList();

                    bool isDonor = slots.Any(s => s.hasSprite);
                    bool isTarget = race.race.baseBodySize >= MinTargetBodySize && slots.Any(s => !s.hasSprite);
                    if (!isDonor && !isTarget)
                        continue;

                    var graphics = new List<string>();
                    foreach (var (kind, sex, data) in AdultGraphics(race))
                    {
                        Graphic graphic = data.Graphic;
                        string variant = Path.GetFileName(data.texPath);
                        string dir = Path.Combine(bodiesDir, race.defName);
                        Directory.CreateDirectory(dir);
                        var written = new List<string>();
                        int width = 0, height = 0;
                        foreach (var (rot, rotName) in Rotations)
                        {
                            Texture tex = graphic.MatAt(rot)?.mainTexture;
                            if (tex == null)
                                continue;
                            string file = $"{variant}_{rotName}.png";
                            SavePng(tex, Path.Combine(dir, file));
                            written.Add(Str(file));
                            width = tex.width;
                            height = tex.height;
                            files++;
                        }
                        // Caravan pack, drawn over the body of pack animals (PawnRenderNode_AnimalPack): a reference for
                        // where body armor sits on the back.
                        var packWritten = new List<string>();
                        string packPath = data.texPath + "Pack";
                        if (race.race.packAnimal && ContentFinder<Texture2D>.Get(packPath + "_east", reportFailure: false) != null)
                        {
                            Graphic pack = GraphicDatabase.Get<Graphic_Multi>(packPath, ShaderDatabase.Cutout, data.drawSize, Color.white);
                            foreach (var (rot, rotName) in Rotations)
                            {
                                Texture tex = pack.MatAt(rot)?.mainTexture;
                                if (tex == null)
                                    continue;
                                string file = $"{variant}Pack_{rotName}.png";
                                SavePng(tex, Path.Combine(dir, file));
                                packWritten.Add(Str(file));
                                files++;
                            }
                        }
                        graphics.Add($"{{\"kind\": {Str(kind.defName)}, \"sex\": {Str(sex)}, \"texPath\": {Str(data.texPath)}, " +
                            $"\"graphicClass\": {Str(data.graphicClass?.Name)}, \"drawSize\": [{Num(data.drawSize.x)}, {Num(data.drawSize.y)}], " +
                            $"\"size\": [{width}, {height}], \"files\": [{string.Join(", ", written)}], " +
                            $"\"pack\": [{string.Join(", ", packWritten)}]}}");
                    }

                    if (isTarget) targets++;
                    if (isDonor) donors++;
                    json.Append(first ? "\n  " : ",\n  ");
                    first = false;
                    json.Append($"{{\"defName\": {Str(race.defName)}, \"mod\": {Str(race.modContentPack?.PackageIdPlayerFacing)}, " +
                        $"\"bodySize\": {Num(race.race.baseBodySize)}, \"body\": {Str(race.race.body?.defName)}, " +
                        $"\"target\": {Bool(isTarget)}, \"donor\": {Bool(isDonor)},\n   \"slots\": {{" +
                        string.Join(", ", slots.Select(s => $"{Str(s.slot)}: {{\"sprite\": {Bool(s.hasSprite)}, \"tag\": {Bool(s.hasTag)}}}")) +
                        "},\n   \"graphics\": [\n    " + string.Join(",\n    ", graphics) + "]}");
                }
                catch (Exception e)
                {
                    failures++;
                    Log.Warning($"[{Category}] export failed for {race.defName}: {e}");
                }
            }
            json.Append("\n ]\n}\n");
            File.WriteAllText(Path.Combine(exportDir, "manifest.json"), json.ToString());

            string summary = $"[{Category}] exported {files} textures for {targets} target and {donors} donor animals " +
                $"({failures} failed) to {exportDir}";
            if (failures > 0) Log.Warning(summary); else Log.Message(summary);
        }

        /// <summary>
        /// Distinct adult body graphics for a race over all its pawn kinds: the last life stage's body graphic and,
        /// when set, its female graphic (e.g. Bull / Cow, ElkMale / ElkFemale).
        /// </summary>
        static IEnumerable<(PawnKindDef kind, string sex, GraphicData data)> AdultGraphics(ThingDef race)
        {
            var seen = new HashSet<string>();
            foreach (PawnKindDef kind in DefDatabase<PawnKindDef>.AllDefsListForReading.Where(k => k.race == race && k.lifeStages != null))
            {
                PawnKindLifeStage adult = kind.lifeStages.LastOrDefault(s => s.bodyGraphicData != null);
                if (adult == null)
                    continue;
                if (seen.Add(adult.bodyGraphicData.texPath))
                    yield return (kind, adult.femaleGraphicData != null ? "male" : "any", adult.bodyGraphicData);
                if (adult.femaleGraphicData != null && seen.Add(adult.femaleGraphicData.texPath))
                    yield return (kind, "female", adult.femaleGraphicData);
            }
        }

        /// <summary>
        /// Game textures are usually not CPU-readable (compressed, no readable copy), so copy through a render texture.
        /// </summary>
        static void SavePng(Texture tex, string path)
        {
            RenderTexture previous = RenderTexture.active;
            RenderTexture rt = RenderTexture.GetTemporary(tex.width, tex.height, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.Default);
            var copy = new Texture2D(tex.width, tex.height, TextureFormat.RGBA32, false);
            try
            {
                Graphics.Blit(tex, rt);
                RenderTexture.active = rt;
                copy.ReadPixels(new Rect(0, 0, tex.width, tex.height), 0, 0);
                copy.Apply();
                File.WriteAllBytes(path, copy.EncodeToPNG());
            }
            finally
            {
                RenderTexture.active = previous;
                RenderTexture.ReleaseTemporary(rt);
                UnityEngine.Object.Destroy(copy);
            }
        }

        static string Str(string s) => s == null ? "null" :
            "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
        static string Num(float f) => f.ToString("0.###", CultureInfo.InvariantCulture);
        static string Bool(bool b) => b ? "true" : "false";
    }
}
