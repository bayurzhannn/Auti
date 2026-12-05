from pathlib import Path
from unittest.mock import patch, AsyncMock
import pytest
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


def test_speak_step_returns_none_on_error():
    with patch("tts.edge_tts.Communicate") as mock_comm:
        mock_comm.return_value.save = AsyncMock(side_effect=Exception("network error"))
        result = speak_step("тест текст")
    assert result is None
