"""Fast, offline adaptation of reviewed photographs. No generative service or uploads."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

import room_photo


@dataclass(frozen=True)
class Materials:
    room: room_photo.Room
    accent: tuple | None
    ambient: tuple


def materials(rgb, boxes):
    room = room_photo.prepare(rgb, boxes)
    strip = rgb[:max(1, int(rgb.shape[0]*.22))]
    small = cv2.resize(strip, (96, 32), interpolation=cv2.INTER_AREA)
    ambient = np.median(small.reshape(-1, 3), axis=0)
    # Prefer an identified backpack or bowl, otherwise sample the salient colour.
    area = rgb
    for kind in (24, 45):
        # Above a sink, a soap dish is easily classified as a breakfast bowl.
        if kind in boxes and 71 not in boxes:
            x, y, r, b = boxes[kind]
            area = rgb[y:b, x:r]
            break
    reduced = cv2.resize(area, (120, 120), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(reduced, cv2.COLOR_RGB2HSV)
    good = (hsv[:, :, 1] > 76) & (hsv[:, :, 2] > 42)
    accent = None
    # A warm wooden shelf can cover more pixels than the towel, backpack or cup.
    # Prefer a clearly saturated object over low-chroma wood and pale wall tiles.
    vivid = good & (hsv[:, :, 1] > 122)
    if vivid.sum() > 220:
        good = vivid
    if good.sum() >= 165:
        pixels = hsv[good].astype(np.float32)
        hues = pixels[:, 0].astype(int)
        scores = np.bincount(hues, weights=pixels[:, 1]**2, minlength=180)
        hue = sum(np.roll(scores, k) for k in range(-5, 6)).argmax()
        delta = np.abs(hues-hue)
        _, sat, light = np.median(pixels[np.minimum(delta, 180-delta) < 7], axis=0)
        accent = (int(hue), int(sat), int(light))
    return Materials(room, accent, tuple(ambient))


# Each mask applies only to the reviewed object for that activity.
BANDS = {
    **dict.fromkeys(("bag", "zip", "book", "notes", "case"), (78, 103, 68)),
    **dict.fromkeys(("coat", "coat_zip", "cap", "boots", "mittens", "dry"), (15, 28, 132)),
    **dict.fromkeys(("water", "close", "lid"), (96, 130, 105)),
    **dict.fromkeys(("pull", "smooth", "cover", "eyes", "pajamas", "lie"), (77, 103, 44)),
    **dict.fromkeys(("spoon", "scoop", "eat", "drink", "clear", "table_seat"), (73, 96, 35)),
    **dict.fromkeys(("clinic", "knock", "wave"), (95, 117, 38)),
}


def adapt(key, material):
    if room_photo.uses_pose(material.room, key):
        return room_photo.compose(material.room, None, key, accent=material.accent)
    image = room_photo.verified(key)
    rgb = np.asarray(image)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue, sat, value = cv2.split(hsv)
    base = rgb.astype(np.float32)
    # Neutral surfaces are adjusted gently, avoiding skin and preserving contrast.
    light = np.array(material.ambient, np.float32)
    delta = np.clip(light-light.mean(), -42, 42) * .48
    delta += np.clip((light.mean()-150)*.14, -14, 12)
    influence = np.clip((74-sat.astype(np.float32))/58, 0, 1)
    base += influence[:, :, None] * delta
    if key in BANDS and material.accent:
        a, b, threshold = BANDS[key]
        mask = (hue >= a) & (hue <= b) & (sat >= threshold) & (value > 20)
        if mask.sum() > 480:
            new_hue, new_sat, new_val = material.accent
            hsv[:, :, 0] = new_hue
            hsv[:, :, 1] = np.clip(sat.astype(np.float32)*min(210, new_sat)/max(1, np.median(sat[mask])), 0, 230)
            hsv[:, :, 2] = np.clip(value.astype(np.float32)+np.clip((new_val-np.median(value[mask]))*.45, -43, 43), 8, 254)
            shade = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
            alpha = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 1.75)[:, :, None]
            base += alpha*(shade-base)
    photo = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
    if key.startswith(("car", "laundry", "draw")):
        return photo
    return room_photo.compose(material.room, photo, key, accent=material.accent)
