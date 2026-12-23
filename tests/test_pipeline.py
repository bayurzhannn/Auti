import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from PIL import Image

import demo
import generator
import image_gen as art
import library
import matcher
from schedule import schedule_pdf
from validation import validate_step, validate_task


@pytest.fixture
def step():
    return demo.steps("Почистить зубы")[0]


@pytest.fixture
def providers(monkeypatch, tmp_path):
    monkeypatch.setattr(art, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setenv("HF_TOKEN", "mock")
    monkeypatch.setenv("POLLINATIONS_API_KEY", "mock")
    monkeypatch.setenv("VISION_MODEL", "mock")
    monkeypatch.setattr(art.time, "sleep", lambda n: None)
    first = Mock(__name__="hf")
    second = Mock(__name__="pollinations")
    monkeypatch.setattr(art, "_generate_hf", first)
    monkeypatch.setattr(art, "_generate_pollinations", second)
    return first, second


def sample():
    return (matcher.BASE / "cards/brush.jpg").read_bytes()


def test_prompt_and_cache(step, providers, monkeypatch):
    first, second = providers
    first.return_value = Image.open(io.BytesIO(sample()))
    pic = art.generate_step_image(step, 287)
    assert pic.path.is_file()
    assert first.call_args.args[:2] == (art.STYLE + step["image_prompt"], 287)
    second.assert_not_called()
    monkeypatch.delenv("HF_TOKEN")
    monkeypatch.delenv("POLLINATIONS_API_KEY")
    assert art.generate_step_image(step, 287).source == "cache"
    first.assert_called_once()
    assert art._cache_path("a", 1) != art._cache_path("a", 2)
    assert art._cache_path("a", 1) != art._cache_path("b", 1)


def test_invalid_image_retries_with_new_seed(providers, step):
    first, second = providers
    first.side_effect = [b"not an image", sample()]
    result = art.generate_step_image(step, 11)
    assert result.seed == 12 and result.path.is_file()
    assert [call.args[1] for call in first.call_args_list] == [11, 12]
    second.assert_not_called()


def test_secondary_provider_and_damaged_cache(providers, step):
    first, second = providers
    first.side_effect = TimeoutError()
    second.return_value = sample()
    pic = art.generate_step_image(step, 19)
    assert first.call_count == 2
    assert pic.source == "pollinations"
    pic.path.write_bytes(b"bad")
    assert art.generate_step_image(step, 19).source == "pollinations"
    assert second.call_count == 2


@pytest.mark.parametrize("bad", [Image.new("RGB", (512, 512)), Image.new("RGB", (1024, 1024)),
                                 b"broken", b"x" * 5000, sample()[:8000]])
def test_reject_invalid_images(bad):
    with pytest.raises((OSError, ValueError, SyntaxError)):
        art.checked(bad)


def test_both_fail_then_local_or_placeholder(providers, step):
    first, second = providers
    first.side_effect = HTTPError("url", 401, "never echo tokens", None, None)
    second.side_effect = TimeoutError()
    pic = art.generate_step_image(step, 6)
    assert pic.source == "local" and pic.path.name == "brush.jpg"
    assert first.call_count == 1 and second.call_count == 2
    step.update(text="Подними кубик", tags=["кубик", "поднять"])
    missing = art.generate_step_image(step, 6)
    assert missing.path == matcher.PLACEHOLDER and missing.path.exists()


def test_edited_text_requests_new_scene(providers, step, monkeypatch):
    del step["image_prompt"]
    describe = Mock(return_value="A child takes a blue toothbrush.")
    monkeypatch.setattr(generator, "describe", describe)
    providers[0].return_value = sample()
    assert art.generate_step_image(step, 14).prompt == describe.return_value
    describe.assert_called_once_with(step["text"])


@pytest.mark.parametrize("title", demo.QUESTS)
def test_offline_round_trip_without_network(title, tmp_path, monkeypatch, providers):
    monkeypatch.setattr(library, "LIBRARY", tmp_path)
    monkeypatch.delenv("HF_TOKEN")
    monkeypatch.delenv("POLLINATIONS_API_KEY")
    validate_task(title)
    items = demo.steps(title)
    assert generator._parse_steps(json.dumps({"steps": items}), strict=True) == items
    pictures = [art.generate_step_image(s, 73) for s in items]
    assert all(p.source == "local" for p in pictures)
    assert [p.path.stem for p in pictures] == demo.QUESTS[title]
    folder = library.save_task(title, items, [p.path for p in pictures])
    assert library.load_task(folder) == (title, items)
    for n in range(1, len(items)+1):
        assert art.checked((folder / f"step_{n}.jpg").read_bytes()).size == (1024, 1024)
    for provider in providers:
        provider.assert_not_called()


def test_storage_reorder_rename_stats_and_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "LIBRARY", tmp_path)
    steps = demo.steps("Помыть руки")
    files = [art.local(s, 10).path for s in steps]
    folder = library.save_task("Помыть руки", steps, files)
    library.stats(folder, "complete")
    saved = [folder / f"step_{n}.jpg" for n in range(1, len(files)+1)]
    last = saved[-1].read_bytes()
    library.save_task("Мои руки", steps[::-1], saved[::-1], folder)
    assert saved[0].read_bytes() == last
    assert library.stats(folder)["complete"] == 1
    assert library.load_task(folder) == ("Мои руки", steps[::-1])
    with pytest.raises(OSError):
        library.save_task("Неудачная замена", steps, [tmp_path/"missing"]*len(steps), folder)
    assert library.load_task(folder)[0] == "Мои руки"
    library.delete_task(folder)
    assert library.list_tasks() == []


def test_legacy_json(tmp_path):
    (tmp_path / "steps.json").write_text('{"task":"Сон","steps":[{"text":"Ляг"}]}', encoding="utf8")
    assert library.load_task(tmp_path) == ("Сон", [{"text":"Ляг", "tags":[]}])


def test_match_inflection_and_avoid_unrelated_verb():
    assert matcher.match_illustration(["щётку", "взять"]).stem == "brush"
    assert matcher.match_illustration(["положить", "кубик"]) == matcher.PLACEHOLDER
    assert matcher.match_illustration(["КРАН", "закрыть"]).stem == "off"


@pytest.mark.parametrize("text", ["Сломать", "Возьми нож", "Возьми и открой", "Возьми немного воды",
                                  "Сделай как обычно", "возьми cup", "Аккуратно возьми мыло",
                                  "Возьми мыло положи на стол", "Пойди к нему на кухню за большим стаканом"])
def test_step_safety(text):
    with pytest.raises(ValueError):
        validate_step(text)


@pytest.mark.parametrize("task,details", [("", ""),("а"*81, ""),("Вода","х"*241),("Разожги огонь",""),
                                           ("Помой руки","хлором"),("Возьми спички","")])
def test_task_safety(task, details):
    with pytest.raises(ValueError):
        validate_task(task, details)


def test_llm_retries_and_requires_scenes(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY","mock")
    monkeypatch.setattr(generator, "LLM_BACKEND","groq")
    steps = demo.steps("Помыть руки")
    plan = dict(setting="A white sink in a quiet bathroom.", steps=[
        dict(s, safety_note="", final=i == len(steps)-1) for i, s in enumerate(steps)])
    chat = Mock(side_effect=["bad", json.dumps(plan)])
    monkeypatch.setattr(generator, "_chat_groq", chat)
    assert generator.split_task("Помыть руки") == [dict(s, setting=plan["setting"]) for s in plan["steps"]]
    assert chat.call_count == 2
    del steps[1]["image_prompt"]
    with pytest.raises(ValueError):
        generator._parse_steps(json.dumps({"steps":steps}), strict=True)


def test_printable_schedule():
    items = demo.steps("Лечь спать")
    pdf = schedule_pdf("Сон", [s["text"] for s in items], [art.local(s, 7).path for s in items])
    assert pdf.startswith(b"%PDF")


def test_llm_error_never_leaks_token(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "private-example")
    monkeypatch.setattr(generator, "LLM_BACKEND", "groq")
    chat = Mock(side_effect=HTTPError("url", 401, "private-example", None, None))
    monkeypatch.setattr(generator, "_chat_groq", chat)
    with pytest.raises(RuntimeError, match="ключ") as info:
        generator.split_task("Помыть руки")
    assert "private-example" not in str(info.value)
    chat.assert_called_once()


def test_hf_request_fields(monkeypatch):
    import huggingface_hub
    client = Mock()
    monkeypatch.setenv("HF_TOKEN", "mock")
    monkeypatch.setattr(huggingface_hub, "InferenceClient", client)
    art._generate_hf("a scene", 12, 8)
    args = client.return_value.text_to_image.call_args
    assert args.kwargs["width"] == args.kwargs["height"] == 1024
    assert args.kwargs["seed"] == 12 and client.call_args.kwargs["timeout"] == 8


def test_pollinations_auth_not_in_url(monkeypatch):
    import urllib.request
    from unittest.mock import MagicMock
    urlopen = MagicMock()
    monkeypatch.setenv("POLLINATIONS_API_KEY", "private-example")
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    art._generate_pollinations("blue brush", 8, 6)
    request = urlopen.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer private-example"
    assert "private-example" not in request.full_url
    assert "blue%20brush" in request.full_url and "seed=8" in request.full_url


def test_only_known_old_template_images_are_replaced(tmp_path, monkeypatch):
    import hashlib

    saved = tmp_path / "step_1.jpg"
    saved.write_bytes(b"previous-demo")
    digest = hashlib.sha256(saved.read_bytes()).hexdigest()
    monkeypatch.setattr(matcher, "legacy_cards", lambda: {digest: "brush"})
    assert matcher.saved_picture(saved) == matcher.BASE / "cards/brush.jpg"
    assert saved.read_bytes() == b"previous-demo"
    saved.write_bytes(b"my-own-picture")
    assert matcher.saved_picture(saved) == saved


def test_every_step_uses_a_photo():
    assert "photorealistic" in art.STYLE
    for card in matcher.load_index().values():
        with Image.open(matcher.BASE / card["file"]) as image:
            assert image.format == "JPEG"
            assert image.size == (1024, 1024)
