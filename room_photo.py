"""Compose reviewed photographic actions over a common, session-only camera view."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps

import privacy
from matcher import BASE, load_index

SIDE = 1024
BAG = ("bag", "book", "notes", "case", "zip")
# Make a little more room for the surroundings above near-field actions. Only
# frames with free headroom and a foreground extending below the crop can move.
DROP = {
    **dict.fromkeys(BAG, 54),
    **dict.fromkeys(("sheet", "pillow", "align", "pull", "smooth"), 167),
    **dict.fromkeys(("lie", "cover", "pajamas"), 145),
    "coat": 80, "cap": 55, "mittens": 55, "eat": 78, "scoop": 68,
}


@dataclass(frozen=True)
class Room:
    view: Image.Image
    dental: Image.Image
    cup: tuple | None
    faucet: tuple | None


def verified(key):
    path = BASE / load_index()[key]["file"]
    if privacy.approved().get(privacy.inspect_file(path)) != key:
        raise ValueError("Карточка изменилась. Проверьте библиотеку.")
    with Image.open(path) as im:
        return im.convert("RGB")


def _erase_brush(view, brush):
    """Remove the detected handle and bristles, never the whole holder."""
    x, y, r, b = brush
    if not (12 < b-y < SIDE*.82 and 2 < r-x < (b-y)*.66):
        return view
    # The detector sometimes clips a few bristles. Include the edges so
    # inpainting never samples the very object being removed.
    pad = max(8, round((b-y)*.055))
    mask = np.zeros((SIDE, SIDE), np.uint8)
    rgb = np.asarray(view)
    patch = cv2.cvtColor(rgb[y:b, x:r], cv2.COLOR_RGB2HSV)
    hue, sat, value = cv2.split(patch)
    colored = (sat > 95) & (value > 25)
    # Estimate the axis from the handle above the holder. Extend it over
    # the white bristles without removing the surrounding tile or cup.
    hist = np.bincount(hue[colored], weights=sat[colored].astype(float)**2, minlength=180)
    delta = np.abs(hue.astype(float)-hist.argmax())
    rows, cols = np.where(colored & (np.minimum(delta, 180-delta) < 11))
    if len(rows) > 20 and np.ptp(rows) > (b-y)*.5:
        slope, origin = np.polyfit(rows, cols, 1)
        for j in range(-pad, b-y+2*pad):
            cx = x + round(np.clip(origin + j*slope, 0, r-x))
            radius = round(pad*(3.8 if j < .42*(b-y) else 1.65))
            if 0 <= y+j < SIDE:
                mask[y+j, max(0, cx-radius):cx+radius] = 1
    else:
        mask[max(0, y-pad):b+pad, max(0, x-pad):r+pad] = 1
    # Horizontal interpolation continues tile seams and the lip of the cup.
    # Use inpainting only where a row touches the edge of the photograph.
    clean = rgb.copy()
    if mask[:, [0, -1]].any():
        clean = cv2.inpaint(rgb, mask, 7, cv2.INPAINT_TELEA)
    for row in np.flatnonzero(mask.any(axis=1)):
        indices = np.flatnonzero(mask[row])
        a, b = indices[0], indices[-1]
        if a and b < SIDE-1:
            clean[row, a:b+1] = np.linspace(rgb[row, a-1].astype(float), rgb[row, b+1], b-a+1)
    return Image.fromarray(clean)


def prepare(rgb, boxes):
    """Crop once, keeping the original aspect and the positions of known objects."""
    h, w = rgb.shape[:2]
    size = min(w, h)
    x, y = (w-size)//2, (h-size)//2
    target = boxes.get(79) or boxes.get(24) or boxes.get(71) or boxes.get(41)
    if target:
        left, top, right, bottom = target
        # Only move a centred crop if a landmark would be cut off.
        margin = size//12
        if right-left < size-2*margin:
            x = min(w-size, max(0, min(left-margin, max(x, right+margin-size))))
        if bottom-top < size-2*margin:
            y = min(h-size, max(0, min(top-margin, max(y, bottom+margin-size))))
    view = Image.fromarray(rgb[y:y+size, x:x+size]).resize((SIDE, SIDE), Image.Resampling.LANCZOS)

    def visible_box(kind):
        if kind not in boxes:
            return None
        a, b, c, d = boxes[kind]
        coords = tuple(round(z*SIDE/size) for z in (a-x, b-y, c-x, d-y))
        if min(coords) >= 0 and max(coords) <= SIDE:
            return coords
        return None

    brush = visible_box(79)
    dental = _erase_brush(view, brush) if brush else view
    faucet = None
    if 71 in boxes:
        a, b, c, _ = boxes[71]
        tx, ty = round(((a+c)/2-x)*SIDE/size), round((b-y)*SIDE/size)-49
        if 265 <= tx <= 759 and 230 <= ty <= 620:
            faucet = tx, ty
    return Room(view, dental, visible_box(41), faucet)


def _adjust(view, cup, colors, sampled):
    """Apply only explicit corrections to the *copy* used as a background."""
    wall = colors["wall"].lower() != sampled["wall"].lower()
    vessel = cup and colors["cup"].lower() != sampled["cup"].lower()
    if not (wall or vessel):
        return view
    rgb = np.asarray(view)
    result = rgb.copy()
    for key, rect in (("wall", (0, 0, SIDE, SIDE//2)), ("cup", cup)):
        if not (wall if key == "wall" else vessel):
            continue
        x, y, r, b = rect
        area = rgb[y:b, x:r]
        hsv = cv2.cvtColor(area, cv2.COLOR_RGB2HSV)
        def hsv_of(color):
            pixel = np.frombuffer(bytes.fromhex(color[1:]), np.uint8).reshape(1, 1, 3)
            return cv2.cvtColor(pixel, cv2.COLOR_RGB2HSV)[0, 0].astype(float)
        hue, sat, light = hsv_of(sampled[key])
        dest = hsv_of(colors[key])
        delta = np.abs(hsv[:, :, 0] - hue)
        if sat > 52:
            good = (np.minimum(delta, 180-delta) < 12) & (hsv[:, :, 1] > max(42, .59*sat))
            if key == "cup":
                good = cv2.morphologyEx(good.astype(np.uint8), cv2.MORPH_CLOSE,
                                        np.ones((23, 23), np.uint8)).astype(bool)
        else:
            good = (hsv[:, :, 1] <= 60) & (np.abs(hsv[:, :, 2]-light) < 67)
        if key == "wall":
            good &= np.abs(hsv[:, :, 2]-light) < 65
        hsv[:, :, :2] = dest[:2]
        hsv[:, :, 2] = np.clip(hsv[:, :, 2]+dest[2]-light, 4, 255)
        alpha = cv2.GaussianBlur(good.astype(np.float32), (0, 0), 3)
        if key == "wall":
            alpha *= np.linspace(.68, 0, b-y)[:, None]
        else:
            # Feather a detector box at its edges, especially on wooden counters.
            v, u = np.ogrid[0:b-y, 0:r-x]
            border = np.minimum(np.minimum(u, r-x-u), np.minimum(v, b-y-v))
            alpha *= np.clip(border/12, 0, 1)
        tint = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        result[y:b, x:r] = area + alpha[:, :, None]*(tint.astype(float)-area)
    return Image.fromarray(result)


def _matte(name):
    with Image.open(BASE / "mattes" / (name + ".png")) as stored:
        if stored.mode != "L" or stored.size != (800, 800):
            raise ValueError("Проверьте комплект фотографий.")
        return stored.resize((SIDE, SIDE), Image.Resampling.BILINEAR)


def _place(front, mask, width, offset, mirror=False):
    def fit(im):
        if mirror:
            im = ImageOps.mirror(im)
        canvas = Image.new(im.mode, (SIDE, SIDE))
        canvas.paste(im.resize((width, width), Image.Resampling.LANCZOS), offset)
        return canvas
    return fit(front), fit(mask)


def _return_to_cup(front, mask, cup):
    """Fit the wrist to the nearest frame edge and the handle to the real cup rim."""
    x, y, r, b = cup
    cx, cy = (x+r)/2, y+.085*(b-y)
    if not (70 < r-x < 610 and b-y > 94 and cy > 190):
        return front, mask
    # The handle enters the rim at (34%, 50.5%). Use a separate matte
    # without the stock cup, also for very light or manually recoloured brushes.
    left = cx < SIDE/2
    distance = min(cx, SIDE-cx)
    width = round(max(distance/.65, min(1.22*SIDE, cy/.51)))
    offset = round(cx-(.66 if left else .34)*width), round(cy-.505*width)
    return _place(front, _matte("return"), width, offset, left)


BASIN = {"off", "dry", "soap", "tap", "wet", "wash", "rinse_blue"}


def _stream(front, x, y, length):
    """A soft-edged strip of real water from the reviewed tap card."""
    jet = front.crop((486, 579, 538, 1024)).resize((54, length))
    v, u = np.ogrid[:length, :54]
    distance = abs(u-27)
    taper = np.clip(1-v/length, 0, 1)
    alpha = np.clip(23+4*taper-distance, 0, 6)/6
    alpha *= np.clip(taper*5, 0, 1)*(.45+.46*taper)
    return jet, Image.fromarray((255*alpha).astype(np.uint8)), (x-27, y)


def _at_basin(front, name, faucet):
    """Match the contact point in each library image to the same fixed spout."""
    x, y = faucet
    if name == "rinse_blue":
        width = round(max((SIDE-x)/.54, SIDE*.89))
        return _place(front, _matte("running"), width, (round(x-width*.45), round(y-width*.255)))
    if name in ("off", "tap"):
        # Keep fingers on the lever, including when the camera is above the basin.
        width = round(max((SIDE-x)/.53, SIDE*.94))
        shift = 220 if name == "tap" else 189
        offset = round(x-.46*width), round(y-shift-.20*width)
        hand, alpha = _place(verified("off") if name == "tap" else front, _matte("off_hit"), width, offset)
        if name == "tap":
            jet, opacity, point = _stream(front, x, y, min(SIDE-y, 468))
            hand.paste(jet, point)
            alpha.paste(opacity, point)
        return hand, alpha
    mask = _matte(name + "_hit")
    if name in ("wet", "wash"):
        # Preserve the photographic stream and foam between the hands.
        water = np.array(mask)
        water[418:580, 484:539] = 235
        water[543:748, 470:550] = 255
        water[728:, 454:568] = np.maximum(water[728:, 454:568], 180)
        mask = Image.fromarray(cv2.GaussianBlur(water, (0, 0), 1.4))
    width = round(max(SIDE, (SIDE-y)/.585))
    offset_y = SIDE-width if name in ("soap", "dry") else round(y-width*.41)
    return _place(front, mask, width, (x-width//2, offset_y))


def _bag_background(view, accent):
    """Keep a second handle from protruding above the near-field backpack."""
    if not accent:
        return view
    rgb = np.asarray(view)
    small = cv2.resize(rgb, (256, 256), interpolation=cv2.INTER_AREA)
    h, s, v = cv2.split(cv2.cvtColor(small, cv2.COLOR_RGB2HSV))
    delta = np.abs(h.astype(int)-accent[0])
    match = (np.minimum(delta, 180-delta) < 15) & (s > 77) & (v > 14)
    joined = cv2.morphologyEx(match.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        x, y, w, height = cv2.boundingRect(contour)
        # Avoid editing a wall, furniture, or tiny objects of a similar colour.
        if not (36 < w < 175 and 86 < height < 244 and x > 4 and x+w < 252
                and 6 < y < 80 and 80 < x+w/2 < 176 and x < 128 < x+w):
            continue
        mask = np.zeros((256, 256), np.uint8)
        cv2.drawContours(mask, [cv2.convexHull(contour)], -1, 255, -1)
        mask = cv2.dilate(mask, np.ones((11, 11), np.uint8))
        repair = cv2.inpaint(small, mask, 5, cv2.INPAINT_TELEA)
        return Image.composite(Image.fromarray(repair).resize(view.size), view,
                               Image.fromarray(mask).resize(view.size))
    return view


def compose(room, front, name, *, colors=None, sampled=None, accent=None):
    """Reuse a fixed camera position for every step of the same routine."""
    mask = _matte(name)
    view = room.view
    if name in BAG:
        view = _bag_background(view, accent)
    if colors:
        view = _adjust(room.dental, room.cup, colors, sampled)
        if name == "brush_blue" and room.cup:
            # Keep the lifted brush clear of the tumbler.
            shift = -130 if sum(room.cup[::2]) > SIDE else 130
            front, mask = _place(front, mask, SIDE, (shift, 0))
        if name == "holder_blue" and room.cup:
            front, mask = _return_to_cup(front, mask, room.cup)
    if name in BASIN and room.faucet:
        front, mask = _at_basin(front, name, room.faucet)
    elif name == "rinse_blue":
        # No known spout. Show a close-up entering from above.
        front, mask = _place(front, mask, 1260, (-169, -98))
    if name == "eyes":
        return Image.fromarray((np.asarray(view)*[.36, .39, .49]).astype(np.uint8))
    if name in DROP:
        down = DROP[name]
        front = front.crop((0, -down, SIDE, SIDE-down))
        mask = mask.crop((0, -down, SIDE, SIDE-down))
    # A uniform shallow depth of field keeps the room legible. The action
    # stays sharp, and landmarks do not float when moving between steps.
    pixels = cv2.GaussianBlur(np.asarray(view), (0, 0), 1.15)
    return Image.composite(front, Image.fromarray(pixels), mask)
