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
import series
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
    while draft.phase in ("analysis", "render", "unpack", "generate"):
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


def test_only_deliberate_corrections_override_reference(scene):
    assert "#" not in ref.dental_appearance(scene, scene.colors)
    changed = ref.dental_appearance(scene, dict(scene.colors, brush="#884435"))
    assert "#884435" in changed and changed.count("#") == 1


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


def test_no_symbols_in_photo_flow(scene, monkeypatch):
    assert ref.options(TEETH) == ["colors"]
    for title in demo.QUESTS:
        steps = demo.steps(title)
        assert ref.options(steps) in (["quick"], ["colors"])
        instructions = series.prompt(steps)
        assert all(s["text"] in instructions for s in steps)
    with pytest.raises(ValueError):
        ref.render(scene, TEETH[0], "home", COLORS)
    cloud(monkeypatch)
    assert ref.options(TEETH)[0] == "cloud"


@pytest.mark.parametrize("title", series.EXAMPLES)
def test_photo_examples_and_import(title, scene):
    steps = demo.steps(title)
    draft = Draft(True)
    with ThreadPoolExecutor(2) as pool:
        draft.set_sheet(steps, pool, example=title)
        finish(draft, pool)
        assert draft.mode == "example" and draft.scene.photo
        assert draft.phase == "review" and not library.LIBRARY.exists()
        assert len(set(draft.frames.values())) == len(steps)
        source, sheet = series.EXAMPLES[title]
        assert draft.scene.photo == ref.read_photo(base64.b64encode(source.read_bytes()).decode())
        other = Draft(False, scene)
        other.set_sheet(steps, pool, encoded=base64.b64encode(sheet.read_bytes()).decode())
        finish(other, pool)
        assert other.mode == "sheet" and other.frames == draft.frames
        with pytest.raises(ValueError):
            other.commit(title, steps, {}, {}, False)
        result = other.commit(title, steps, {}, {}, True)
        assert all((result / f"step_{i+1}.jpg").read_bytes() == other.frames[i] for i in range(len(steps)))
        for data in other.frames.values():
            assert Image.open(io.BytesIO(data)).size == (1024, 1024)
            assert hashlib.sha256(data).hexdigest() not in privacy.approved()


def test_local_sheet_stays_private_and_requires_review(monkeypatch):
    cloud(monkeypatch)
    title = "Почистить зубы"
    folder = library.LIBRARY / ".drafts" / "teeth"
    folder.mkdir(parents=True)
    (folder / "steps.png").write_bytes(series.EXAMPLES[title][1].read_bytes())
    assert not series.prepared()
    (folder / "room.png").write_bytes(HOME)
    assert list(series.prepared()) == [title] and not library.list_tasks()
    draft = Draft(True)
    with ThreadPoolExecutor(2) as pool:
        with pytest.raises(ValueError):
            draft.set_sheet(TEETH, pool, example="../outside", local=True)
        with pytest.raises(ValueError):
            draft.set_sheet(TEETH[:-1], pool, example=title, local=True)
        draft.set_sheet(TEETH, pool, example=title, local=True)
        finish(draft, pool)
    assert draft.phase == "review" and len(draft.frames) == 5
    assert draft.mode == "prepared" and draft.describe(TEETH)["modes"] == ["colors"]
    with pytest.raises(ValueError):
        draft.commit(title, TEETH, {}, {}, False)
    assert not library.list_tasks()


def test_reject_wrong_aspect_ratio_or_corrupt_sheet(scene):
    draft = Draft(False, scene)
    with ThreadPoolExecutor(2) as pool:
        for content in (b"not an image", (series.ROOT / "sink.png").read_bytes()):
            draft.set_sheet(TEETH, pool, encoded=base64.b64encode(content).decode())
            with pytest.raises(ValueError):
                finish(draft, pool)
            assert draft.phase == "setup" and not draft.frames and draft.scene is scene
    assert not library.LIBRARY.exists()


def test_one_unsafe_cell_blocks_whole_sheet(monkeypatch, scene):
    calls = []
    def detect(im):
        calls.append(im.size)
        return len(calls) == 4
    monkeypatch.setattr(privacy, "detect", detect)
    draft = Draft(False, scene)
    with ThreadPoolExecutor(2) as pool:
        draft.set_sheet(TEETH, pool, encoded=base64.b64encode((series.ROOT / "teeth.png").read_bytes()).decode())
        with pytest.raises(privacy.UnsafeFrame):
            finish(draft, pool)
    assert draft.phase == "setup" and not draft.frames and not library.LIBRARY.exists()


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
            if field == "cup":
                # The cup stays where it was on the original, even in the
                # rinse close-up. The old stock cup was on the far left.
                assert match[500:670, 568:780].sum() > 4000
                assert match[533:595, :115].sum() < 100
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
    monkeypatch.setattr("quality.evaluate", lambda image, text: {"review": "fixture"})
    monkeypatch.setenv("OPENAI_API_KEY", "mock")
    monkeypatch.setenv("REFERENCE_CLOUD_ENABLED", "true")


def test_consent_and_partial_retry(monkeypatch, scene):
    draft = Draft(True, scene)
    event = dict(mode="cloud", colors=COLORS, consent=True)
    requests = []
    failed = TEETH[1]["text"]
    checked = []
    def flag_second_cell(im):
        checked.append(im.size)
        return len(checked) == 3
    monkeypatch.setattr(privacy, "detect", flag_second_cell)

    def edit(payload):
        requests.append(payload)
        if len(requests) == 1:
            assert payload["quality"] == "medium"
            assert payload["size"] == "2304x1536"
            assert all(step["text"] in payload["prompt"] for step in TEETH)
            return (series.ROOT / "teeth.png").read_bytes()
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
        assert len(requests) == 1 and list(draft.errors) == [1] and not draft.consent
        with pytest.raises(ValueError):
            draft.commit("Новая копия", TEETH, {}, {}, True)
        assert not library.LIBRARY.exists()
        with pytest.raises(ValueError):
            draft.begin(TEETH, {}, pool, retry=True)
        draft.begin(TEETH, event, pool, retry=True)
        finish(draft, pool)
        assert len(requests) == 2 and failed in requests[-1]["prompt"]
        assert len(draft.frames) == 5 and not draft.errors
        for request in requests:
            assert request["images"] == [{"image_url": ref.photo_uri(scene.photo)}]
            assert all(value in request["prompt"] for value in COLORS.values())
            assert "mock" not in json.dumps(request)


def test_explicit_detail_for_series_and_single_frame(monkeypatch, scene):
    cloud(monkeypatch)
    requests = []
    def capture(payload):
        requests.append(payload)
        return visuals.dental_file("brush", "blue", False).read_bytes()
    monkeypatch.setattr(ref, "edit_api", capture)
    draft = Draft(True, scene)
    steps = TEETH[:1]
    with ThreadPoolExecutor(2) as pool:
        event = dict(mode="cloud", colors=COLORS, detailed=True)
        with pytest.raises(ValueError):
            draft.begin(steps, event, pool)
        assert not requests
        draft.begin(steps, dict(event, consent=True), pool)
        finish(draft, pool)
        assert draft.describe(steps)["detailed"] and len(draft.frames) == 1
        draft.frames.clear()
        draft.begin(steps, dict(event, consent=True), pool, retry=True)
        finish(draft, pool)
    assert [request["quality"] for request in requests] == ["high", "high"]
    assert len(draft.frames) == 1 and not draft.errors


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
        with pytest.raises(ValueError, match="лимит"):
            finish(draft, pool)
    assert len(calls) == 1 and not draft.frames and not draft.pending
    assert not draft.consent and draft.phase == "setup"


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

def test_no_automatic_retry_after_timeout(monkeypatch, scene):
    cloud(monkeypatch)
    calls = []
    def timeout(payload):
        calls.append(1)
        raise TimeoutError()
    monkeypatch.setattr(ref, "edit_api", timeout)
    draft = Draft(True, scene)
    with ThreadPoolExecutor(2) as pool:
        draft.begin(TEETH, dict(mode="cloud", colors=COLORS, consent=True), pool)
        with pytest.raises(ValueError, match="Нет ответа"):
            finish(draft, pool)
        draft.poll(pool)
    assert calls == [1] and draft.phase == "setup" and not draft.consent and draft.scene is scene


@pytest.mark.parametrize("title", list(demo.QUESTS))
def test_one_photo_to_review_automatically(title, scene):
    steps = demo.steps(title)
    draft = Draft(True)
    with ThreadPoolExecutor(2) as pool:
        finished = Future()
        finished.set_result(scene)
        draft.phase = "analysis"
        draft.jobs["analysis"] = finished
        draft.poll(pool, steps)
        assert draft.phase == "render"
        finish(draft, pool)
    assert draft.phase == "review" and not draft.errors
    assert len(set(draft.frames.values())) == len(steps)
    assert not library.LIBRARY.exists()
    with pytest.raises(ValueError):
        draft.commit(title, steps, {}, {}, False)
    public = draft.describe(steps)
    assert "prompt" not in public and "grid" not in public
    assert all(item["image"].startswith("data:image/jpeg") for item in public["series"])


def test_quick_flow_never_spends_credits_or_sends_without_consent(monkeypatch, scene):
    cloud(monkeypatch)
    called = []
    monkeypatch.setattr(ref, "edit_api", lambda *args: called.append(True))
    finished = Future()
    finished.set_result(scene)
    draft = Draft(True, phase="analysis", jobs={"analysis": finished})
    draft.poll(None, TEETH)
    assert draft.phase == "setup" and not called and not draft.consent
    assert ref.options([{"text":"Неизвестная фраза"}]) == ["cloud"]


def test_personal_background_comes_from_reference(scene):
    other = ref.analyse(base64.b64encode((series.ROOT / "sink.png").read_bytes()).decode())
    step = demo.steps("Помыть руки")[1]
    def frame(sample):
        raw = ref.render(sample, step, "quick", sample.colors)
        return np.asarray(Image.open(io.BytesIO(raw)),dtype=np.float32)
    a,b = frame(scene),frame(other)
    assert np.abs(a[:120,:150]-b[:120,:150]).mean() > 8
    # With a detected sink, the hands move to the real spout and the
    # actual soap dish, towel and countertop survive below the tile area.
    assert other.material.room.faucet
    original = np.asarray(other.material.room.view, dtype=np.float32)
    for region in (np.s_[365:530, :205], np.s_[360:545, 800:], np.s_[590:740, :190]):
        # Compare landmarks at player scale, independent of fine towel fibres.
        def landmark(rgb, region=region):
            return cv2.resize(rgb[region], (32, 32), interpolation=cv2.INTER_AREA)
        assert np.abs(landmark(b)-landmark(original)).mean() < 4


def test_dental_landmarks_survive_every_action(scene):
    source = np.asarray(scene.material.room.view, dtype=np.float32)
    original = scene.photo
    for step in TEETH:
        raw = ref.render(scene, step, "colors", scene.colors)
        result = np.asarray(Image.open(io.BytesIO(raw)), dtype=np.float32)
        # A large portion must be the parent's actual view, including the
        # position of the tile seams and shadow, even when colours are similar.
        unchanged = np.abs(result - source).mean(axis=2) < 5
        assert unchanged.mean() > .40
        assert unchanged[170:360, :100].mean() > .90
    assert original == scene.photo


def test_adjust_spout_and_keep_user_photo_local(scene, monkeypatch):
    cloud(monkeypatch)
    steps = [dict(TEETH[0], source="upload"), TEETH[3]]
    draft = Draft(False, scene, local_only=True)
    assert draft.describe(steps)["modes"] == ["colors"]
    assert draft.describe(steps)["crop"].startswith("data:image/jpeg")
    event = dict(mode="colors", colors=scene.colors, faucet=[416, 382])
    with ThreadPoolExecutor(2) as pool:
        with pytest.raises(ValueError):
            draft.begin(steps, dict(event, mode="cloud", consent=True), pool)
        for bad in ([500], False, [True, 450], [0, 800], [500, 680], ["500", 490]):
            with pytest.raises(ValueError, match="краю"):
                draft.begin(steps, dict(event, faucet=bad), pool)
        draft.begin(steps, event, pool)
        finish(draft, pool)
    assert draft.scene.material.room.faucet == (416, 382)
    assert draft.phase == "review" and set(draft.frames) == {1}
    assert draft.describe(steps)["kept"] == 1
    assert scene.material.room.faucet is None and not library.LIBRARY.exists()


def test_editor_uses_same_clean_photo_without_reencoding(monkeypatch):
    cloud(monkeypatch)
    src = (series.ROOT / "sink.png").read_bytes()
    clean = ref.read_photo(base64.b64encode(src).decode())
    steps = demo.steps("Помыть руки")
    steps[0]["source"] = "upload"
    draft = Draft(False, local_only=True)
    with ThreadPoolExecutor(2) as pool:
        draft.set_photo(None, pool, checked_photo=clean)
        draft.jobs["analysis"].result(timeout=20)
        draft.poll(pool, steps)
        finish(draft, pool)
    assert draft.scene.photo == clean
    assert draft.phase == "review" and draft.mode == "quick"
    assert not draft.errors and set(draft.frames) == set(range(1, 6))
    assert not library.LIBRARY.exists()


def test_one_set_of_markers_and_optional_teaching_model(scene):
    steps = [TEETH[2], TEETH[3], TEETH[4]]
    draft = Draft(False, scene)
    assert set(draft.describe(steps)["points"]) == {"faucet", "drain", "rim"}
    assert "lever" in draft.describe(demo.steps("Помыть руки"))["points"]
    event = dict(mode="colors", colors=scene.colors, faucet=[448, 382], drain=[472, 784],
                 rim=[652, 455], teachingModel=True)
    with ThreadPoolExecutor(2) as pool:
        for invalid in (dict(lever=[460, 472]), dict(drain=[472, 387]), dict(rim=[100, True]),
                        dict(rim=[100, 1100]), dict(faucet=None)):
            with pytest.raises(ValueError):
                draft.begin(steps, event | invalid, pool)
            assert not draft.jobs and draft.scene is scene
        draft.begin(steps, event, pool)
        finish(draft, pool)
    assert draft.scene.material.room.rim == (652, 455)
    assert draft.scene.material.room.drain == (472, 784)
    assert draft.describe(steps)["teachingModel"] and not steps[0].get("model")
    assert draft.frames[0] == ref.render(draft.scene, dict(steps[0], model=True), "colors", scene.colors)
    assert not draft.errors and not library.LIBRARY.exists()


def test_parent_can_resize_from_reference_without_reupload_or_cloud(scene, monkeypatch):
    cloud(monkeypatch)
    steps = [dict(TEETH[1], source="upload"), TEETH[0], TEETH[2]]
    draft = Draft(True, scene)
    with ThreadPoolExecutor(2) as pool:
        draft.begin(steps, dict(mode="colors", colors=COLORS, teachingModel=True), pool)
        finish(draft, pool)
        initial = draft.frames.copy()
        assert set(initial) == {1, 2} and draft.describe(steps)["actionScale"] == 100
        for bad in (True, "82", 82.0, 0, 101, 8000):
            with pytest.raises(ValueError):
                draft.rescale(steps, bad, pool)
        assert draft.frames == initial
        draft.rescale(steps, 82, pool)
        finish(draft, pool)
        assert draft.describe(steps)["actionScale"] == 82
        assert draft.frames[1] != initial[1] and draft.frames[2] != initial[2]
        draft.rescale(steps, 100, pool)
        finish(draft, pool)
        assert draft.frames == initial and draft.scene.photo == scene.photo
        assert not draft.consent and not library.LIBRARY.exists()
        for locked in ("cloud", "prepared", "sheet", "example"):
            draft.mode = locked
            with pytest.raises(ValueError):
                draft.rescale(steps, 118, pool)


def test_missing_faucet_is_disclosed_before_sign_off(scene):
    steps = demo.steps("Помыть руки")
    draft = Draft(True, scene, mode="quick", phase="review")
    public = draft.describe(steps)
    assert "Кран не найден" in public["fallback"]
    assert not public["actionScale"]
    assert not Draft(True, scene, mode="example").describe(steps)["fallback"]


def test_same_colours_different_room_details(scene):
    # Mirror only the background for this test. Median wall colour remains
    # identical and cannot explain any change of the landmarks in the result.
    from dataclasses import replace
    room = scene.material.room
    shifted = replace(room, view=room.view.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    second = replace(scene, material=replace(scene.material, room=shifted))
    for step in demo.steps("Собрать рюкзак"):
        def render(s, step=step):
            data = ref.render(s, step, "quick", s.colors)
            return np.asarray(Image.open(io.BytesIO(data)), dtype=np.float32)
        a, b = render(scene), render(second)
        assert np.abs(a[:100]-b[:100]).mean() > 8
        assert np.abs(a[:100]-b[:100, ::-1]).mean() < 3
