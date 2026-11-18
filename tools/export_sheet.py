"""Review sheets for the in-game export (Export/manifest.json + Export/Bodies).

  python -I export_sheet.py targets OUT.png [east|north|south] [group]   grid of targets' first body graphic,
                                                                         optionally only one targets.json group
  python -I export_sheet.py donors  OUT.png [east|north|south]   each donor's existing armor sprites over its exported body
"""
import io, json, os, struct, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I
from targets import load_groups

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT = os.path.join(HERE, "..", "Export")
ARM = r"F:/SteamLibrary/steamapps/workshop/content/294100/3513849448/Textures/Things/Pawn/Animal/Apparel"
SLOTS = ["Body/Flak", "Body/Plate", "Body/Power", "Head/Flak", "Head/Plate", "Head/Power"]
C = 110


def load(f):
    """Some Basic Armor PNGs have ancillary chunks PIL rejects; keep only the critical chunks."""
    d = open(f, "rb").read(); i = 8; o = [d[:8]]
    while i < len(d):
        n, t = struct.unpack(">I4s", d[i:i + 8])
        if t in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"): o.append(d[i:i + 12 + n])
        i += 12 + n
    return Image.open(io.BytesIO(b"".join(o))).convert("RGBA")


def body(a, rot):
    g = a["graphics"][0]
    f = [x for x in g["files"] if x.endswith(f"_{rot}.png")][0]
    return Image.open(os.path.join(EXPORT, "Bodies", a["defName"], f)).convert("RGBA").resize((C, C), Image.LANCZOS)


def main():
    mode, out = sys.argv[1], sys.argv[2]
    rot = sys.argv[3] if len(sys.argv) > 3 else "east"
    group = sys.argv[4] if len(sys.argv) > 4 else None
    groups = load_groups()
    animals = [a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]]
    if mode == "targets":
        cells = [(a, [body(a, rot)]) for a in sorted(animals, key=lambda a: (a["mod"], -a["bodySize"])) if a["target"] and (group is None or groups.get(a["defName"]) == group)]
        cols = 16 if len(cells) > 64 else 8
    else:
        cells = []
        for a in (a for a in animals if a["donor"]):
            b = body(a, rot); imgs = [b]
            for s in SLOTS:
                p = os.path.join(ARM, s, a["defName"], f"{a['defName']}_{rot}.png")
                if os.path.isfile(p):
                    c = b.copy(); c.alpha_composite(load(p).resize((C, C), Image.LANCZOS)); imgs.append(c)
                else:
                    imgs.append(None)
            cells.append((a, imgs))
        cols = 2
    per = len(cells[0][1])
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * per * C, rows * C), (90, 90, 90, 255))
    dr = ImageDraw.Draw(sheet)
    for i, (a, imgs) in enumerate(cells):
        x0, y0 = (i % cols) * per * C, (i // cols) * C
        for j, im in enumerate(imgs):
            if im is not None: sheet.alpha_composite(im, (x0 + j * C, y0))
        dr.rectangle([x0, y0, x0 + per * C - 1, y0 + C - 1], outline=(60, 60, 60, 255))
        dr.text((x0 + 2, y0 + 1), f"{a['defName']} {a['bodySize']}", fill=(255, 255, 0, 255))
    sheet.save(out)
    print(out, sheet.size, len(cells), "animals")


if __name__ == "__main__":
    main()
