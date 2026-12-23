import hashlib
import json
from datetime import date, timedelta

from PIL import Image
import pytest

import demo
import family
import generator
import image_gen
import library
import matcher
import privacy
import visuals


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "LIBRARY", tmp_path)
    return tmp_path


def test_safe_defaults_and_normalization(local):
    prefs = family.read()["settings"]
    assert prefs["voice"] == "button" and prefs["calm"]
    assert not prefs["model"] and not prefs["next"]
    family.change("settings", value={"color": "blue", "voice": "off", "large": True})
    saved = family.read()["settings"]
    assert saved["color"] == "blue" and saved["voice"] == "off" and saved["large"]
    assert family.settings({"color": "invalid", "voice": "invalid"}) == family.DEFAULTS


def test_plan_and_favorite_survive_first_save_and_delete(local):
    name = "Почистить зубы"
    old, new = family.key(name), family.key(local / name)
    family.change("plan", value=[old, old, "other"])
    family.change("star", old)
    family.change("resume", old, 2)
    family.change("help", old)
    data = family.change("migrate", old, new)
    assert data["plan"] == [new, "other"]
    assert data["stars"] == [new] and data["resume"] == {new: 2}
    family.change("back", new)
    family.change("complete", new)
    family.change("support", new, "hint")
    summary = family.summary(family.read())
    assert summary["done"] == [new]
    assert summary["notes"] == {new: "hint"}
    assert summary["records"][new] == {"complete": 1, "back": 1, "help": 1}
    assert not family.read()["resume"]
    family.change("support", new, "")
    assert not family.summary(family.read())["notes"]
    result = family.change("remove", new)
    assert result["plan"] == ["other"] and result["stars"] == []
    assert not family.summary(result)["records"]


def test_history_boundaries_and_no_inferred_support(local):
    with pytest.raises(ValueError):
        family.change("support", "a", "alone")
    data = family.read()
    for days in (1, 6, 7, 27, 28):
        day = (date.today() - timedelta(days=days)).isoformat()
        data["history"][day] = {"a": {"complete": 1, "back": 1, "help": 0, "support": "hint"}}
    (local / ".family.json").write_text(json.dumps(data))
    fresh = family.change("complete", "a")
    assert len(fresh["history"]) == 5
    report = family.summary(fresh)
    assert len(report["days"]) == 7 and report["records"]["a"]["complete"] == 3
    assert report["notes"] == {}


@pytest.mark.parametrize("content", ["{", "[]", '{"history":{"wrong":12}}', '{"resume":false}'])
def test_invalid_family_file_preserved(local, content):
    (local / ".family.json").write_text(content)
    assert family.read()["settings"] == family.DEFAULTS
    assert next(local.glob(".family-damaged-*.json")).read_text() == content


@pytest.mark.parametrize("name,color", [("синяя", "blue"), ("розовая", "pink"), ("мятная", "mint")])
@pytest.mark.parametrize("model", [True, False])
def test_brush_series(name, color, model):
    assert visuals.brush_color(name + " щётка") == color
    for step in demo.steps("Почистить зубы"):
        path = visuals.adapt(step, color, model)
        assert ("_model" in path.name) == (model and step["text"] == "Почисти зубы")
        assert visuals.COLORS[color] in step["image_prompt"]
        assert "seafoam" in visuals.context(step)
        assert image_gen.local(step, 123).path == path
        assert not privacy.review_needed(path, step)


def test_all_local_assets_reviewed_and_index_is_faceless():
    assets = {hashlib.sha256(p.read_bytes()).hexdigest(): p.stem
              for p in (matcher.BASE / "cards").glob("*.jpg")}
    assets.update({hashlib.sha256(p.read_bytes()).hexdigest(): "symbol_" + p.stem
                   for p in (matcher.BASE / "symbols").glob("*.jpg")})
    assert assets == privacy.approved()
    for entry in matcher.load_index().values():
        text = entry["image_prompt"].lower()
        assert all(token not in text for token in ("boy", "girl", "child", "face", "portrait"))


def test_setting_in_every_scene():
    items = demo.steps("Помыть руки")
    setting = "Plain aqua tile, white porcelain, amber towel."
    result = generator._parse_steps(json.dumps({"setting": setting, "steps": items}), strict=True)
    assert all(setting in visuals.context(s) for s in result)
    assert visuals.brush_color("апельсиновая кружка") is None


def test_local_model_can_open_and_check_photo():
    with Image.open(matcher.BASE / "cards" / "brush.jpg") as src:
        privacy.inspect_image(src)


def test_unknown_file_needs_review_again_if_bytes_change(local, monkeypatch):
    monkeypatch.setattr(privacy, "detect", lambda im: False)
    path = local / "new.jpg"
    def picture(stem):
        with Image.open(matcher.BASE / "cards" / (stem + ".jpg")) as src:
            src.save(path, quality=88)
    picture("brush")
    assert privacy.review_needed(path, {})
    reviewed = {"reviewed": privacy.inspect_file(path)}
    assert not privacy.review_needed(path, reviewed)
    picture("tap")
    assert privacy.review_needed(path, reviewed)
    monkeypatch.setattr(privacy, "detect", lambda im: True)
    picture("paste")
    with pytest.raises(privacy.UnsafeFrame):
        privacy.inspect_file(path)


def test_detector_failure_blocks_unknown_image(monkeypatch):
    def failed(image):
        raise OSError()
    monkeypatch.setattr(privacy, "detect", failed)
    with pytest.raises(privacy.UnsafeFrame, match="проверить"):
        privacy.inspect_image(Image.new("RGB", (1024, 1024)))


def test_detected_face_never_enters_generation_cache(local, monkeypatch):
    monkeypatch.setattr(privacy, "detect", lambda im: True)
    monkeypatch.setattr(image_gen, "CACHE_DIR", local)
    monkeypatch.setattr(image_gen.time, "sleep", lambda _: None)
    monkeypatch.setenv("HF_TOKEN", "mock")
    monkeypatch.setenv("VISION_MODEL", "mock")
    monkeypatch.delenv("POLLINATIONS_API_KEY", raising=False)
    raw = (matcher.BASE / "cards" / "tap.jpg").read_bytes()
    monkeypatch.setattr(image_gen, "_generate_hf", lambda *args: raw)
    step = demo.steps("Почистить зубы")[0]
    result = image_gen.generate_step_image(step, 1)
    assert result.source == "local" and result.path.stem == "brush"
    assert not any(local.iterdir())
