"""New routines must stay usable, and free of paid calls, when image review is not connected."""

import base64
from threading import Event
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

import demo
import generator
import image_gen as art
import quality
from matcher import BASE, PLACEHOLDER
from tests.test_platform import Client, temporary_site  # noqa: F401

UNKNOWN = dict(text="Подними кубик", tags=["кубик", "поднять"], image_prompt="One hand lifts a wooden cube.")


@pytest.fixture
def provider(monkeypatch, tmp_path):
    monkeypatch.setattr(art, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setenv("HF_TOKEN", "mock")
    monkeypatch.delenv("POLLINATIONS_API_KEY", raising=False)
    monkeypatch.setenv("VISION_MODEL", "mock")
    monkeypatch.setattr(art.time, "sleep", lambda _: None)
    call = Mock(return_value=(BASE / "cards/paste.jpg").read_bytes(), __name__="fixture")
    monkeypatch.setattr(art, "_generate_hf", call)
    return call


def test_no_paid_call_without_reviewer(provider, monkeypatch):
    monkeypatch.delenv("VISION_MODEL")
    assert not art.available()
    result = art.generate_step_image(dict(UNKNOWN), 5)
    provider.assert_not_called()
    assert result.path == PLACEHOLDER
    assert "не подключены" in result.warning and "свои фото" in result.warning


def test_offline_reviewer_stops_after_one_call(provider, monkeypatch):
    monkeypatch.setenv("POLLINATIONS_API_KEY", "mock")
    second = Mock(__name__="second")
    monkeypatch.setattr(art, "_generate_pollinations", second)
    monkeypatch.setattr(quality, "review", Mock(side_effect=URLError("refused")))
    result = art.generate_step_image(dict(UNKNOWN), 5)
    assert provider.call_count == 1
    second.assert_not_called()
    assert "Проверка картинок не отвечает" in result.warning


@pytest.mark.parametrize("code,reason", [(402, "нет средств"), (429, "лимит"), (401, "ключ")])
def test_placeholder_names_the_real_cause(provider, code, reason):
    provider.side_effect = HTTPError("url", code, "hidden", None, None)
    result = art.generate_step_image(dict(UNKNOWN), 5)
    assert result.path == PLACEHOLDER and provider.call_count == 1
    assert reason in result.warning and "свои фото" in result.warning


def test_available_needs_key_and_reviewer(monkeypatch):
    for name in ("HF_TOKEN", "POLLINATIONS_API_KEY", "VISION_MODEL"):
        monkeypatch.delenv(name, raising=False)
    assert not art.available()
    monkeypatch.setenv("VISION_MODEL", "mock")
    assert not art.available()
    monkeypatch.setenv("HF_TOKEN", "mock")
    assert art.available()


def wait(client, view):
    pause = Event()
    for _ in range(200):
        if view["screen"] != "loading":
            break
        pause.wait(0.05)
        view = client.act(view, "tick")
    return view


def test_custom_quest_from_plan_to_player_with_own_photos(provider, monkeypatch):
    monkeypatch.delenv("VISION_MODEL")
    texts = ["Возьми лейку", "Подними лейку", "Наклони лейку", "Полей цветок", "Поставь лейку"]
    plan = [dict(UNKNOWN, text=t, tags=["лейка"], safety_note="", final=t == texts[-1]) for t in texts]
    monkeypatch.setattr(generator, "available", lambda: True)
    monkeypatch.setattr(generator, "split_task", lambda *args: plan)
    client = Client()
    view = client.act(client.register("photos"), "new")
    assert view["drawing"] is False
    view = client.act(view, "create", title="Полить цветок", details="", room="")
    # Known cards are matched at once. The parent goes straight to the missing photos.
    view = wait(client, view)
    assert view["screen"] == "preview" and all(r["missing"] and r["image"] for r in view["rows"])
    photo = base64.b64encode((BASE / "cards/holder.jpg").read_bytes()).decode()

    def payload():
        return dict(title=view["title"], voice="off", rows=[dict(id=r["id"], text=r["text"]) for r in view["rows"]])

    for index in range(len(texts)):
        view = client.act(view, "upload", index=index, file=photo, **payload())
        assert not view["error"]
        assert sum(r["missing"] for r in view["rows"]) == len(texts) - index - 1
    view = client.act(view, "play", review=True, **payload())
    assert view["screen"] == "player" and view["text"] == texts[0]
    provider.assert_not_called()


def test_ready_quests_do_not_need_a_reviewer(provider, monkeypatch):
    monkeypatch.delenv("VISION_MODEL")
    for step in demo.steps("Помыть руки"):
        assert art.generate_step_image(step, 3).source == "local"
    provider.assert_not_called()
