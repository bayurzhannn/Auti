"""One reference photo, isolated library and no live services."""
import base64
import hashlib
import io
import json
import time
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.error import HTTPError

import cv2
import numpy as np
import pytest
from PIL import Image

import demo
import family
import library
import offline
import privacy
import reference as ref
import visuals
from common import BASE_DIR
from photo_draft import Draft


TEETH = demo.steps("Почистить зубы")
HOME = (BASE_DIR / "static/room.png").read_bytes()
COLORS = {"brush": "#138d75", "cup": "#b7688c", "wall": "#a3bbaa"}


@pytest.fixture(autouse=True)
def local_only(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "LIBRARY", tmp_path / "library")
    monkeypatch.setenv("REFERENCE_CLOUD_ENABLED", "false")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(ref.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("unexpected network access"))


@pytest.fixture(scope="module")
def scene():
    return ref.analyse(base64.b64encode(HOME).decode())


def finish(draft, pool):
    deadline = time.monotonic() + 20
    while draft.phase in ("analysis", "render"):
        assert time.monotonic() < deadline
        draft.poll(pool)
        time.sleep(.005)


def test_detect_and_sample(scene, monkeypatch):
    assert scene.detected_brush and "стакан" in scene.found
    assert 94 < ref.hsv_color(scene.colors["brush"])[0] < 136
    assert 10 < ref.hsv_color(scene.colors["cup"])[0] < 34
    assert not Image.open(io.BytesIO(scene.photo)).getexif()
    monkeypatch.setattr(ref, "locate", lambda *_: (_ for _ in ()).throw(OSError()))
    manual = ref.analyse(base64.b64encode(HOME).decode())
    assert not manual.detected_brush and not manual.found
    assert ref.palette(manual.colors)


def test_photo_exif_stripped_and_orientation_respected():
    im = Image.open(io.BytesIO(HOME)).resize((640, 360))
    meta = Image.Exif()
    meta[274], meta[315] = 6, "private author"
    stream = io.BytesIO()
    im.save(stream, "JPEG", exif=meta)
    raw = ref.read_photo(base64.b64encode(stream.getvalue()).decode())
    assert Image.open(io.BytesIO(raw)).size == (360, 640)
    assert b"private author" not in raw


@pytest.mark.parametrize("bad", [None, "", "%%%", "YWJj", "data:image/png;base64,aaa"])
def test_unreadable(bad):
    with pytest.raises(ValueError):
        ref.read_photo(bad)


def test_photo_and_results_undergo_face_check(monkeypatch, scene):
    monkeypatch.setattr(privacy, "detect", lambda im: True)
    with pytest.raises(privacy.UnsafeFrame):
        ref.analyse(base64.b64encode(HOME).decode())
    with pytest.raises(privacy.UnsafeFrame):
        ref.render(scene, TEETH[0], "colors", COLORS)
    with pytest.raises(ValueError):
        ref.palette(dict(COLORS, cup="#ff0000;"))


def test_modes_and_original_scene(scene):
    assert ref.options(TEETH) == ["colors", "home"]
    assert ref.options([{"text": "Сделай другую задачу"}]) == []
    for title in demo.QUESTS:
        assert "home" in ref.options(demo.steps(title))
    steps = demo.steps("Помыть руки")
    assert ref.options(steps) == ["home"]
    a, b = (np.asarray(Image.open(io.BytesIO(ref.render(scene, step, "home", COLORS)))) for step in steps[:2])
    assert np.array_equal(a[:565], b[:565])
    assert np.count_nonzero(a[600:] != b[600:]) > 5000


def test_all_steps_same_color_and_commit_only_after_review(scene):
    original = library.save_task("Почистить зубы", TEETH)
    before = (original / "steps.json").read_bytes()
    draft = Draft(True, scene)
    with ThreadPoolExecutor(2) as pool:
        draft.begin(TEETH, dict(mode="colors", colors=COLORS), pool)
        finish(draft, pool)
    assert not draft.errors and len(draft.frames) == 5
    assert library.list_tasks() == [original]
    for i, data in draft.frames.items():
        rgb = np.asarray(Image.open(io.BytesIO(data)))
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        assert hsv.shape[:2] == (1024, 1024)
        for field in ("brush", "cup"):
            near = np.abs(hsv[:, :, 0] - ref.hsv_color(COLORS[field])[0]) < 7
            match = near & (hsv[:, :, 1] > 80)
            assert match.sum() > 4000
            if field == "cup" and ref.card(TEETH[i]) == "rinse":
                assert match[533:595, :115].sum() > 1500
    with pytest.raises(ValueError):
        draft.commit("Почистить зубы", TEETH, {}, {}, False)
    assert library.list_tasks() == [original]
    path = draft.commit("Почистить зубы", TEETH, {}, {}, True)
    assert path != original and (original / "steps.json").read_bytes() == before
    _, items = library.load_task(path)
    assert len(items) == 5 and len(list(path.iterdir())) == 6
    for n, item in enumerate(items, 1):
        assert item["source"] == "reference" and not privacy.review_needed(path / f"step_{n}.jpg", item)
        assert item["reviewed"] == hashlib.sha256(draft.frames[n-1]).hexdigest()
    assert not any(p.read_bytes() == scene.photo for p in path.iterdir())


def test_preserve_own_frames():
    rows = [dict(TEETH[0], source="upload"), dict(TEETH[1], clip="123"),
            dict(TEETH[2], source="reference"), TEETH[3]]
    assert Draft.targets(rows) == {3: TEETH[3]}


def cloud(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "mock")
    monkeypatch.setenv("REFERENCE_CLOUD_ENABLED", "true")


def test_consent_and_partial_retry(monkeypatch, scene):
    draft = Draft(True, scene)
    event = dict(mode="cloud", colors=COLORS, consent=True)
    requests = []
    failed = TEETH[1]["text"]

    def edit(payload):
        requests.append(payload)
        if failed in payload["prompt"] and sum(failed in r["prompt"] for r in requests) == 1:
            raise TimeoutError()
        return visuals.dental_file("rinse", "blue", False).read_bytes()

    monkeypatch.setattr(ref, "edit_api", edit)
    with ThreadPoolExecutor(2) as pool:
        with pytest.raises(ValueError):
            draft.begin(TEETH, event, pool)
        cloud(monkeypatch)
        with pytest.raises(ValueError):
            draft.begin(TEETH, dict(event, consent="true"), pool)
        with pytest.raises(ValueError):
            ref.render(scene, TEETH[0], "cloud", COLORS, False)
        assert not requests
        draft.begin(TEETH, event, pool)
        finish(draft, pool)
        assert len(requests) == 5 and list(draft.errors) == [1] and not draft.consent
        with pytest.raises(ValueError):
            draft.commit("Новая копия", TEETH, {}, {}, True)
        assert not library.LIBRARY.exists()
        with pytest.raises(ValueError):
            draft.begin(TEETH, {}, pool, retry=True)
        draft.begin(TEETH, event, pool, retry=True)
        finish(draft, pool)
        assert len(requests) == 6 and failed in requests[-1]["prompt"]
        assert len(draft.frames) == 5 and not draft.errors
        for request in requests:
            assert request["images"] == [{"image_url": ref.photo_uri(scene.photo)}]
            assert all(value in request["prompt"] for value in COLORS.values())
            assert "mock" not in json.dumps(request)


def test_rate_limit_stops_pending(monkeypatch, scene):
    cloud(monkeypatch)
    calls = []

    def limited(*args):
        calls.append(1)
        raise HTTPError("example.invalid", 429, "limit", {}, None)

    monkeypatch.setattr(ref, "edit_api", limited)
    draft = Draft(True, scene)
    with ThreadPoolExecutor(2) as pool:
        draft.begin(TEETH, dict(mode="cloud", colors=COLORS, consent=True), pool)
        finish(draft, pool)
    assert len(calls) == 2 and len(draft.errors) == 5 and not draft.pending


def test_deadline_and_cancel(scene):
    hanging = Future()
    draft = Draft(True, scene, jobs={0: hanging}, pending=list(enumerate(TEETH))[1:],
                  phase="render", until=0)
    draft.poll(None)
    assert hanging.cancelled() and draft.phase == "review" and len(draft.errors) == 5
    draft.phase, draft.jobs = "analysis", {"analysis": Future()}
    with pytest.raises(ValueError):
        draft.poll(None)
    assert draft.phase == "setup" and not draft.jobs


def test_standalone_excludes_settings_and_escapes_markup():
    text = "</script><script>throw Error(0)</script>"
    prefs = dict(family.DEFAULTS, private="secret-token")
    file = offline.bundle([dict(text=text, image="data:image/jpeg;base64,")], prefs, "off").decode()
    assert "default-src 'none'" in file
    assert "secret-token" not in file and text not in file
    data = json.loads(file.split('id="routine">')[1].split("</script>")[0])
    assert data["steps"][0]["text"] == text and not data["voice"]
