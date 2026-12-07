"""Nudge a warped helmet so its eye holes sit on the target animal's eyes.

The head-box warp already puts a helmet within a few pixels of where it belongs; this only fine-tunes it.

  - eyes: small, compact dark blobs on a body sprite inside its head box, away from the body's outer outline. Lines
    drawn inside the body (ears, trunk, fur) are long or hollow, so a blob must fill most of its bounding box and not
    be much longer than wide. Nostrils and noses can pass too.
  - eye holes: the donor's helmet was drawn over the donor's own eyes, so the donor eyes that show through a hole in
    the helmet (an enclosed transparent pocket) are where its eye holes are. Masks also have ear loops, nose and mouth
    holes and forehead slits; going through the donor's eyes picks out the eye holes among them.
  - match: those donor eyes, carried through the warp into the target's canvas, are paired with the closest target
    eye within MAX_SHIFT. The helmet moves by the mean offset, never more than MAX_SHIFT on either axis, and only if
    every eye hole found an eye that is clearly the closest one (spotted coats have dark dots near the eyes) and, with
two, both agree. Otherwise it stays where the warp put it.
"""
import numpy as np
import cv2

MAX_SHIFT = 14 / 256      # largest nudge, as a fraction of the canvas
HOLE_MIN = 4 / 256 ** 2   # smallest enclosed pocket counted as a hole (drops 1-2 px specks), fraction of canvas area
EYE_AREA = (3 / 256 ** 2, 120 / 256 ** 2)    # an eye's area range
DARK = 0.35               # eye luma ceiling, relative to the head's own bright pixels (95th percentile)
EDGE = 3 / 256            # ignore dark pixels this close to the body's outer edge (its outline)
FILL = 0.45               # an eye fills at least this much of its bounding box
ASPECT = 3.0              # and is at most this many times longer than wide
AGREE = 5 / 256           # two pairs whose offsets differ more than this don't agree -> no move
CLEAR = 4 / 256           # the closest eye must be at least this much closer than the next one (spotted coats)


def holes(alpha):
    """Enclosed transparent pockets in a helmet's alpha (bool array), as a bool array."""
    h, w = alpha.shape
    n, labels, stats, _ = cv2.connectedComponentsWithStats((~alpha).astype(np.uint8), connectivity=4)
    keep = np.zeros(n, bool)
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        open_edge = x == 0 or y == 0 or x + bw == w or y + bh == h
        keep[i] = not open_edge and area >= HOLE_MIN * h * w
    return keep[labels]


def eye_spots(body, box):
    """Centres (x, y) in pixels of eye-like dark blobs on a body (H x W x 4 uint8) inside its head box."""
    size = body.shape[0]
    x0, y0 = int(box[0] * size), int(box[1] * size)
    x1, y1 = int(np.ceil(box[2] * size)), int(np.ceil(box[3] * size))
    luma = body[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    opaque = (body[..., 3] > 128).astype(np.uint8)
    e = max(1, round(EDGE * size))
    inner = cv2.erode(opaque, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * e + 1,) * 2)).astype(bool)
    region = np.zeros_like(inner)
    region[y0:y1, x0:x1] = True
    region &= inner
    if not region.any():
        return []
    bright = np.percentile(luma[region], 95)
    dark = region & (luma <= DARK * max(bright, 1e-3))
    n, _, stats, cents = cv2.connectedComponentsWithStats(dark.astype(np.uint8), connectivity=8)
    lo, hi = EYE_AREA[0] * size * size, EYE_AREA[1] * size * size
    return [tuple(cents[i]) for i in range(1, n)
            if lo <= stats[i][4] <= hi and stats[i][4] >= FILL * stats[i][2] * stats[i][3]
            and max(stats[i][2], stats[i][3]) <= ASPECT * min(stats[i][2], stats[i][3])]


def eyes_in_holes(donor_body, donor_box, helmet_alpha):
    """The donor's eyes that show through one of its helmet's holes (pixels, donor canvas)."""
    pocket = cv2.dilate(holes(helmet_alpha).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return [(x, y) for x, y in eye_spots(donor_body, donor_box) if pocket[int(round(y)), int(round(x))]]


def shift(hole_eyes, target_eyes, size):
    """(dx, dy, pairs) in pixels: the move that puts the eye holes (already in target pixels) on the target eyes."""
    lim = MAX_SHIFT * size
    pairs, used = [], set()
    for hx, hy in hole_eyes:
        near = [(np.hypot(ex - hx, ey - hy), j) for j, (ex, ey) in enumerate(target_eyes)
                if j not in used and abs(ex - hx) <= lim and abs(ey - hy) <= lim]
        if not near:
            return 0, 0, pairs
        near.sort()
        if len(near) > 1 and near[1][0] - near[0][0] < CLEAR * size:
            return 0, 0, []   # two dots about as close: can't tell which is the eye
        j = near[0][1]
        used.add(j)
        pairs.append(((hx, hy), target_eyes[j]))
    if not pairs:
        return 0, 0, pairs
    offs = np.array([(e[0] - h[0], e[1] - h[1]) for h, e in pairs])
    if len(offs) > 1 and np.abs(offs[0] - offs[1]).max() > AGREE * size:
        return 0, 0, pairs
    dx, dy = np.clip(offs.mean(0), -lim, lim)
    return float(dx), float(dy), pairs
