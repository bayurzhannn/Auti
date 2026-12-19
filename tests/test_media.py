"""Offline media tests. The artificial frames contain only colored circles."""
import base64
from io import BytesIO

from PIL import Image, ImageDraw
import pytest

import clips
import demo
import family
import image_gen
import library
import matcher
import privacy
import visuals


def encode(data):
    return base64.b64encode(data).decode("ascii")


def fixture_frames():
    for x in (85, 118, 150, 121):
        tile = Image.new("RGB", clips.SIZE, "#f0f5ee")
        ImageDraw.Draw(tile).ellipse((x, 155, x + 132, 287), fill="#157966")
        yield tile


def gif(frames=None, delay=250):
    stream = BytesIO()
    frames = frames or list(fixture_frames())
    frames[0].save(stream, "GIF", save_all=True, append_images=frames[1:],
                   loop=0, duration=delay)
    return {"gif": encode(stream.getvalue())}


def video():
    samples = []
    for tile in fixture_frames():
        stream = BytesIO()
        tile.save(stream, "JPEG")
        samples.append(encode(stream.getvalue()))
    return {"frames": samples, "duration": 500}


@pytest.mark.parametrize("make", [gif, video])
def test_check_all_displayed_frames_and_detect_replaced_file(tmp_path, monkeypatch, make):
    seen = []
    monkeypatch.setattr(privacy, "detect", lambda im: seen.append(im.size))
    still, clip, digest = clips.prepare(make(), tmp_path)
    assert len(seen) == 5  # four displayed frames and one poster
    assert privacy.review_needed(still, {})
    assert clips.uri(clip, {"clip": digest}).startswith("data:image/webp;base64,")
    with Image.open(clip) as im:
        assert im.n_frames == 4 and im.info["loop"] == 0
    clip.write_bytes(b"replaced")
    with pytest.raises(ValueError):
        clips.checked_bytes(clip, digest)


def test_reject_face_in_later_frame_and_clean_up(tmp_path, monkeypatch):
    checks = iter([False, False, True])
    monkeypatch.setattr(privacy, "detect", lambda image: next(checks))
    with pytest.raises(privacy.UnsafeFrame):
        clips.prepare(gif(), tmp_path)
    assert not list(tmp_path.iterdir())


def test_reject_flash_including_loop_seam(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "detect", lambda image: False)
    frames = [Image.new("RGB", (150, 150), (v, v, v)) for v in [40, 80, 120, 160]]
    with pytest.raises(ValueError, match="смена света"):
        clips.prepare(gif(frames), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("data", [{"gif": "bad"}, {"gif": "aGVsbG8="}, {"duration": 10, "frames": []},
                                  {"duration": 6001, "frames": ["a", "b"]}, gif(delay=1700)])
def test_invalid_clip_is_not_retained(tmp_path, data):
    with pytest.raises(ValueError):
        clips.prepare(data, tmp_path)
    assert not list(tmp_path.iterdir())


def test_reorder_and_remove_video_atomically(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "LIBRARY", tmp_path / "tasks")
    monkeypatch.setattr(privacy, "detect", lambda image: False)
    still, clip, digest = clips.prepare(gif(), tmp_path)
    items = demo.steps("Почистить зубы")[:2]
    items[0].update(clip=digest, source="upload")
    photo = image_gen.local(items[1], 1).path
    task = library.save_task("Тест", items, [still, photo], clips=[clip, None])
    paths = [task / "step_2.jpg", task / "step_1.jpg"]
    library.save_task("Тест", items[::-1], paths, task, [None, task / "step_1.webp"])
    assert not (task / "step_1.webp").exists()
    assert (task / "step_2.webp").read_bytes() == clip.read_bytes()
    clip.write_bytes(b"changed")
    with pytest.raises(ValueError):
        library.save_task("Тест", items[::-1], paths[::-1], task, [None, clip])
    assert (task / "step_2.webp").exists()
    items[0].pop("clip")
    library.save_task("Тест", items[::-1], paths[::-1], task)
    assert not list(task.glob("*.webp"))


@pytest.mark.parametrize("title", demo.QUESTS)
def test_symbols_preserve_custom_photos_and_cover_each_offline_step(title):
    for step in demo.steps(title):
        photo = image_gen.local(step, 1).path
        symbol = visuals.symbol_for(photo, step)
        assert symbol.stem == photo.stem
        assert symbol.parent == matcher.BASE / "symbols"
        assert not privacy.review_needed(symbol, {})
        assert visuals.symbol_for(photo, dict(step, source="upload")) is None


def test_model_has_abstract_tooth_option_and_same_color():
    step = demo.steps("Почистить зубы")[2]
    for key in family.COLORS:
        photo = visuals.adapt(step, key, True)
        symbol = visuals.symbol_for(photo, step)
        assert symbol.stem == visuals.card_id("teeth", key, False)


def test_quiet_preferences_and_rewards():
    assert family.settings({})["calm"] and not family.settings({})["next"]
    assert not family.settings({})["symbols"]
    for reward in ("plain", "check", "star"):
        prefs = family.settings({"reward": reward, "symbols": True, "voice": "off"})
        assert prefs["reward"] == reward and prefs["symbols"] and prefs["voice"] == "off"
    assert family.settings({"reward": "invalid"})["reward"] == "star"
