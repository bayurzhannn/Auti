import json
import pytest
from generator import _parse_steps


def test_parse_valid_json():
    raw = json.dumps({"steps": [
        {"text": "Возьми щётку", "tags": ["щётка", "рука"]},
        {"text": "Нанеси пасту", "tags": ["паста"]},
        {"text": "Чисти зубы", "tags": ["зубы", "чистить"]},
        {"text": "Прополощи рот", "tags": ["вода", "рот"]},
        {"text": "Вытри рот", "tags": ["полотенце", "вытереть"]},
    ]})
    steps = _parse_steps(raw)
    assert len(steps) == 5
    assert steps[0]["text"] == "Возьми щётку"
    assert "щётка" in steps[0]["tags"]


def test_parse_requires_tags_key():
    raw = json.dumps({"steps": [
        {"text": "Шаг 1", "prompt": "old sdxl format"},
        {"text": "Шаг 2", "prompt": "old"},
        {"text": "Шаг 3", "prompt": "old"},
        {"text": "Шаг 4", "prompt": "old"},
        {"text": "Шаг 5", "prompt": "old"},
    ]})
    with pytest.raises((ValueError, KeyError)):
        _parse_steps(raw)


def test_parse_strips_whitespace():
    raw = json.dumps({"steps": [
        {"text": "  Возьми  ", "tags": [" рука "]},
        {"text": "Шаг 2", "tags": ["a"]},
        {"text": "Шаг 3", "tags": ["b"]},
        {"text": "Шаг 4", "tags": ["c"]},
        {"text": "Шаг 5", "tags": ["d"]},
    ]})
    steps = _parse_steps(raw)
    assert steps[0]["text"] == "Возьми"
    assert steps[0]["tags"][0] == "рука"


def test_parse_no_json_raises():
    with pytest.raises(ValueError, match="JSON"):
        _parse_steps("вот текст без json")


def test_parse_fewer_than_5_raises():
    raw = json.dumps({"steps": [{"text": "Один шаг", "tags": ["a"]}]})
    with pytest.raises(ValueError):
        _parse_steps(raw)
