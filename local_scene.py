"""Fast, offline adaptation of reviewed photographs. No generative service or uploads."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

import privacy
from matcher import BASE, load_index


@dataclass(frozen=True)
class Materials:
    strip: np.ndarray
    accent: tuple | None
    ambient: tuple


def materials(rgb, boxes):
    # Estimate a surface from the upper part of the scene. Blur the sampled texture
    # to exclude legible labels, faces in the background and distracting details.
    h, w = rgb.shape[:2]
    strip = rgb[:max(1, int(h*.22))]
    small = cv2.resize(strip, (96, 32), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 1.4)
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
    return Materials(small, accent, tuple(ambient))


BATH = {"tap", "wet", "soap", "wash", "off", "dry", "wc", "rise", "wc_end", "flush"}
# Each mask applies only to the reviewed object for that activity.
BANDS = {
    **dict.fromkeys(("bag", "zip", "book", "notes", "case"), (78, 103, 68)),
    **dict.fromkeys(("coat", "coat_zip", "cap", "boots", "mittens", "dry"), (15, 28, 132)),
    **dict.fromkeys(("water", "close", "lid"), (96, 130, 105)),
    **dict.fromkeys(("pull", "smooth", "cover", "eyes", "pajamas", "lie"), (77, 103, 44)),
    **dict.fromkeys(("spoon", "scoop", "eat", "drink", "clear", "table_seat"), (73, 96, 35)),
    **dict.fromkeys(("clinic", "knock", "wave"), (95, 117, 38)),
}


def verified(key):
    path = BASE / load_index()[key]["file"]
    if privacy.approved().get(privacy.inspect_file(path)) != key:
        raise ValueError("Карточка изменилась. Проверьте библиотеку.")
    with Image.open(path) as im:
        return im.convert("RGB")


def backdrop(source, original, material, *, dental=False):
    # Project the same wall sample into the tile area. The foreground, skin, tap,
    # water, soap, clothing, and other non-tile details retain their original contours.
    rgb = np.asarray(original)
    h, s, v = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV))
    y = np.arange(rgb.shape[0])[:, None]
    mask = (h >= 29) & (h <= 91) & (s >= 9) & (s < 95) & (v > 70)
    if dental:
        mask &= y < 580
    if mask.sum() < 2500:
        return source
    strip = material.strip.astype(np.float32)
    middle = np.array(material.ambient, np.float32)
    # Reduce the effect of shadows or foreground objects at the edge of a phone photo.
    surface = np.clip(middle, 64, 228) + np.clip(strip - middle, -42, 42)
    texture = cv2.resize(surface, (rgb.shape[1], rgb.shape[0]//2), interpolation=cv2.INTER_CUBIC)
    texture = np.vstack((texture, texture[::-1]))
    relight = (v.astype(np.float32)-np.median(v[mask]))*.64
    target = texture + relight[:, :, None]
    # Soften the transition near fixtures while keeping the subject sharp.
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (23, 23)))
    soft = cv2.resize(mask.astype(np.float32), (256, 256), interpolation=cv2.INTER_AREA)
    soft = cv2.GaussianBlur(soft, (0, 0), 5.5)
    weight = cv2.resize(soft, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)*.89
    weight *= np.clip((114-s.astype(np.float32))/40, 0, 1)
    weight = weight[:, :, None]
    base = np.asarray(source, np.float32)
    result = base + (target - base)*weight
    return Image.fromarray(np.clip(result, 0, 255).astype(np.uint8))


def adapt(key, material):
    image = verified(key)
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
    return backdrop(photo, image, material) if key in BATH else photo
