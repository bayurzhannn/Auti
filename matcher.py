"""Tag-based illustration lookup for NeuroStep."""
import json
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).parent / "illustrations"


@lru_cache(maxsize=1)
def load_index() -> dict:
    idx_path = BASE / "index.json"
    if not idx_path.exists():
        return {}
    return json.loads(idx_path.read_text(encoding="utf-8"))


def match_illustration(tags: list[str]) -> Path:
    """Return best-matching illustration Path, or placeholder.png."""
    placeholder = BASE / "placeholder.png"
    if not tags:
        return placeholder
    index = load_index()
    tags_lower = [t.lower() for t in tags]
    best_slug, best_score = None, 0
    for slug, entry in index.items():
        entry_tags = [t.lower() for t in entry.get("tags", [])]
        score = sum(1 for t in tags_lower if t in entry_tags)
        if score > best_score:
            best_score, best_slug = score, slug
    if best_slug and best_score > 0:
        candidate = BASE / index[best_slug]["file"]
        if candidate.exists():
            return candidate
    return placeholder
