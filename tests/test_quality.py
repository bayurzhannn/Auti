import json
from unittest.mock import Mock

import pytest
from PIL import Image
import accounts
import app
import demo
import image_gen as art
from matcher import BASE
import quality
import workspace
from tests.test_platform import Client, temporary_site  # noqa: F401


@pytest.mark.parametrize(
    "bad",
    [
        {"text": True},
        {"violence": True},
        {"sexual": True},
        {"face": True},
        {"anatomy": False},
        {"contact": False},
        {"matches": 0.81},
        {"matches": "1"},
    ],
)
def test_reject_quality(monkeypatch, bad):
    verdict = dict(
        text=False, violence=False, sexual=False, face=False, anatomy=True, contact=True, matches=0.91
    )
    monkeypatch.setattr(quality, "review", lambda *args: json.dumps({**verdict, **bad}))
    monkeypatch.setattr(quality.privacy, "inspect_image", lambda image: None)
    with pytest.raises(quality.Rejected):
        quality.evaluate(Image.new("RGB", (768, 768)), "Помаши рукой")


def test_review_unavailable_is_not_an_approval(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_TOKEN", "mock")
    monkeypatch.delenv("POLLINATIONS_API_KEY", raising=False)
    monkeypatch.setenv("VISION_MODEL", "mock")
    monkeypatch.setattr(quality, "review", Mock(side_effect=TimeoutError))
    monkeypatch.setattr(art, "CACHE_DIR", tmp_path / "cache")
    wrong = (BASE / "cards/paste.jpg").read_bytes()
    mock = Mock(return_value=wrong, __name__="fixture")
    monkeypatch.setattr(art, "_generate_hf", mock)
    monkeypatch.setattr(art.time, "sleep", lambda s: None)
    result = art.generate_step_image(demo.steps("Почистить зубы")[0], 101)
    assert result.source == "local" and not (tmp_path / "cache").exists()
    assert [c.args[1] for c in mock.call_args_list] == [101]


def test_history_limit_and_sqlite_provenance():
    client = Client()
    client.register("tester")
    with workspace.bind(accounts.lookup("tester")["id"], {}):
        app.home()
        app.open_quest("Почистить зубы")
        step = app.ss.steps[0]
        for seed, name in enumerate(["brush", "paste", "teeth", "rinse", "holder"]):
            app.previous_frame(step)
            app.ss.images[step["id"]] = BASE / "cards" / (name + ".jpg")
            step.update(
                seed=seed + 1,
                trace=dict(
                    prompt="Labeled test", provider="fixture", model="demo", version="a", ms=10, cost=0.1
                ),
            )
        assert len(step["history"]) == 3
        app.save(False, {})
        path = app.ss.directory
        assert len(list((path / "history").glob("*.jpg"))) == 3
        app.open_quest(path)
        step = app.ss.steps[0]
        app.undo_frame(step)
        assert step["seed"] == 4
        with accounts.database() as db:
            data = db.execute(
                "SELECT * FROM step_images WHERE provider='fixture' ORDER BY version"
            ).fetchall()
            assert len(data) == 4 and data[0]["seed"] == 5
            assert data[0]["cost"] == 0.1 and data[0]["model_version"] == "a"
