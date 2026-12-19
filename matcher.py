"""Prefer exact captions. A shared verb alone must never select an object."""
import hashlib
import json
from functools import lru_cache

from PIL import Image

from common import BASE_DIR, failure, log
from validation import forms

BASE = BASE_DIR / "illustrations"
PLACEHOLDER = BASE / "placeholder.png"


@lru_cache(maxsize=1)
def load_index() -> dict:
    try:
        return json.loads((BASE / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        failure("index", exc)
        return {}


@lru_cache(maxsize=1)
def legacy_cards():
    return json.loads((BASE / "legacy.json").read_text(encoding="utf8"))


def saved_picture(path):
    """Substitute only known demo JPEGs from the original release. Never overwrite user files."""
    if not path.is_file():
        return path
    with path.open("rb") as stream:
        key = legacy_cards().get(hashlib.file_digest(stream, "sha256").hexdigest())
    if key in load_index():
        photo = BASE / load_index()[key]["file"]
        if photo.is_file() and photo != path:
            return photo
    return path


def normalized(text):
    return text.lower().strip(" .!").replace("ё", "е")


def lemmas(words):
    return {normalized(forms(t)[0].normal_form) for t in words if isinstance(t, str) and t}


def match_illustration(tags: list[str], text=""):
    key = normalized(text)
    entries = list(load_index().values())
    exact = [e for e in entries if key and key == normalized(e.get("text", ""))]
    if not exact:
        wanted = lemmas(tags or key.split())
        ranked = []
        for entry in entries:
            shared = lemmas(entry["tags"]) & wanted
            if len(shared) >= 2 and any(forms(t)[0].tag.POS == "NOUN" for t in shared):
                ranked.append((len(shared), entry))
        exact = [e for _, e in sorted(ranked, key=lambda pair: -pair[0])]
    for entry in exact:
        path = BASE / entry["file"]
        try:
            with Image.open(path) as im:
                im.verify()
            return path
        except (OSError, ValueError, SyntaxError) as exc:
            failure("local image", exc)
    log.info("No matching local illustration, using placeholder")
    return PLACEHOLDER
