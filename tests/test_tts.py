from pathlib import Path
from unittest.mock import patch, AsyncMock

from tts import speak_step, _cache_path


def test_cache_path_deterministic():
    p1 = _cache_path("Возьми щётку")
    p2 = _cache_path("Возьми щётку")
    assert p1 == p2


def test_cache_path_different_texts():
    p1 = _cache_path("Возьми щётку")
    p2 = _cache_path("Нанеси пасту")
    assert p1 != p2


def test_cache_path_is_mp3():
    p = _cache_path("тест")
    assert p.suffix == ".mp3"


def test_speak_step_returns_none_on_error(tmp_path, monkeypatch):
    monkeypatch.setattr("tts.CACHE_DIR", tmp_path)
    monkeypatch.setattr("tts.ENABLED", True)
    with patch("tts.edge_tts.Communicate") as mock_comm:
        mock_comm.return_value.save = AsyncMock(side_effect=Exception("network error"))
        result = speak_step("тест текст")
    assert result is None


def test_unreadable_cache_does_not_break_player(monkeypatch, tmp_path):
    monkeypatch.setattr("tts.CACHE_DIR", tmp_path)
    monkeypatch.setattr("tts.ENABLED", True)
    cached = _cache_path("Возьми щётку")
    cached.write_bytes(b"audio" * 200)
    with patch.object(Path, "open", side_effect=PermissionError):
        assert speak_step("Возьми щётку") is None
