"""Offline examples use the same step schema and image pipeline as generated quests."""
import json
from matcher import BASE, load_index, normalized

QUESTS = json.loads((BASE / "quests.json").read_text(encoding="utf8"))
ALIASES = {"одеться": "Одеться на улицу", "мыть руки": "Помыть руки",
           "заправить постель": "Заправить кровать", "чистить зубы": "Почистить зубы"}


def find(text):
    key = normalized(text)
    return ALIASES.get(key) or next((q for q in QUESTS if normalized(q) == key), None)


def steps(title):
    return [{k: v for k, v in load_index()[id].items() if k != "file"} for id in QUESTS[title]]
