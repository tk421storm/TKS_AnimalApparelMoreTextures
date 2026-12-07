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
    Reference sprites both animals have (tools/references.py: another armor tier, the caravan pack, riding gear) are
    anchors too, ahead of the head box; a helmet with a shared helmet tier maps that helmet's box instead.
  - clip: keep only what falls on the target silhouette, grown by a couple of pixels (armor outlines sit just outside
    the body's own outline).
    A new Flak piece also stays within the target's own Plate/Power pieces (references.own_bound).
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
import references
import eyes

OUT = os.path.join(EXPORT, "Warped")
GROW = 2 / 256      # clip margin as a fraction of the canvas
BOUND = 6 / 256     # margin around the target's own armor when it bounds a new piece
ALPHA = 128
# tools/back_overrides.json: {"Target": {"Body/Flak": ["east"]}} = pieces anchored top to bottom on the torso bands
# (see axis_maps). General rules for this (head boxes, body without head) were tried and hurt long-necked animals, so
# it's per target.
_bp = os.path.join(HERE, "back_overrides.json")
BACK_OVERRIDES = json.load(open(_bp)) if os.path.isfile(_bp) else {}


def silhouette_box(alpha):
    ys, xs = np.nonzero(alpha)
    h, w = alpha.shape
    return [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]


def without_head(rng, head_lo, head_hi, end=0.15, span=0.6):
    """Shrink a silhouette range [lo, hi] to leave out a head sitting at one of its ends."""
    lo, hi = rng
    n = hi - lo
    if (head_lo - lo) / n < end and (head_hi - lo) / n < span:
        return [head_hi, hi]
    if (hi - head_hi) / n < end and (hi - head_lo) / n < span:
        return [lo, head_lo]
    return rng


def head_at_end(rng, head_lo, head_hi, end=0.15, span=0.7):
    """Does the head mark off one end of the silhouette along this axis? (A side view's head spans most of the
    height: its top and bottom say nothing about where the back and belly are.)"""
    lo, hi = rng
    n = hi - lo
    if (head_hi - head_lo) / n > span:
        return False
    return (head_lo - lo) / n < end or (hi - head_hi) / n < end


def torso_band(alpha, wide=0.6):
    """Side view: the top and bottom (fractions) of the rows where the silhouette is at least `wide` of its widest
    row - the torso, without ears, horns, a raised tail or the lower legs."""
    widths = alpha.sum(1)
    rows = np.nonzero(widths >= wide * widths.max())[0]
    return [rows.min() / alpha.shape[0], (rows.max() + 1) / alpha.shape[0]]


def piecewise(t, src, dst):
    """Piecewise-linear map of t through knots src -> dst, extended linearly past both ends."""
    out = np.interp(t, src, dst)
    lo = (dst[1] - dst[0]) / (src[1] - src[0])
    hi = (dst[-1] - dst[-2]) / (src[-1] - src[-2])
    out = np.where(t < src[0], dst[0] + (t - src[0]) * lo, out)
    return np.where(t > src[-1], dst[-1] + (t - src[-1]) * hi, out)


def anchor_knots(pairs, eps=1e-3):
    """Knots from (target, donor) edge pairs given best first: a pair is kept only if it keeps both knot lists
    strictly increasing together with the pairs already kept."""
    kept = []
    for t, d in pairs:
        if all((t - kt) * (d - kd) > 0 and abs(t - kt) > eps and abs(d - kd) > eps for kt, kd in kept):
            kept.append((t, d))
    kept.sort()
    return [k[0] for k in kept], [k[1] for k in kept]


def axis_maps(t_sil, d_sil, t_head, d_head, helmet, t_ref=None, d_ref=None, torso=None):
    """For x and y: (target knots, donor knots). Anchors, best first: the shared reference sprite's box, the head
    box (only along an axis where it marks off one end of both bodies), the silhouette box. torso: (target band,
    donor band) top to bottom, for the pieces listed in tools/back_overrides.json."""
    maps = []
    for i in (0, 1):
        lo, hi = i, i + 2
        if helmet:
            # Another helmet tier both animals have says best where this one goes; else head box to head box.
            t_box, d_box = (t_ref, d_ref) if t_ref and d_ref else (t_head, d_head)
            maps.append(([t_box[lo], t_box[hi]], [d_box[lo], d_box[hi]]))
            continue
        t_rng, d_rng = [t_sil[lo], t_sil[hi]], [d_sil[lo], d_sil[hi]]
        if bool(t_head) != bool(d_head):
            # Only one side shows its head here (e.g. hidden behind a bulky back): leave the visible head out.
            if t_head: t_rng = without_head(t_rng, t_head[lo], t_head[hi])
            else: d_rng = without_head(d_rng, d_head[lo], d_head[hi])
        pairs = []
        if t_ref and d_ref:
            pairs += [(t_ref[lo], d_ref[lo]), (t_ref[hi], d_ref[hi])]
        if i == 1 and torso:
            # tools/back_overrides.json: the torso bands (side view rows where the body is wide) anchor top to
            # bottom, so a dog's vest goes on an elephant's back instead of keeping the dog's proportions (thin
            # torso between long legs) and landing on the belly.
            pairs += [(torso[0][0], torso[1][0]), (torso[0][1], torso[1][1])]
        if t_head and d_head and head_at_end(t_rng, t_head[lo], t_head[hi]) and head_at_end(d_rng, d_head[lo], d_head[hi]):
            pairs += [(t_head[lo], d_head[lo]), (t_head[hi], d_head[hi])]
        pairs += [(t_rng[0], d_rng[0]), (t_rng[1], d_rng[1])]
        maps.append(anchor_knots(pairs))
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


def eye_nudge(maps, arm, donor, target, rot, d_head, t_head, size):
    """Shift a helmet's maps so its eye holes land on the target's eyes (tools/eyes.py). Returns (maps, note)."""
    d_body = np.array(body_image(donor, rot).resize((size, size), Image.LANCZOS))
    hole_eyes = eyes.eyes_in_holes(d_body, d_head, arm[..., 3] > 0.5)
    if not hole_eyes:
        return maps, ""
    # Donor pixel -> target pixel: the maps run target -> donor, so swap the knot lists.
    moved = [(piecewise((x + 0.5) / size, maps[0][1], maps[0][0]) * size - 0.5,
              piecewise((y + 0.5) / size, maps[1][1], maps[1][0]) * size - 0.5) for x, y in hole_eyes]
    t_body = np.array(body_image(target, rot).resize((size, size), Image.LANCZOS))
    dx, dy, pairs = eyes.shift(moved, eyes.eye_spots(t_body, t_head), size)
    if not pairs or (abs(dx) < 0.5 and abs(dy) < 0.5):
        return maps, "eyes?" if not pairs else ""
    # Moving the helmet by (dx, dy) in the target canvas = moving the target knots.
    maps = [([k + dx / size for k in maps[0][0]], maps[0][1]), ([k + dy / size for k in maps[1][0]], maps[1][1])]
    return maps, f"eyes {dx:+.0f},{dy:+.0f}"


def warp_one(donor, target, slot, rot, landmarks):
    """(armor image, mask image or None, note) for one direction, or None if the donor sprite is missing."""
    d, t = donor["defName"], target["defName"]
    path = os.path.join(ARM, slot, d, f"{d}_{rot}.png")
    if not os.path.isfile(path):
        # A donor helmet missing a direction is hidden there (e.g. Rhinoceros Head/Power north): write it blank.
        east = os.path.join(ARM, slot, d, f"{d}_east.png")
        if slot.startswith("Head/") and os.path.isfile(east):
            blank = Image.new("RGBA", load_armor(east).size)
            return blank, None, "hidden"
        return None
    arm = premultiply(load_armor(path))
    size = arm.shape[0]
    mpath = path[:-4] + "m.png"
    mask = premultiply(load_armor(mpath)) if os.path.isfile(mpath) else None
    helmet = slot.startswith("Head/")
    t_head, d_head = landmarks[t][rot]["box"], landmarks[d][rot]["box"]
    blank = Image.new("RGBA", (size, size))
    if helmet and not (t_head and d_head):
        return blank, (blank if mask is not None else None), "no head"

    t_alpha = np.array(body_image(target, rot).resize((size, size), Image.LANCZOS))[..., 3] > ALPHA
    d_alpha = np.array(body_image(donor, rot))[..., 3] > ALPHA
    t_sil, d_sil = silhouette_box(t_alpha), silhouette_box(d_alpha)
    ref = references.shared_anchor(donor, target, slot, rot, d_sil, t_sil)
    t_ref = references.box(target, ref, rot) if ref else None
    d_ref = references.box(donor, ref, rot) if ref else None
    torso = None
    if rot in BACK_OVERRIDES.get(t, {}).get(slot, ()):
        torso = (torso_band(t_alpha), torso_band(d_alpha))
    maps = axis_maps(t_sil, d_sil, t_head, d_head, helmet, t_ref, d_ref, torso)
    nudge = ""
    if helmet:
        maps, nudge = eye_nudge(maps, arm, donor, target, rot, d_head, t_head, size)

    warped = remap(arm, maps, size)
    # Clip: the target silhouette with fur fringes smoothed away, grown by a couple of pixels.
    grow = max(1, round(GROW * size))
    smooth = cv2.GaussianBlur(t_alpha.astype(np.float32), (0, 0), grow) > 0.5
    clip = cv2.dilate(smooth.astype(np.uint8), disk(grow)).astype(bool)
    # Stay within the target's own armor of a similar size, where it has some.
    bound = references.own_bound(target, slot, rot, size)
    if bound is not None:
        clip &= cv2.dilate(bound.astype(np.uint8), disk(max(1, round(BOUND * size)))).astype(bool)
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
    note = " ".join(x for x in (ref and f"@{ref}", bound is not None and "bound", nudge) if x)
    return unpremultiply(out), mask_img, note


def run(group=None, only=None):
    animals = {a["defName"]: a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]}
    donors_json = json.load(open(os.path.join(HERE, "donors.json")))
    landmarks = json.load(open(os.path.join(HERE, "landmarks.json")))
    made = []
    notes = {}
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
                img, mask, note = res
                notes[(name, slot, rot)] = note
                img.save(os.path.join(folder, f"{name}_{rot}.png"))
                if mask is not None:
                    mask.save(os.path.join(folder, f"{name}_{rot}m.png"))
            made.append((name, slot, s["donor"], r["group"]))
    return animals, made, notes


def sheets(animals, made, notes, out_dir, rows_per_page=24, C=112):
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
                    if notes.get((name, slot, rot)):
                        dr.text((x + C + 2, y + C - 12), notes[(name, slot, rot)], fill=(0, 255, 255, 255))
                dr.text((2, y + 1), f"{name} {slot} <- {donor}", fill=(255, 255, 0, 255))
                dr.line([(0, y), (sheet.width, y)], fill=(60, 60, 60, 255))
            path = os.path.join(out_dir, f"warp_{group}_{page // rows_per_page + 1}.png")
            sheet.save(path)
            print(path)


def main():
    sheet_dir = sys.argv[1] if len(sys.argv) > 1 else None
    group = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "all" else None
    only = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
    animals, made, notes = run(group, only)
    print(f"{len(made)} sprites ({len(set(m[0] for m in made))} targets) -> {os.path.abspath(OUT)}")
    if sheet_dir:
        sheets(animals, made, notes, sheet_dir)


if __name__ == "__main__":
    main()
