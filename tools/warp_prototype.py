"""Prototype: transfer a donor animal's armor sprite onto a target animal's silhouette.
Column-wise warp: target column x -> donor column (bbox-proportional), then within that column
map the target's [top,bottom] alpha span onto the donor's span. Result clipped to the target alpha."""
import sys, glob, io, struct
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ARM = r"F:/SteamLibrary/steamapps/workshop/content/294100/3513849448/Textures/Things/Pawn/Animal/Apparel"
ART = r"F:/SteamLibrary/steamapps/common/RimWorld/LudeonPublicArtAssets/RimWorldArtSource/Things/Pawn/Animal"
N = 256

def load(f):
    if f.endswith(".psd"): return Image.open(f).convert("RGBA")
    d = open(f, "rb").read(); i = 8; o = [d[:8]]
    while i < len(d):
        n, t = struct.unpack(">I4s", d[i:i+8])
        if t in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"): o.append(d[i:i+12+n])
        i += 12 + n
    return Image.open(io.BytesIO(b"".join(o))).convert("RGBA")

def body(folder, d):
    g = sorted(f for f in (glob.glob(f"{ART}/{folder}/*_{d}.png") + glob.glob(f"{ART}/{folder}/*_{d}.psd")) if "Dessicated" not in f and "Pack" not in f and "Female" not in f)
    return load(g[0]).resize((N, N), Image.LANCZOS)

def spans(a):
    """per-column (top, bottom) of alpha mask, or None"""
    out = []
    for x in range(a.shape[1]):
        ys = np.nonzero(a[:, x])[0]
        out.append((ys[0], ys[-1]) if len(ys) else None)
    return out

def transfer(donor_body, donor_armor, target_body):
    da = np.array(donor_body)[..., 3] > 128
    ta = np.array(target_body)[..., 3] > 128
    arm = np.array(donor_armor).astype(np.float32)
    dxs = np.nonzero(da.any(0))[0]; txs = np.nonzero(ta.any(0))[0]
    dsp, tsp = spans(da), spans(ta)
    out = np.zeros_like(arm)
    for x in range(txs[0], txs[-1] + 1):
        if tsp[x] is None: continue
        u = (x - txs[0]) / max(1, txs[-1] - txs[0])
        sx = int(round(dxs[0] + u * (dxs[-1] - dxs[0])))
        if dsp[sx] is None: continue
        (t0, t1), (d0, d1) = tsp[x], dsp[sx]
        ys = np.arange(N)
        sy = d0 + (ys - t0) * (d1 - d0) / max(1, t1 - t0)
        ok = (sy >= 0) & (sy < N - 1)
        out[ys[ok], x] = arm[np.round(sy[ok]).astype(int), sx]
    # clip to target silhouette (slightly dilated so the armor outline survives)
    clip = Image.fromarray((ta * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
    out[..., 3] *= np.array(clip) / 255.0
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))

def comp(b, a):
    c = b.copy(); c.alpha_composite(a); return c

jobs = [
    ("Horse", "Body/Plate/Horse/Horse", "Muffalo"),
    ("Horse", "Body/Plate/Horse/Horse", "Donkey"),
    ("Horse", "Body/Plate/Horse/Horse", "Deer"),
    ("Alpaca", "Body/Power/Alpaca/Alpaca", "Dromedary"),
    ("Wolf_Timber", "Body/Power/Wolf_Timber/Wolf_Timber", "Husky"),
]
dirs = ["east", "north", "south"]
C = 170
sheet = Image.new("RGBA", (C * 3 * len(dirs), C * len(jobs)), (90, 90, 90, 255))
dr = ImageDraw.Draw(sheet)
for r, (donor, armpath, target) in enumerate(jobs):
    for i, d in enumerate(dirs):
        db, ta = body(donor, d), body(target, d)
        da = load(f"{ARM}/{armpath}_{d}.png").resize((N, N), Image.LANCZOS)
        res = transfer(db, da, ta)
        x = i * 3 * C
        for j, im in enumerate([comp(db, da), res, comp(ta, res)]):
            sheet.alpha_composite(im.resize((C, C), Image.LANCZOS), (x + j * C, r * C))
        dr.text((x + 2, r * C + 2), f"{donor}->{target} {armpath.split('/')[1]} {d}", fill=(255, 255, 0, 255))
sheet.save(sys.argv[1])
