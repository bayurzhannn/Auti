"""Compose reviewed photographic actions over a common, session-only camera view."""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, replace
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps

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
    lever: tuple | None = None
    drain: tuple | None = None
    rim: tuple | None = None


# Bounds are in the square crop, shared with the parent editor.
LIMITS = {"faucet": (205, 180, 819, 660), "lever": (60, 40, 964, 630),
          "drain": (100, 300, 924, 998), "rim": (45, 65, 979, 910)}


def adjust_points(room, edits):
    """Apply only explicitly edited landmarks to a copy of the camera view."""
    changes = {}
    for name, (x0, y0, x1, y1) in LIMITS.items():
        if name not in edits:
            continue
        point = edits[name]
        if point is not None:
            if (not isinstance(point, list) or len(point) != 2 or any(type(v) is not int for v in point)
                    or not (x0 <= point[0] <= x1 and y0 <= point[1] <= y1)):
                raise ValueError("Метка слишком близко к краю. Оставьте место для рук.")
            point = tuple(point)
        changes[name] = point
    spout = changes.get("faucet", room.faucet)
    if spout != room.faucet:
        # Old estimates belong to the previous position of the mixer.
        changes.setdefault("lever", None)
        changes.setdefault("drain", None)
    result = replace(room, **changes)
    if (result.lever or result.drain) and not spout:
        raise ValueError("Сначала отметьте носик крана.")
    if result.lever and (result.lever[1] >= spout[1] or abs(result.lever[0]-spout[0]) > 340):
        raise ValueError("Отметьте ручку над носиком крана.")
    if result.drain and (result.drain[1] < spout[1]+90 or abs(result.drain[0]-spout[0]) > 250):
        raise ValueError("Отметьте слив в раковине ниже носика крана.")
    return result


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


def _basin_points(view, bounds):
    """Estimate a spout and handle from the overflow, even in an oblique view."""
    a, b, c, d = bounds
    width, height, middle = c-a, d-b, (a+c)/2
    gray = cv2.resize(np.asarray(view.convert("L")), (512, 512), interpolation=cv2.INTER_AREA)
    contrast = cv2.GaussianBlur(gray, (0, 0), 14).astype(np.int16) - gray
    contours, _ = cv2.findContours((contrast > 24).astype(np.uint8),
                                   cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    holes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        cx, cy = 2*x+w, 2*y+h
        if (.022*width < 2*w < .115*width and .55 < w/h < 1.88
                and abs(cx-middle) < width*.17 and cv2.contourArea(contour) > .32*w*h):
            holes.append((cx, cy))

    def nearest(low, high, center):
        choices = (p for p in holes if b+height*low <= p[1] <= b+height*high)
        return min(choices, key=lambda p: abs(p[0]-middle)+abs(p[1]-center), default=None)

    overflow = nearest(.06, .36, b+.19*height)
    tx, ty = (overflow[0], round(overflow[1]-.15*width)) if overflow else (
        round(middle), round(b-.06*width))
    if not (205 <= tx <= 819 and 180 <= ty <= 660):
        return None, None, None
    lever = round(tx+.32*(tx-middle)), max(45, round(ty-.17*width))
    drain = nearest(.40, .86, b+.6*height)
    if not drain or abs(tx-drain[0]) > .16*width or drain[1] < ty+90:
        drain = tx, min(990, ty+max(140, round(.395*width)))
    return (tx, ty), lever, drain


def prepare(rgb, boxes):
    """Crop once, keeping the original aspect and the positions of known objects."""
    h, w = rgb.shape[:2]
    size = min(w, h)
    x, y = (w-size)//2, (h-size)//2
    if 71 in boxes:
        a, b, c, d = boxes[71]
        # Keep the whole basin, space above the lever and room below for hands.
        # Never zoom in more than 2x on a distant or uncertain detection.
        size = min(size, max(size//2, round((c-a)*1.24), round((d-b)*1.60)))
        x = max(0, min(w-size, (a+c-size)//2))
        y = max(0, min(h-size, b-round(.42*size)))
    target = boxes.get(79) or boxes.get(24) or boxes.get(71) or boxes.get(41)
    if target:
        left, top, right, bottom = target
        # Include the actual holder, not just the tips of the bristles.
        if 79 in boxes and 41 in boxes:
            a, b, c, d = boxes[41]
            left, top, right, bottom = min(a, left), min(b, top), max(c, right), max(d, bottom)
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
    faucet = lever = drain = None
    if 71 in boxes:
        a, b, c, d = boxes[71]
        bounds = tuple(round(z*SIDE/size) for z in (a-x, b-y, c-x, d-y))
        faucet, lever, drain = _basin_points(view, bounds)
    cup = visible_box(41)
    rim = None
    if cup:
        a, b, c, d = cup
        if 28 <= c-a < 610 and d-b > 45 and b > 60:
            rim = (a+c)//2, round(b+.10*(d-b))
    return Room(view, dental, cup, faucet, lever, drain, rim)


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


def _cup_detail(view, cup, rim):
    """Frame a distant holder more tightly while retaining its real surroundings."""
    if not rim or not cup:
        return view, rim
    a, b, c, d = cup
    x, y = rim
    if not (a <= x <= c and b <= y <= d and c-a < 150 and y < 480):
        return view, rim
    # Cap at 1.8x. Crop the background before placing the sharp foreground.
    side = max(568, round(SIDE*(c-a)/150))
    left = max(0, min(SIDE-side, x-side//2))
    top = max(0, min(SIDE-side, y-side//2))
    detail = view.crop((left, top, left+side, top+side))
    return (detail.resize(view.size, Image.Resampling.LANCZOS),
            (round((x-left)*SIDE/side), round((y-top)*SIDE/side)))


def _return_to_cup(front, mask, rim):
    """Fit the wrist to the nearest frame edge and the handle to the real cup rim."""
    if not rim:
        # Let the bottom edge crop the base if there is no real support in view.
        return _place(front, mask, 1180, (-55, 0))
    cx, cy = rim
    # The handle enters the rim at (34%, 50.5%). Use a separate matte
    # without the stock cup, also for very light or manually recoloured brushes.
    left = cx < SIDE/2
    distance = min(cx, SIDE-cx)
    width = round(max(distance/.65, cy/.505))
    offset = round(cx-(.66 if left else .34)*width), round(cy-.505*width)
    return _place(front, _matte("return"), width, offset, left)


BASIN = {"off", "dry", "soap", "tap", "wet", "wash", "rinse_blue"}


@lru_cache(maxsize=1)
def _lifting_hand():
    """Use the underhand grip in the reviewed example, only for opening."""
    data = (BASE / "series" / "hands.png").read_bytes()
    if hashlib.sha256(data).hexdigest() != "b7b5d48bf5614535dd4683725c90e3fbfc7cf8292b6ec3ad378cab9e01a18cc5":
        raise ValueError("Проверьте фотографии для мытья рук.")
    with Image.open(io.BytesIO(data)) as sheet:
        hand = sheet.crop((0, 0, 511, 511)).convert("RGB")
    # The warm foreground is separated from the grey-blue tap and tiles.
    red, green, blue = cv2.split(np.asarray(hand).astype(np.int16))
    y, x = np.ogrid[:511, :511]
    grip = (x > 257) & (y > 88) & (y < 266) & (red-blue > 25) & (red-green > 11)
    # Exclude highlights from the original mixer below the fingertips.
    grip &= (x > 310) | (y < 139+(x-257)*.75)
    contours, _ = cv2.findContours(grip.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    matte = np.zeros(grip.shape, np.uint8)
    cv2.drawContours(matte, [max(contours, key=cv2.contourArea)], -1, 255, -1)
    matte = cv2.morphologyEx(matte, cv2.MORPH_OPEN, np.ones((4, 4), np.uint8))
    return hand, Image.fromarray(cv2.GaussianBlur(matte, (0, 0), .85))


def _stream(hand, mask, source, spout, end, contact):
    """Follow the projected fall of water. Fade it out at the first contact."""
    x, y = spout
    dx, dy = end
    length = max(1, min(dy, contact, SIDE)-y)
    width = int(np.clip((dy-y)*.095, 18, 43))
    left = min(x, dx)-width
    v, u = np.ogrid[:length, :abs(dx-x)+2*width]
    axis = x+(dx-x)*v/max(1, dy-y)
    offset = (u+left-axis)/width
    jet = cv2.remap(np.asarray(source), (512+offset*48).astype(np.float32),
                    np.broadcast_to(606+v*417/length, offset.shape).astype(np.float32),
                    cv2.INTER_LINEAR)
    progress = v/length
    alpha = np.clip((.56-.08*progress-abs(offset))*9, 0, 1)
    alpha *= np.minimum(1, (1-progress)*10)*(.91-.22*progress)
    layer = Image.fromarray((alpha*255).astype(np.uint8))
    # Preserve the original mask outside the stream, including skin and foam.
    water = Image.fromarray(jet)
    water.putalpha(layer)
    hand.putalpha(mask)
    hand.alpha_composite(water, dest=(left, y))
    return hand.convert("RGB"), hand.getchannel("A")


def _at_basin(front, name, room):
    """Match the contact point in each library image to the same fixed spout."""
    x, y = room.faucet
    dx, dy = room.drain or (x, min(990, y+365))
    contact = dy
    if name in ("off", "tap"):
        lx, ly = room.lever or (x, max(45, y-150))
        left = lx < SIDE*.43
        if name == "off":
            width = round(max(650, (lx if left else SIDE-lx)/.54))
            offset = round(lx-(.55 if left else .45)*width), round(ly-.20*width)
            return _place(front, _matte("off_hit"), width, offset, left)
        width = round(max(740, (lx if left else SIDE-lx)/.44))
        offset = round(lx-(.45 if left else .55)*width), round(ly-.247*width)
        hand, alpha = _place(*_lifting_hand(), width, offset, left)
    elif name == "rinse_blue":
        cx, cy = round(x+.48*(dx-x)), round(y+.48*(dy-y))
        left = cx < SIDE*.40
        width = round(max(728, (cx if left else SIDE-cx)/.54))
        offset = round(cx-(.55 if left else .45)*width), round(cy-.55*width)
        hand, alpha = _place(front, _matte("rinse_blue_hit"), width, offset, left)
        contact = cy+round(width*.045)
    else:
        mask = _matte(name + "_hit")
        if name in ("soap", "dry"):
            # These photographs continue past the left or both side edges.
            return _place(front, mask, SIDE, (0, 92 if name == "soap" else 85))
        # Keep the wrists in the frame and leave the outline of the sink visible.
        width = round(np.clip((SIDE-y)/.585, 680, 1024))
        cx = round(x+.55*(dx-x))
        top = max(SIDE-width, round(y-.41*width))
        # The original water is visible between the fingers. Join the new
        # stream at the hands, without extending the old one over the vanity.
        opacity = np.array(mask)
        fade = np.linspace(1, 0, 204)[:, None]
        opacity[820:, 420:590] = np.minimum(opacity[820:, 420:590],
            255*np.maximum(fade, np.clip((abs(np.arange(420, 590)-512)-32)/38, 0, 1)))
        mask = Image.fromarray(opacity)
        hand, alpha = _place(front, mask, width, (cx-width//2, top))
        contact = top+round(width*.60)
    return _stream(hand, alpha, front if name == "tap" else verified("tap"),
                   room.faucet, (dx, dy), contact)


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
        if name == "holder_blue":
            view, rim = _cup_detail(view, room.cup, room.rim)
            front, mask = _return_to_cup(front, mask, rim)
        if name == "teeth_model_blue":
            front, mask = _place(front, mask, SIDE, (0, 193))
    if name in BASIN and room.faucet:
        front, mask = _at_basin(front, name, room)
        if name == "soap":
            # Water still runs behind the hands until the tap is closed.
            x, y = room.faucet
            end = room.drain or (x, min(990, y+365))
            view, _ = _stream(view.copy(), Image.new("L", view.size, 255),
                              verified("tap"), room.faucet, end, end[1])
    elif name == "rinse_blue":
        # No known spout. Show a close-up entering from above.
        front, mask = _place(front, mask, 1260, (-169, -98))
    if name == "eyes":
        return Image.fromarray((np.asarray(view)*[.36, .39, .49]).astype(np.uint8))
    if name in DROP:
        down = DROP[name]
        front = front.crop((0, -down, SIDE, SIDE-down))
        mask = mask.crop((0, -down, SIDE, SIDE-down))
    # Keep fine reference details such as the handle and the rim of the cup.
    return Image.composite(front, view, mask).filter(
        ImageFilter.UnsharpMask(radius=1.05, percent=45, threshold=5))
