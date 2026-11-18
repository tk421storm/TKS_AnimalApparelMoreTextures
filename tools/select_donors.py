"""Pick a donor animal for every missing armor slot of every generated target (tools/targets.json).

  python -I select_donors.py [SHEET_DIR]

Writes tools/donors.json; with SHEET_DIR also writes review sheets (donors_<group>_<n>.png) there.

How a donor is chosen for a target and an armor tier (Flak, Plate, Power):
  - candidates are exported animals of the same family (quadruped / insect / bird, from the body def) that have the
    tier's sprite;
  - score = how alike the two silhouettes are over east, north and south: 0.7 * IoU of the masks after scaling each to
    its own bounding box, + 0.3 * similarity of the bounding-box aspect ratios; + 0.05 for the same body def;
    - 0.05 per doubling of body size between them (outline alone picked a Squirrel for the Hippo: small donors are
    drawn with less detail and in a different style);
  - the body piece takes the best candidate; the helmet takes the body piece's donor when it has that helmet (so both
    pieces match in style), otherwise the best helmet candidate.
tools/donor_overrides.json replaces picks: {"Target": {"Body/Plate": "Horse", "Head/Flak": null}} (null = don't generate).
"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I
from targets import load_targets
from export_sheet import load as load_armor, ARM

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT = os.path.join(HERE, "..", "Export")
ROTS = ("east", "north", "south")
TIERS = ("Flak", "Plate", "Power")
MASK = 48


def family(body):
    if not body: return None
    if body.startswith("Quadruped"): return "quadruped"
    if body.startswith("BeetleLike") or body in ("AA_Arachnid", "VFEI2_ClawedInsectoid"): return "insect"
    if body == "Bird": return "bird"
    return None


def body_image(a, rot):
    g = a["graphics"][0]
    f = [x for x in g["files"] if x.endswith(f"_{rot}.png")][0]
    return Image.open(os.path.join(EXPORT, "Bodies", a["defName"], f)).convert("RGBA")


def shape(a):
    """Per rotation: (mask scaled to its bounding box, bbox aspect ratio)."""
    out = []
    for rot in ROTS:
        alpha = np.array(body_image(a, rot))[..., 3] > 128
        ys, xs = np.nonzero(alpha)
        crop = alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        m = np.array(Image.fromarray(crop.astype(np.uint8) * 255).resize((MASK, MASK), Image.BILINEAR)) > 127
        out.append((m, crop.shape[1] / crop.shape[0]))
    return out


def similarity(sa, sb, same_body, size_a, size_b):
    s = 0.0
    for (ma, ra), (mb, rb) in zip(sa, sb):
        iou = (ma & mb).sum() / max(1, (ma | mb).sum())
        s += 0.7 * iou + 0.3 * min(ra, rb) / max(ra, rb)
    size_penalty = 0.05 * abs(np.log2(size_a / size_b))
    return round(s / len(sa) + (0.05 if same_body else 0.0) - size_penalty, 3)


def select():
    animals = {a["defName"]: a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]}
    targets = load_targets()
    op = os.path.join(HERE, "donor_overrides.json")
    overrides = json.load(open(op)) if os.path.isfile(op) else {}
    donors = [a for a in animals.values() if a["donor"] and family(a["body"])]
    shapes = {a["defName"]: shape(a) for a in donors}
    result = {}
    for name, group in sorted(targets.items(), key=lambda t: (t[1], t[0])):
        t = animals.get(name)
        if t is None:
            continue
        ts = shape(t)
        slots = {}
        for tier in TIERS:
            body_slot, head_slot = f"Body/{tier}", f"Head/{tier}"
            if t["slots"][body_slot]["sprite"] and t["slots"][head_slot]["sprite"]:
                continue

            def ranked(slot):
                c = [(d["defName"], similarity(ts, shapes[d["defName"]], d["body"] == t["body"], t["bodySize"], d["bodySize"]))
                     for d in donors if family(d["body"]) == group and d["slots"][slot]["sprite"] and d["defName"] != name]
                return sorted(c, key=lambda x: -x[1])

            body_pick = None
            if not t["slots"][body_slot]["sprite"]:
                c = ranked(body_slot)
                body_pick = c[0][0] if c else None
                slots[body_slot] = {"donor": body_pick, "score": c[0][1] if c else None, "candidates": c[:4]}
            if not t["slots"][head_slot]["sprite"]:
                c = ranked(head_slot)
                pick = next((x for x in c if x[0] == body_pick), c[0] if c else None)
                slots[head_slot] = {"donor": pick[0] if pick else None, "score": pick[1] if pick else None, "candidates": c[:4]}
        for slot, donor in overrides.get(name, {}).items():
            if slot in slots:
                slots[slot]["donor"] = donor
                slots[slot]["override"] = True
        result[name] = {"group": group, "slots": slots}
    json.dump(result, open(os.path.join(HERE, "donors.json"), "w"), indent=1)
    return animals, result


SLOT_ORDER = [f"{p}/{t}" for t in TIERS for p in ("Body", "Head")]


def sheets(animals, result, out_dir, rows_per_page=30, C=96):
    """One row per target: its body, then for each slot the chosen donor wearing that armor (east)."""
    by_group = {}
    for name, r in result.items():
        by_group.setdefault(r["group"], []).append(name)
    for group, names in by_group.items():
        for page in range(0, len(names), rows_per_page):
            chunk = names[page:page + rows_per_page]
            sheet = Image.new("RGBA", ((1 + len(SLOT_ORDER)) * C, len(chunk) * C + 14), (90, 90, 90, 255))
            dr = ImageDraw.Draw(sheet)
            for j, slot in enumerate(SLOT_ORDER):
                dr.text(((1 + j) * C + 2, 1), slot, fill=(0, 255, 255, 255))
            for i, name in enumerate(chunk):
                y = 14 + i * C
                sheet.alpha_composite(body_image(animals[name], "east").resize((C, C), Image.LANCZOS), (0, y))
                dr.text((2, y + 1), name, fill=(255, 255, 0, 255))
                for j, slot in enumerate(SLOT_ORDER):
                    x = (1 + j) * C
                    s = result[name]["slots"].get(slot)
                    if s is None:
                        dr.text((x + 2, y + C // 2), "has sprite", fill=(150, 150, 150, 255))
                        continue
                    if s["donor"] is None:
                        dr.text((x + 2, y + C // 2), "NO DONOR", fill=(255, 80, 80, 255))
                        continue
                    d = s["donor"]
                    img = body_image(animals[d], "east").resize((C, C), Image.LANCZOS)
                    img.alpha_composite(load_armor(os.path.join(ARM, slot, d, f"{d}_east.png")).resize((C, C), Image.LANCZOS))
                    sheet.alpha_composite(img, (x, y))
                    dr.text((x + 2, y + 1), f"{d} {s['score']}", fill=(255, 255, 255, 255))
                dr.line([(0, y), (sheet.width, y)], fill=(60, 60, 60, 255))
            path = os.path.join(out_dir, f"donors_{group}_{page // rows_per_page + 1}.png")
            sheet.save(path)
            print(path)


def main():
    animals, result = select()
    slots = [s for r in result.values() for s in r["slots"].values()]
    print(f"{len(result)} targets, {len(slots)} slots to generate, {sum(s['donor'] is None for s in slots)} without a donor")
    if len(sys.argv) > 1:
        sheets(animals, result, sys.argv[1])


if __name__ == "__main__":
    main()
