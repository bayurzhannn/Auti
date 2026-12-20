"""Project isolated, reviewed actions into the same camera space as a room photo."""
from __future__ import annotations

import hashlib
import io
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

from matcher import BASE

SIDE = 1024
SHEETS = {
    "palms": (627, "5d0732563cb5b214e9345231f8aa93b3613e7ae03e4c53c02a2843ecc482b58d"),
    "brush": (512, "8f73a481d0980ccca6ce3205df0449bb0d9b7b93c8a1a68135055e9d15c5faa2"),
    "lever": (887, "e88b48229acee6399a3e8a93677aab494e7ed056715a8deec31b5aa298698126"),
    "model": (1254, "b6b880df93f6a2b21cb90ed43f0c97fb2ea990ab4ebfe4366c0f71a62d8dc54c"),
    "holder": (1254, "fc63633cead7b3b39327103d57720812d4bf96df9fe4b287efcbf50dbae5bdae"),
}
PALMS = ("wet", "soap", "wash", "dry")
DENTAL = ("brush_blue", "paste_blue", "teeth_blue", "rinse_blue", "holder_blue")


@lru_cache(maxsize=5)
def _sheet(name):
    size, digest = SHEETS[name]
    data = (BASE / "actions" / (name + ".png")).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Изображения действий изменились. Проверьте комплект фотографий.")
    with Image.open(io.BytesIO(data)) as sheet:
        return sheet.convert("RGBA"), size


@lru_cache(maxsize=16)
def _tile(name, index):
    sheet, size = _sheet(name)
    y, x = divmod(index, sheet.width//size)
    tile = sheet.crop((x*size, y*size, (x+1)*size, (y+1)*size))
    # The transparent pixels of generated PNGs can carry a faint coloured haze.
    # Preserve coverage at outlines and make the interiors fully opaque.
    tile.putalpha(tile.getchannel("A").point(lambda v: (v-14)*255/228))
    return tile


def _tint(tile, hsv_color, *, towel=False, cup=False):
    """Recolour only the blue handle or teal cloth, keeping highlights and skin."""
    if hsv_color is None:
        return tile
    rgb = np.asarray(tile)[:, :, :3]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = cv2.split(hsv)
    hue, sat, value = hsv_color
    if cup:
        y, x = np.ogrid[:h.shape[0], :h.shape[1]]
        region = (x > 454) & (x < 743) & (y >= 506) & (y < 912) & (h >= 14) & (h < 33) & (s > 121)
    else:
        region = (h >= (80 if towel else 92)) & (h <= 138) & (s > 34)
    region &= np.asarray(tile.getchannel("A")) > 0
    if not region.any():
        return tile
    src = np.median(v[region])
    hsv[:, :, 0] = hue
    hsv[:, :, 1] = np.clip(s.astype(float)*sat/max(1, np.median(s[region])), 0, 248)
    hsv[:, :, 2] = np.clip(value+(v.astype(float)-src)*.82, 6, 254)
    result = np.array(tile)
    result[region, :3] = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)[region]
    return Image.fromarray(result)


def _excess(pos, edge, band):
    """Continue the arm's axis at a source boundary, leaving the entire grip rigid."""
    gap = np.maximum(pos-(edge-band), 0)
    return gap*gap/(band+gap)


def _smooth_wrist(pixels, end, bottom):
    """Suppress streaks from stretching the very last few rows of a wrist."""
    if not bottom:
        pixels = pixels.swapaxes(0, 1)
    band = pixels[max(0, end-38):end]
    if not len(band):
        return
    blurred = cv2.GaussianBlur(band, (0, 0), 4.8)
    coverage = np.maximum(1, blurred[:, :, 3:].astype(np.float32))
    smooth = blurred[:, :, :3]*band[:, :, 3:].astype(np.float32)/coverage
    weight = np.linspace(0, 1, len(band), dtype=np.float32)[:, None, None]
    band[:, :, :3] = np.clip(band[:, :, :3]*(1-weight)+smooth*weight, 0, 255)


def _project(tile, anchor, target, scale, *, mirror=False, bottom=None, right=None, left=None):
    """Map the real contact point, never the outer bounding box, onto the target.

    Only wrist regions can extend to a screen edge. The size of the hand and
    object is independent of how far the contact point lies from that edge.
    """
    axis = np.arange(SIDE, dtype=np.float32)
    u = (axis[None, :]-target[0])/(-scale if mirror else scale)+anchor[0]
    v = (axis[:, None]-target[1])/scale+anchor[1]
    if bottom:
        edge, slope_l, slope_r = bottom
        extra = _excess(v, edge, 46)
        if slope_l == slope_r:
            u = u-extra*slope_l
        else:
            # Do not sample the opposite arm when the wrists diverge.
            mid = tile.width/2
            u = np.where(u < mid, np.minimum(u-extra*slope_l, mid-1),
                         np.maximum(u-extra*slope_r, mid))
        v = v-extra
    for bounds, sign in ((right, 1), (left, -1)):
        if bounds:
            edge, slope = bounds
            extra = sign*_excess(sign*u, sign*edge, 35)
            u = u-extra
            v = v-extra*slope
    # Interpolate premultiplied colour, never RGB from the transparent background.
    sx, sy = np.broadcast_arrays(u, v)
    pixels = np.array(tile.convert("RGBa"))
    if bottom:
        _smooth_wrist(pixels, bottom[0], True)
    if right:
        _smooth_wrist(pixels, right[0], False)
    if left:
        _smooth_wrist(pixels[:, ::-1], tile.width-left[0], False)
    rgba = cv2.remap(pixels, sx, sy, cv2.INTER_LINEAR)
    image = Image.frombytes("RGBa", (SIDE, SIDE), rgba.tobytes()).convert("RGBA")
    return image.convert("RGB"), image.getchannel("A")


def span(room):
    """Estimate the basin width in screen pixels, including manually marked views."""
    width = room.basin_width
    if not width and room.faucet and room.drain:
        width = (room.drain[1]-room.faucet[1])/.38
    if not width and room.cup:
        width = (room.cup[2]-room.cup[0])*4
    return min(1120, max(650, width or 960))*room.action_scale


def grip(room, name):
    x, y = room.faucet
    lx, ly = room.lever or (x, max(45, y-150))
    opening = name == "tap"
    tile = _tile("lever", 0 if opening else 1)
    # Palm faces up to lift and down to close the control.
    anchor = (55, 365) if opening else (55, 420)
    return _project(tile, anchor, (lx, ly), span(room)*.31/405,
                    mirror=lx < SIDE*.43, right=(863, .36))


def palms(room, name, accent):
    tile = _tile("palms", PALMS.index(name))
    if name == "dry" and accent:
        hue, sat, val = accent
        tile = _tint(tile, (hue, min(203, sat), np.clip(val, 78, 198)), towel=True)
    x, y = room.faucet
    dx, dy = room.drain or (x, min(990, y+365))
    # Measured contact point, distance between wrist axes and directions
    # of the lower forearms in the master photograph.
    anchor, divisor, slope_l, slope_r = {
        "wet": ((321, 184), 395, -.28, .26),
        "wash": ((273, 226), 398, -.36, .39),
        "soap": ((313, 175), 371, -.24, .36),
        "dry": ((315, 246), 353, -.24, .26),
    }[name]
    scale = span(room)*.43/divisor
    cy = max(y+.58*(dy-y), y+(anchor[1]-15)*scale+12)
    cy = min(cy, dy+25, SIDE-95)
    cx = x+(dx-x)*(cy-y)/max(1, dy-y)
    if name in ("soap", "dry"):
        cx = (cx+SIDE/2)/2
        cy = min(734, max(554, dy-36))
        scale *= 1.11
    target = round(cx), round(cy)
    hand, mask = _project(tile, anchor, target, scale, bottom=(605, slope_l, slope_r))
    return hand, mask, target


def brush_length(room):
    """One brush for the entire sequence. Cup width constrains the apparent length."""
    length = span(room)*.53
    if room.cup and room.rim:
        width = room.cup[2]-room.cup[0]
        estimate = width*2.35*room.action_scale
        length = min(length*1.05, max(length*.91, estimate))
    return round(min(685, max(295, length)))


def dental(room, name, hsv_color, cup_color=None):
    length = brush_length(room)
    if name == "teeth_model_blue":
        tile = _tint(_tile("model", 0), hsv_color)
        return _project(tile, (627, 540), (512, 608), min(.867, length/688),
                        bottom=(1085, -.23, .14))
    if name == "holder_blue" and not room.rim:
        tile = _tint(_tile("holder", 0), cup_color, cup=True)
        tile = _tint(tile, hsv_color)
        x = 370 if room.faucet and room.faucet[0] >= SIDE/2 else 637
        return _project(tile, (610, 550), (x, 629), min(.86, length/715),
                        mirror=x > SIDE/2, bottom=(996, -.65, .35))
    tile = _tint(_tile("brush", DENTAL.index(name)), hsv_color)
    # Prefer clear space opposite the cup or mixer for the lifted brush.
    # Pick a clear vertical lane. A brush head over the spout can look like
    # part of the mixer, even if the projected proportions are correct.
    fixtures = [pt[0] for pt in (room.rim, room.faucet, room.lever) if pt]
    lanes = (366, 658, 285, 739)
    center = max(lanes, key=lambda x: min((abs(x-p) for p in fixtures), default=240)
                 - .58*abs(x-SIDE/2))
    left = center > SIDE/2
    if name == "brush_blue":
        return _project(tile, (244, 237), (center, 566), length/402,
                        mirror=left, bottom=(490, .94, .94))
    if name == "paste_blue":
        # Both hands enter from opposite sides. The tube and brush are one
        # physical action and are always resampled with the same transform.
        return _project(tile, (287, 278), (577 if left else 448, 610), min(2.04, length/249),
                        mirror=bool(room.rim and room.rim[0] < SIDE/2),
                        left=(14, -.91), right=(497, .74))
    if name == "teeth_blue":
        tip = min(687, max(337, center))
        return _project(tile, (142, 100), (tip, round(607-.39*length)), length/351,
                        mirror=left, bottom=(474, .73, .73))
    if name == "rinse_blue":
        x, y = room.faucet
        dx, dy = room.drain or (x, min(990, y+365))
        target = round(x+.54*(dx-x)), round(y+.54*(dy-y))
        return _project(tile, (70, 219), target, length/312,
                        mirror=target[0] > 565, right=(460, 1.08))
    # Place the handle behind the lip of the real cup. The cropped portion
    # cannot bleed through its wall, even on a very light or reflective cup.
    x, y = room.rim
    if room.cup and room.cup[0] <= x <= room.cup[2]:
        # The handle moves back to the holder's depth. Bound its width by
        # the projected cup diameter, including any close-up of a distant rim.
        length = min(length, (room.cup[2]-room.cup[0])*2.42)
    scale = min(length/423, (y-16)/227)
    reach = min(325, round((y-16)/scale)+32)
    tile.paste((0, 0, 0, 0), (135, reach, 270, 512))
    return _project(tile, (204, reach), (x, y), scale, mirror=x < SIDE/2,
                    right=(491, .92))
