"""Visual continuity for templates, changed steps and local fallbacks."""
from pathlib import Path
import re

import privacy
from family import COLORS
from matcher import BASE, load_index, normalized

DENTAL = ("brush", "paste", "teeth", "rinse", "holder")
ROOMS = {
    "bath": "White ceramic basin, silver tap, seafoam square tiles, mustard yellow cup.",
    "kitchen": "Light oak tabletop, warm white kitchen, morning light.",
    "room": "Light oak bed, ivory wall, one white pillow and a solid teal quilt.",
    "hall": "Light oak entryway bench and warm ivory wall.",
}


def brush_color(text):
    text = normalized(text)
    for cue, key in [("розов", "pink"), ("син", "blue"), ("голуб", "blue"), ("бирюз", "mint"), ("мятн", "mint")]:
        if re.search(r"\b" + cue, text):
            return key


def dental_id(step):
    return next((key for key in DENTAL if normalized(load_index()[key]["text"]) == normalized(step["text"])), None)


def card_id(key, color, model):
    suffix = "" if color == "mint" else "_" + color
    return ("teeth_model" if key == "teeth" and model else key) + suffix


def dental_file(key, color, model):
    return BASE / "cards" / (card_id(key, color, model) + ".jpg")


def adapt(step, color, model):
    key = dental_id(step)
    if not key:
        return None
    original = load_index()[key]["image_prompt"]
    if key == "teeth" and model:
        original = "The turquoise toothbrush bristles touch a small plastic dental teaching model on the counter."
    step.update(color=color, model=model, room="bath", source="local",
                image_prompt=original.replace("turquoise", COLORS[color]))
    step.pop("reviewed", None)
    return dental_file(key, color, model)


def local_file(path: Path, step):
    if path.stem in DENTAL and step.get("color") in COLORS:
        return dental_file(path.stem, step["color"], bool(step.get("model")))
    return path


def context(step):
    shared = step.get("setting", "")
    place = "" if shared else ROOMS.get(step.get("room"), "")
    color = COLORS.get(step.get("color"))
    brush = f"All toothbrushes have a {color} handle and white bristles." if color else ""
    context = " ".join(part for part in (place, shared, brush) if part)
    return context + " " if context else ""


def symbol_for(photo, step):
    """Only replace verified stock photos. An upload takes priority over a family preset."""
    if not photo or step.get("source") in ("upload", "reference"):
        return None
    name = privacy.approved().get(privacy.inspect_file(photo))
    if not name or name.startswith("symbol_"):
        return None
    name = name.replace("teeth_model", "teeth")
    symbol = BASE / "symbols" / (name + ".jpg")
    if privacy.approved().get(privacy.inspect_file(symbol)) != "symbol_" + name:
        raise ValueError("Не удалось проверить пиктограмму.")
    return symbol
