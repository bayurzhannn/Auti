import json
from unittest.mock import patch

import pytest

import generator as g
import image_gen
import library
import templates


def _quest_json(n=5, text="Возьми синюю щётку"):
    return json.dumps({
        "title": "Почистить зубы", "emoji": "🪥",
        "setting": "a bright bathroom with a white round sink",
        "materials": ["щётка", "паста"],
        "steps": [{"text": text, "hint": "", "emoji": "🪥",
                   "scene": "first-person view of a child's right hand taking a blue toothbrush out of a white cup on the sink",
                   "scene_ru": "Рука берёт щётку"} for _ in range(n)],
    }, ensure_ascii=False)


def test_parse_quest_full_format():
    q = g.parse_quest("```json\n" + _quest_json() + "\n```")
    assert q["title"] == "Почистить зубы"
    assert len(q["steps"]) == 5
    assert "blue toothbrush" in q["steps"][0]["scene"]
    assert q["materials"] == ["щётка", "паста"]


def test_parse_quest_too_few_steps():
    with pytest.raises(ValueError):
        g.parse_quest(_quest_json(n=2))


@pytest.mark.parametrize("text,bad", [
    ("Возьми щётку", False),
    ("Аккуратно возьми щётку", True),
    ("Нужно взять щётку", True),
    ("Возьми щётку, открой кран и помой её", True),
    ("Не трогай кран", True),
    ("Попробуй открыть кран", True),
])
def test_step_problems(text, bad):
    assert bool(g.step_problems(text)) is bad


def test_templates_are_clean():
    for tpl in templates.TEMPLATES:
        q = templates.as_quest(tpl)
        assert g.quest_problems(q) == [], tpl["title"]


def test_find_template():
    assert templates.find_template("почистить зубы")["title"] == "Почистить зубы"
    assert templates.find_template("помыть руки перед едой")["title"] == "Помыть руки"
    assert templates.find_template("помыть фрукты") is None


def test_generate_quest_uses_llm():
    with patch.object(g, "_chat", return_value=(_quest_json(), "Groq")):
        q = g.generate_quest("почистить зубы", "синяя щётка")
    assert q["source"] == "Groq"
    assert len(q["steps"]) == 5


def test_generate_quest_repairs_vague_text():
    bad, good = _quest_json(text="Аккуратно и медленно возьми щётку"), _quest_json()
    with patch.object(g, "_chat", side_effect=[(bad, "Groq"), (good, "Groq")]):
        q = g.generate_quest("почистить зубы")
    assert q["steps"][0]["text"] == "Возьми синюю щётку"


def test_generate_quest_falls_back_to_template():
    with patch.object(g, "_chat", side_effect=g.LLMUnavailable("offline")):
        q = g.generate_quest("Почистить зубы")
    assert q["source"] == "template"
    with patch.object(g, "_chat", side_effect=g.LLMUnavailable("offline")):
        with pytest.raises(g.LLMUnavailable):
            g.generate_quest("полить цветок")


def test_prompt_uses_scene_not_dictionary():
    step = templates.TEMPLATES[0]["steps"][1]
    p = image_gen.build_prompt(step, "a bright bathroom")
    assert "pea-sized blob" in p and "bright bathroom" in p and "no text" in p


def test_legacy_prompt_for_old_quests():
    p = image_gen.build_prompt({"text": "Возьми щётку", "tags": ["щётка"]})
    assert "toothbrush" in p


def test_seed_is_stable():
    assert image_gen.seed_for("Почистить зубы") == image_gen.seed_for("Почистить зубы")
    assert image_gen.seed_for("a", 0) != image_gen.seed_for("a", 1)


def test_offline_image_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(image_gen, "CACHE_DIR", tmp_path)
    monkeypatch.setenv("DISABLE_IMAGE_API", "1")
    assert image_gen.generate_step_image({"text": "Возьми щётку", "scene": "x y z"}) is None


def test_make_card(tmp_path):
    p = image_gen.make_card("Возьми синюю зубную щётку", 3, tmp_path / "c.jpg")
    from PIL import Image
    assert Image.open(p).size == (image_gen.IMG_SIZE, image_gen.IMG_SIZE)


def test_library_roundtrip_and_reorder(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "LIBRARY", tmp_path)
    a, b = tmp_path / "a.jpg", tmp_path / "b.jpg"
    a.write_bytes(b"A" * 3000)
    b.write_bytes(b"B" * 3000)
    q = templates.as_quest(templates.TEMPLATES[0])
    q["steps"][0]["image_path"] = str(a)
    q["steps"][1]["image_path"] = str(b)
    qid = library.save_quest(q)
    loaded = library.load_quest(qid)
    assert loaded["steps"][0]["image_path"].endswith("step_1.jpg")
    # меняем первые два шага местами и сохраняем поверх
    loaded["steps"][0], loaded["steps"][1] = loaded["steps"][1], loaded["steps"][0]
    library.save_quest(loaded)
    again = library.load_quest(qid)
    from pathlib import Path
    assert Path(again["steps"][0]["image_path"]).read_bytes()[:1] == b"B"
    assert Path(again["steps"][1]["image_path"]).read_bytes()[:1] == b"A"
    library.record_run(qid)
    assert library.load_quest(qid)["runs"] == 1
    # второй квест с тем же названием не затирает первый
    assert library.save_quest(templates.as_quest(templates.TEMPLATES[0])) != qid
    library.delete_quest(qid)
    assert qid not in [x["id"] for x in library.list_quests()]


def test_library_reads_old_format(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "LIBRARY", tmp_path)
    d = tmp_path / "old"
    d.mkdir()
    (d / "steps.json").write_text(json.dumps(
        {"task": "Старый", "steps": [{"text": "Возьми щётку", "tags": ["щётка"]}]},
        ensure_ascii=False), encoding="utf-8")
    q = library.load_quest("old")
    assert q["title"] == "Старый" and q["steps"][0]["scene"] == ""


# ─────────── Claude и Gemini (без сети: подменяем SDK) ───────────
def test_claude_provider_first_and_request_shape(monkeypatch):
    import types as _t
    import generator as g

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    assert g._providers()[0][0] == "Claude"
    seen = {}

    class FakeMessages:
        def create(self, **kw):
            seen.update(kw)
            return _t.SimpleNamespace(stop_reason="end_turn",
                                      content=[_t.SimpleNamespace(type="text", text='{"ok": 1}')])

    class FakeClient:
        def __init__(self, **kw):
            self.beta = _t.SimpleNamespace(messages=FakeMessages())

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    out = g._claude_chat([{"role": "system", "content": "S"},
                          {"role": "user", "content": "U"}], 0.3)
    assert out == '{"ok": 1}'
    assert seen["system"] == "S" and seen["messages"] == [{"role": "user", "content": "U"}]
    assert seen["model"] == g.CLAUDE_MODEL and "temperature" not in seen
    assert seen["fallbacks"] == "default"


def test_claude_refusal_raises(monkeypatch):
    import types as _t
    import anthropic
    import generator as g

    class FakeClient:
        def __init__(self, **kw):
            self.beta = _t.SimpleNamespace(messages=_t.SimpleNamespace(
                create=lambda **k: _t.SimpleNamespace(stop_reason="refusal", content=[])))

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    with pytest.raises(RuntimeError):
        g._claude_chat([{"role": "user", "content": "U"}], 0.3)


def test_gemini_prompt_mentions_references():
    import image_gen
    p = image_gen.gemini_prompt("child washes hands", has_room=True, has_style=True)
    assert "Image 1 is a photo of the child's real room" in p
    assert "Image 2 is the previous card" in p
    assert "No text" in p


def test_gemini_used_with_room_photo(monkeypatch, tmp_path):
    import io as _io
    from PIL import Image
    import image_gen

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.delenv("DISABLE_IMAGE_API", raising=False)
    monkeypatch.setattr(image_gen, "CACHE_DIR", tmp_path)
    buf = _io.BytesIO()
    Image.new("RGB", (300, 300), (200, 100, 50)).save(buf, "PNG")
    png = buf.getvalue()
    calls = []

    def fake_gemini(prompt, room, ref):
        calls.append((room, ref))
        return png

    monkeypatch.setattr(image_gen, "_generate_gemini", fake_gemini)
    monkeypatch.setattr(image_gen, "_generate_hf", lambda *a: pytest.fail("HF не нужен"))
    room = b"room-bytes"
    p1 = image_gen.generate_step_image({"text": "Открой кран", "scene": "child opens tap"},
                                       room_photo=room)
    p2 = image_gen.generate_step_image({"text": "Открой кран", "scene": "child opens tap"})
    assert p1 and p1.exists() and p2 and p1 != p2  # фото комнаты меняет ключ кэша
    assert calls[0] == (room, None)


def test_library_keeps_room_photo(monkeypatch, tmp_path):
    import library as lib
    monkeypatch.setattr(lib, "LIBRARY", tmp_path)
    q = {"title": "Мыть руки", "steps": [{"text": "Открой кран"}, {"text": "Помой руки"}],
         "room_bytes": b"\xff\xd8room"}
    qid = lib.save_quest(q)
    loaded = lib.load_quest(qid)
    assert loaded["room_path"].endswith("room.jpg")
    loaded["room_removed"] = True
    lib.save_quest(loaded)
    assert lib.load_quest(qid)["room_path"] == ""
