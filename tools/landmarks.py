"""Head boxes per animal and direction, the one landmark the warp needs (body armor maps the silhouette minus the
head, helmets map head to head).

  python -I landmarks.py [SHEET_DIR]

Writes tools/landmarks.json: {defName: {rot: {"box": [x0, y0, x1, y1] or null, "source": ...}}} with boxes as
fractions of the body texture canvas (the armor sprites share that framing at any resolution).

Sources, in order:
  - "sprite": animals with their own helmet sprites in that direction, the union of their helmets' bounding boxes
    (hand-painted, so these win over hand-drawn boxes);
  - "manual": tools/landmark_overrides.json, same shape as landmarks.json ({"box": null} = no head to place);
  - "guess":  everything else in donors.json, the head boxes of the 3 most similar animals with "sprite" boxes
    (same family), carried over relative to each silhouette's bounding box and averaged by similarity.
"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I
from export_sheet import load as load_armor, ARM
from select_donors import EXPORT, HERE, ROTS, family, body_image, shape, similarity

HEAD_SLOTS = ("Head/Flak", "Head/Plate", "Head/Power")


def bbox(alpha, w, h):
    ys, xs = np.nonzero(alpha)
    if len(xs) == 0:
        return None
    return [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]


def silhouette_box(a, rot):
    alpha = np.array(body_image(a, rot))[..., 3] > 128
    return bbox(alpha, alpha.shape[1], alpha.shape[0])


def sprite_head_box(a, rot):
    """Union of the animal's helmet sprites' bounding boxes, or None without helmets."""
    boxes = []
    for slot in HEAD_SLOTS:
        p = os.path.join(ARM, slot, a["defName"], f"{a['defName']}_{rot}.png")
        if os.path.isfile(p):
            alpha = np.array(load_armor(p))[..., 3] > 64
            b = bbox(alpha, alpha.shape[1], alpha.shape[0])
            if b: boxes.append(b)
    if not boxes:
        return None
    b = np.array(boxes)
    return [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 2].max()), float(b[:, 3].max())]


def to_relative(box, sil):
    sw, sh = sil[2] - sil[0], sil[3] - sil[1]
    return [(box[0] - sil[0]) / sw, (box[1] - sil[1]) / sh, (box[2] - sil[0]) / sw, (box[3] - sil[1]) / sh]


def from_relative(rel, sil):
    sw, sh = sil[2] - sil[0], sil[3] - sil[1]
    return [sil[0] + rel[0] * sw, sil[1] + rel[1] * sh, sil[0] + rel[2] * sw, sil[1] + rel[3] * sh]


def build():
    animals = {a["defName"]: a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]}
    donors_json = json.load(open(os.path.join(HERE, "donors.json")))
    op = os.path.join(HERE, "landmark_overrides.json")
    overrides = json.load(open(op)) if os.path.isfile(op) else {}

    # Every animal the warp touches: targets and the donors they use.
    needed = set(donors_json)
    for r in donors_json.values():
        needed |= {s["donor"] for s in r["slots"].values() if s["donor"]}

    result = {}
    sprite = {}  # name -> {rot: box} for directions with a helmet sprite
    refs = {}    # animals with sprite head boxes in all three directions: name -> {rot: relative box}
    for name, a in animals.items():
        boxes = {rot: sprite_head_box(a, rot) for rot in ROTS}
        if any(boxes.values()):
            sprite[name] = {rot: b for rot, b in boxes.items() if b}
        if all(boxes.values()):
            refs[name] = {rot: to_relative(boxes[rot], silhouette_box(a, rot)) for rot in ROTS}

    shapes = {n: shape(animals[n]) for n in refs}
    for name in sorted(needed):
        a = animals[name]
        s = shape(a)
        cands = sorted(((similarity(s, shapes[r], animals[r]["body"] == a["body"], a["bodySize"], animals[r]["bodySize"]), r)
                        for r in refs if r != name and family(animals[r]["body"]) == family(a["body"])), reverse=True)[:3]
        entry = {}
        for rot in ROTS:
            if not cands:
                entry[rot] = {"box": None, "source": "guess", "from": []}
                continue
            w = np.array([max(c[0], 0.01) for c in cands])
            rel = (np.array([refs[r][rot] for _, r in cands]) * w[:, None]).sum(0) / w.sum()
            entry[rot] = {"box": [round(float(v), 4) for v in from_relative(rel, silhouette_box(a, rot))],
                          "source": "guess", "from": [r for _, r in cands]}
        result[name] = entry

    for name, rots in overrides.items():
        for rot, o in rots.items():
            result.setdefault(name, {})[rot] = {"box": o["box"], "source": "manual"}
    for name in needed & set(sprite):
        for rot, b in sprite[name].items():
            result[name][rot] = {"box": b, "source": "sprite"}

    json.dump(result, open(os.path.join(HERE, "landmarks.json"), "w"), indent=1)
    return animals, donors_json, result


def sheets(animals, donors_json, result, out_dir, rows_per_page=40, C=128):
    """Targets only: body per direction with its head box (green = sprite/manual, orange = guess)."""
    names = sorted(donors_json, key=lambda n: (donors_json[n]["group"], n))
    for page in range(0, len(names), rows_per_page):
        chunk = names[page:page + rows_per_page]
        cols = 2
        per = len(ROTS)
        sheet = Image.new("RGBA", (cols * per * C, ((len(chunk) + 1) // cols) * C), (90, 90, 90, 255))
        dr = ImageDraw.Draw(sheet)
        for i, name in enumerate(chunk):
            x0, y0 = (i % cols) * per * C, (i // cols) * C
            for j, rot in enumerate(ROTS):
                x = x0 + j * C
                sheet.alpha_composite(body_image(animals[name], rot).resize((C, C), Image.LANCZOS), (x, y0))
                e = result[name][rot]
                if e["box"]:
                    b = e["box"]
                    col = (255, 160, 0, 255) if e["source"] == "guess" else (0, 255, 0, 255)
                    dr.rectangle([x + b[0] * C, y0 + b[1] * C, x + b[2] * C, y0 + b[3] * C], outline=col, width=2)
            dr.rectangle([x0, y0, x0 + per * C - 1, y0 + C - 1], outline=(60, 60, 60, 255))
            dr.text((x0 + 2, y0 + 1), name, fill=(255, 255, 0, 255))
        path = os.path.join(out_dir, f"landmarks_{page // rows_per_page + 1}.png")
        sheet.save(path)
        print(path)


def main():
    animals, donors_json, result = build()
    src = [e["source"] for r in result.values() for e in r.values()]
    print(f"{len(result)} animals: " + ", ".join(f"{s} {src.count(s)}" for s in ("sprite", "guess", "manual")) + " head boxes")
    if len(sys.argv) > 1:
        sheets(animals, donors_json, result, sys.argv[1])


if __name__ == "__main__":
    main()
