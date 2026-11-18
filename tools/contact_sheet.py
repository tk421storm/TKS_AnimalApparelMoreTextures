import sys, os, glob
from PIL import Image, ImageDraw, PngImagePlugin
PngImagePlugin.MAX_TEXT_CHUNK = 1 << 26
PngImagePlugin.MAX_TEXT_MEMORY = 1 << 28
import io, struct
def load(f):
    d = open(f, "rb").read(); i = 8; o = [d[:8]]
    while i < len(d):
        n, t = struct.unpack(">I4s", d[i:i+8])
        if t in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"): o.append(d[i:i+12+n])
        i += 12 + n
    return Image.open(io.BytesIO(b"".join(o))).convert("RGBA")
ARM = r"F:/SteamLibrary/steamapps/workshop/content/294100/3513849448/Textures/Things/Pawn/Animal/Apparel"
ART = r"F:/SteamLibrary/steamapps/common/RimWorld/LudeonPublicArtAssets/RimWorldArtSource/Things/Pawn/Animal"
out = sys.argv[1]
animals = sys.argv[2].split(",")
types = ["Body/Flak", "Body/Plate", "Body/Power", "Head/Plate"]
dirs = ["east", "north", "south"]
C = 160

def body(a, d):
    for pat in [f"{ART}/{a}/{a}_{d}.png", f"{ART}/{a}/{a}1_{d}.png", f"{ART}/{a}/*_{d}.png"]:
        g = sorted(f for f in glob.glob(pat) if "Dessicated" not in f and "Pack" not in f)
        if g: return load(g[0])
    return None

rows = []
for a in animals:
    for d in dirs:
        rows.append((a, d))
W = C * (1 + len(types) * 2)
sheet = Image.new("RGBA", (W, C * len(rows)), (90, 90, 90, 255))
dr = ImageDraw.Draw(sheet)
for r, (a, d) in enumerate(rows):
    b = body(a, d)
    if b: sheet.alpha_composite(b.resize((C, C)), (0, r * C))
    dr.text((2, r * C + 2), f"{a} {d}", fill=(255, 255, 0, 255))
    for i, t in enumerate(types):
        f = glob.glob(f"{ARM}/{t}/{a}/{a}_{d}.png")
        if not f: continue
        ar = load(f[0]).resize((C, C))
        x = C * (1 + i * 2)
        sheet.alpha_composite(ar, (x, r * C))
        if b:
            comp = b.resize((C, C)).copy(); comp.alpha_composite(ar)
            sheet.alpha_composite(comp, (x + C, r * C))
        dr.text((x + 2, r * C + 2), t, fill=(0, 255, 255, 255))
sheet.save(out)
print(sheet.size)
