"""Reference sprites: hand-painted overlays an animal already has, in its body texture's framing. The warp uses them
to place a generated piece (a reference both donor and target have is an anchor) and to bound it (the target's own
armor of a similar size).

Kinds:
  Body/Flak ... Head/Power   Basic Armor sprites (originals only; never our generated ones)
  Pack                       caravan pack, exported in game (Export/Bodies/<DefName>/<variant>Pack_<rot>.png)
  Riding                     Basic Armor riding gear (Apparel/Riding/ridinggear_<DefName>_<rot>.png)
  Scarf                      Basic Armor scarf (Apparel/Accessories/animalscarf_<DefName>_<rot>.png)
tools/anchor_overrides.json turns kinds off per target.
"""
import json, os
import numpy as np
from PIL import Image

from export_sheet import load as load_armor, ARM
from select_donors import EXPORT, HERE

# tools/anchor_overrides.json: {"Target": ["Pack", ...]} = reference kinds never to anchor that target on (packs from
# different mods sit differently: the VAE Indian elephant's is lower and narrower than the vanilla elephant's).
_op = os.path.join(HERE, "anchor_overrides.json")
EXCLUDED = json.load(open(_op)) if os.path.isfile(_op) else {}

# Anchors for body armor, best first: other armor tiers share the most with each other, the pack and riding gear sit
# on the back. (The scarf is too small: anchoring the whole body on it magnifies every difference.)
BODY_ANCHORS = ("Body/Plate", "Body/Power", "Body/Flak", "Pack", "Riding")
MIN_ALIKE = 0.6     # an anchor must cover a similar part of both silhouettes (IoU of the silhouette-relative boxes)
HEAD_ANCHORS = ("Head/Plate", "Head/Power", "Head/Flak")
ALPHA = 64

_cache = {}


def path(a, kind, rot):
    name = a["defName"]
    if kind.startswith(("Body/", "Head/")):
        p = os.path.join(ARM, kind, name, f"{name}_{rot}.png")
    elif kind == "Riding":
        p = os.path.join(ARM, "Riding", f"ridinggear_{name}_{rot}.png")
    elif kind == "Scarf":
        p = os.path.join(ARM, "Accessories", f"animalscarf_{name}_{rot}.png")
    elif kind == "Pack":
        files = [f for f in a["graphics"][0].get("pack", []) if f.endswith(f"_{rot}.png")]
        p = os.path.join(EXPORT, "Bodies", name, files[0]) if files else None
    else:
        raise ValueError(kind)
    return p if p and os.path.isfile(p) else None


def alpha(a, kind, rot, size=None):
    """Boolean mask of the reference (resized to size x size), or None if the animal doesn't have it."""
    key = (a["defName"], kind, rot, size)
    if key not in _cache:
        p = path(a, kind, rot)
        m = None
        if p:
            im = load_armor(p) if p.startswith(ARM) else Image.open(p).convert("RGBA")
            if size and im.size != (size, size):
                im = im.resize((size, size), Image.LANCZOS)
            m = np.array(im)[..., 3] > ALPHA
            if not m.any():
                m = None
        _cache[key] = m
    return _cache[key]


def box(a, kind, rot):
    """Bounding box of the reference as canvas fractions, or None."""
    m = alpha(a, kind, rot)
    if m is None:
        return None
    ys, xs = np.nonzero(m)
    h, w = m.shape
    return [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]


def relative(b, sil):
    sw, sh = sil[2] - sil[0], sil[3] - sil[1]
    return [(b[0] - sil[0]) / sw, (b[1] - sil[1]) / sh, (b[2] - sil[0]) / sw, (b[3] - sil[1]) / sh]


def box_iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    inter = max(0, w) * max(0, h)
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def shared_anchor(donor, target, slot, rot, d_sil, t_sil):
    """The best reference kind both animals have in this direction (other than the slot being made) that covers a
    similar part of each silhouette, or None. (The Mastodon's plate is a small blanket, the Elephant's covers the
    whole body: anchoring one on the other would squash the armor.)"""
    for kind in (BODY_ANCHORS if slot.startswith("Body/") else HEAD_ANCHORS):
        if kind == slot or kind in EXCLUDED.get(target["defName"], ()):
            continue
        d, t = box(donor, kind, rot), box(target, kind, rot)
        if d and t and box_iou(relative(d, d_sil), relative(t, t_sil)) >= MIN_ALIKE:
            return kind
    return None


def own_bound(target, slot, rot, size):
    """Union mask of the target's own Plate/Power pieces of the same part, which a new Flak piece (the smallest tier)
    should stay within; None for other tiers or without such pieces. (Plate and Power vary too much between animals
    to bound each other: the Mastodon's plate is a small blanket.)"""
    part, tier = slot.split("/")
    if tier != "Flak":
        return None
    masks = [m for m in (alpha(target, f"{part}/{t}", rot, size) for t in ("Plate", "Power")) if m is not None]
    return np.logical_or.reduce(masks) if masks else None
