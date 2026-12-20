import json
import logging

import accounts
import events
import common
from providers import Adapter
from tests.test_platform import Client, temporary_site  # noqa: F401


def test_instrumentation_off_without_opt_in(monkeypatch):
    monkeypatch.delenv("EVENTS_ENABLED", raising=False)
    monkeypatch.delenv("DIAGNOSTICS_ENABLED", raising=False)
    events.emit("test", {}, "step_shown")
    events.diagnostic("llm", "mock", 0.1, True)
    with accounts.database() as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM diagnostics").fetchone()[0] == 0


def test_real_path_events_and_profile_privacy(monkeypatch):
    monkeypatch.setenv("EVENTS_ENABLED", "true")
    a, b = Client(), Client()
    home = a.register("testfamily")
    b.register("otherfamily")
    first = a.act(home, "open", choice=home["cards"][0]["id"])
    view = a.act(first, "play", title="Мой квест", rows=first["rows"], review=True)
    a.call("playback", revision=view["revision"])
    for action in ["pause", "continue", "help", "continue"]:
        view = a.act(view, action)
    view = a.act(view, "next", index=0)
    view = a.act(view, "previous", index=1)
    for i in range(len(first["rows"])):
        view = a.act(view, "next", index=i)
    assert view["screen"] == "finale"
    from tests.test_platform import SECRET

    home = a.call("unlock", password=SECRET)["view"]
    report = a.act(home, "home", tab="progress")["timeline"]
    assert report["total"] == 1 and report["steps"][0]["help"] == 1
    uid = report["steps"][0]["uid"]
    a.call("support-step", choice=uid, step=1, support="hint")
    assert events.report(accounts.lookup("testfamily")["id"], [uid])["steps"][0]["support"] == "hint"
    assert events.report(accounts.lookup("otherfamily")["id"], [uid]) is None
    with accounts.database() as db:
        notes = [dict(r) for r in db.execute("SELECT * FROM events")]
    assert {
        "quest_created",
        "quest_started",
        "step_done",
        "step_shown",
        "step_back",
        "pause",
        "help_pressed",
        "audio_played",
        "quest_completed",
    } <= {r["name"] for r in notes}
    assert all(r["duration_ms"] >= 0 and r["ts_ms"] for r in notes)
    assert "testfamily" not in str(notes) and "Мой квест" not in str(notes)


def test_diagnostics_and_log_allowlist(monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_ENABLED", "true")
    Adapter("tts", "demo", lambda: True, retry=True, cost=0.01).call()
    report = events.performance()
    assert report[0]["cost"] == 0.01 and report[0]["retries"] == 1
    rec = logging.LogRecord("log", logging.WARNING, "file", 22, "password %s", ("sensitive",), None)
    output = common.SafeFormat().format(rec)
    assert "sensitive" not in output and json.loads(output)["request_id"]
