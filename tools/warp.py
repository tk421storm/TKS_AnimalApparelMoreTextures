"""Warp each chosen donor's armor sprite onto its target animal (step 5).

  python -I warp.py [SHEET_DIR] [group] [Target,Target,...]

Writes Export/Warped/<Body|Head>/<Tier>/<Target>/<Target>_<rot>.png (+ <Target>_<rot>m.png when the donor sprite has
a mask), at the donor sprite's resolution and in the target body texture's framing. SHEET_DIR gets review sheets
(warp_<group>_<n>.png): donor wearing the armor beside the target wearing the result.

How one sprite is made, per direction:
  - map: a separable piecewise-linear map from target canvas to donor canvas. Along x the knots are the silhouette's
    left edge, the head box's left and right edges and the silhouette's right edge (likewise along y), so the head box
    lands on the head box and the rest of the body stretches between head and silhouette edges. Helmets use the head
    box alone (extended linearly beyond it). Without a head box on either side, the silhouette box alone.
  - clip: keep only what falls on the target silhouette, grown by a couple of pixels (armor outlines sit just outside
    the body's own outline).
  - outline: where the clip cut through armor, the new edge is redrawn in the donor sprite's outline colour.
  A helmet whose target direction has no head box (head hidden) is written fully transparent.
"""
import json, os, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run with python -I
from export_sheet import load as load_armor, ARM
from select_donors import EXPORT, HERE, ROTS, body_image, SLOT_ORDER

OUT = os.path.join(EXPORT, "Warped")
GROW = 2 / 256      # clip margin as a fraction of the canvas
ALPHA = 128


def silhouette_box(alpha):
    ys, xs = np.nonzero(alpha)
    h, w = alpha.shape
    return [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]


def knots(lo, hi, head_lo, head_hi):
    """Monotonic knot list [lo, head_lo, head_hi, hi]; head edges outside (lo, hi) are dropped."""
    k = [lo]
    for v in (head_lo, head_hi):
        if v is not None and k[-1] + 1e-3 < v < hi - 1e-3:
            k.append(v)
    k.append(hi)
    return k


def without_head(rng, head_lo, head_hi, end=0.15, span=0.6):
    """Shrink a silhouette range [lo, hi] to leave out a head sitting at one of its ends."""
    lo, hi = rng
    n = hi - lo
    if (head_lo - lo) / n < end and (head_hi - lo) / n < span:
        return [head_hi, hi]
    if (hi - head_hi) / n < end and (hi - head_lo) / n < span:
        return [lo, head_lo]
    return rng


def piecewise(t, src, dst):
    """Piecewise-linear map of t through knots src -> dst, extended linearly past both ends."""
    out = np.interp(t, src, dst)
    lo = (dst[1] - dst[0]) / (src[1] - src[0])
    hi = (dst[-1] - dst[-2]) / (src[-1] - src[-2])
    out = np.where(t < src[0], dst[0] + (t - src[0]) * lo, out)
    return np.where(t > src[-1], dst[-1] + (t - src[-1]) * hi, out)


def axis_maps(t_sil, d_sil, t_head, d_head, helmet):
    """For x and y: (target knots, donor knots)."""
    maps = []
    for i in (0, 1):
        lo, hi = i, i + 2
        if helmet:
            maps.append(([t_head[lo], t_head[hi]], [d_head[lo], d_head[hi]]))
        elif bool(t_head) != bool(d_head):
            # Only one side shows its head here (e.g. hidden behind a bulky back): leave the visible head out.
            t_rng, d_rng = [t_sil[lo], t_sil[hi]], [d_sil[lo], d_sil[hi]]
            if t_head: t_rng = without_head(t_rng, t_head[lo], t_head[hi])
            else: d_rng = without_head(d_rng, d_head[lo], d_head[hi])
            maps.append((t_rng, d_rng))
        elif t_head and d_head:
            tk = knots(t_sil[lo], t_sil[hi], t_head[lo], t_head[hi])
            dk = knots(d_sil[lo], d_sil[hi], d_head[lo], d_head[hi])
            if len(tk) != len(dk):  # a head edge fell outside one silhouette only: keep the shared ones
                tk = knots(t_sil[lo], t_sil[hi], None, None)
                dk = knots(d_sil[lo], d_sil[hi], None, None)
            maps.append((tk, dk))
        else:
            maps.append(([t_sil[lo], t_sil[hi]], [d_sil[lo], d_sil[hi]]))
    return maps


def remap(img, maps, size):
    """Sample img (H x W x C float, premultiplied) at the donor coordinates of each target pixel."""
    h, w = img.shape[:2]
    u = (np.arange(size) + 0.5) / size
    sx = piecewise(u, *maps[0]) * w - 0.5
    sy = piecewise(u, *maps[1]) * h - 0.5
    mx, my = np.meshgrid(sx.astype(np.float32), sy.astype(np.float32))
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def premultiply(im):
    a = np.asarray(im, np.float32) / 255
    a[..., :3] *= a[..., 3:]
    return a


def unpremultiply(a):
    out = a.copy()
    al = out[..., 3:]
    out[..., :3] = np.where(al > 1e-4, out[..., :3] / np.maximum(al, 1e-4), 0)
    return Image.fromarray((out.clip(0, 1) * 255 + 0.5).astype(np.uint8))


def disk(r):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)


def outline_colour(arm):
    """Mean colour of the darkest pixels on the donor sprite's alpha edge."""
    a = arm[..., 3] > 0.5
    edge = a & ~cv2.erode(a.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    rgb = arm[..., :3][edge] / np.maximum(arm[..., 3:][edge], 1e-4)
    lum = rgb.mean(1)
    return rgb[lum <= np.percentile(lum, 30)].mean(0) if len(rgb) else np.zeros(3)


def warp_one(donor, target, slot, rot, landmarks):
    """(armor image, mask image or None) for one direction, or None if the donor sprite is missing."""
    d, t = donor["defName"], target["defName"]
    path = os.path.join(ARM, slot, d, f"{d}_{rot}.png")
    if not os.path.isfile(path):
        return None
    arm = premultiply(load_armor(path))
    size = arm.shape[0]
    mpath = path[:-4] + "m.png"
    mask = premultiply(load_armor(mpath)) if os.path.isfile(mpath) else None
    helmet = slot.startswith("Head/")
    t_head, d_head = landmarks[t][rot]["box"], landmarks[d][rot]["box"]
    blank = Image.new("RGBA", (size, size))
    if helmet and not (t_head and d_head):
        return blank, (blank if mask is not None else None)

    t_alpha = np.array(body_image(target, rot).resize((size, size), Image.LANCZOS))[..., 3] > ALPHA
    d_alpha = np.array(body_image(donor, rot))[..., 3] > ALPHA
    maps = axis_maps(silhouette_box(t_alpha), silhouette_box(d_alpha), t_head, d_head, helmet)

    warped = remap(arm, maps, size)
    # Clip: the target silhouette with fur fringes smoothed away, grown by a couple of pixels.
    grow = max(1, round(GROW * size))
    smooth = cv2.GaussianBlur(t_alpha.astype(np.float32), (0, 0), grow) > 0.5
    clip = cv2.dilate(smooth.astype(np.uint8), disk(grow)).astype(bool)
    out = warped * clip[..., None]

    # Redraw the outline where the clip cut through the armor.
    solid = warped[..., 3] > 0.5
    cut = solid & ~clip
    kept = out[..., 3] > 0.5
    near_cut = cv2.dilate(cut.astype(np.uint8), disk(grow)).astype(bool)
    edge = kept & near_cut
    out[edge, :3] = outline_colour(arm)
    out[edge, 3] = 1.0

    mask_img = None
    if mask is not None:
        mw = remap(mask, maps, size) * clip[..., None]
        mask_img = unpremultiply(mw)
    return unpremultiply(out), mask_img


def run(group=None, only=None):
    animals = {a["defName"]: a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]}
    donors_json = json.load(open(os.path.join(HERE, "donors.json")))
    landmarks = json.load(open(os.path.join(HERE, "landmarks.json")))
    made = []
    for name, r in sorted(donors_json.items(), key=lambda t: (t[1]["group"], t[0])):
        if (group and r["group"] != group) or (only and name not in only):
            continue
        for slot, s in r["slots"].items():
            if not s["donor"]:
                continue
            folder = os.path.join(OUT, slot, name)
            os.makedirs(folder, exist_ok=True)
            for rot in ROTS:
                res = warp_one(animals[s["donor"]], animals[name], slot, rot, landmarks)
                if res is None:
                    continue
                img, mask = res
                img.save(os.path.join(folder, f"{name}_{rot}.png"))
                if mask is not None:
                    mask.save(os.path.join(folder, f"{name}_{rot}m.png"))
            made.append((name, slot, s["donor"], r["group"]))
    return animals, made


def sheets(animals, made, out_dir, rows_per_page=24, C=112):
    """Per generated sprite: donor wearing its armor, then the target wearing the result, for each direction."""
    by_group = {}
    for m in made:
        by_group.setdefault(m[3], []).append(m)
    for group, rows in by_group.items():
        for page in range(0, len(rows), rows_per_page):
            chunk = rows[page:page + rows_per_page]
            sheet = Image.new("RGBA", (2 * len(ROTS) * C, len(chunk) * C), (90, 90, 90, 255))
            dr = ImageDraw.Draw(sheet)
            for i, (name, slot, donor, _) in enumerate(chunk):
                y = i * C
                for j, rot in enumerate(ROTS):
                    x = 2 * j * C
                    dp = os.path.join(ARM, slot, donor, f"{donor}_{rot}.png")
                    tp = os.path.join(OUT, slot, name, f"{name}_{rot}.png")
                    for k, (a, p) in enumerate(((animals[donor], dp), (animals[name], tp))):
                        img = body_image(a, rot).resize((C, C), Image.LANCZOS)
                        if os.path.isfile(p):
                            img.alpha_composite((load_armor(p) if k == 0 else Image.open(p).convert("RGBA")).resize((C, C), Image.LANCZOS))
                        sheet.alpha_composite(img, (x + k * C, y))
                dr.text((2, y + 1), f"{name} {slot} <- {donor}", fill=(255, 255, 0, 255))
                dr.line([(0, y), (sheet.width, y)], fill=(60, 60, 60, 255))
            path = os.path.join(out_dir, f"warp_{group}_{page // rows_per_page + 1}.png")
            sheet.save(path)
            print(path)


def main():
    sheet_dir = sys.argv[1] if len(sys.argv) > 1 else None
    group = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "all" else None
    only = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
    animals, made = run(group, only)
    print(f"{len(made)} sprites ({len(set(m[0] for m in made))} targets) -> {os.path.abspath(OUT)}")
    if sheet_dir:
        sheets(animals, made, sheet_dir)


if __name__ == "__main__":
    main()
