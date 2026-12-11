"""Озвучка шагов через Edge TTS с кэшем файлов."""
import asyncio
import hashlib
import time
from pathlib import Path

import edge_tts

VOICE = "ru-RU-SvetlanaNeural"
VOICES = {"Светлана (женский)": "ru-RU-SvetlanaNeural", "Дмитрий (мужской)": "ru-RU-DmitryNeural"}
RATE = "-10%"  # чуть медленнее обычной речи — легче воспринимать
CACHE_DIR = Path(__file__).parent / "illustrations" / "audio_cache"
_failed_until = 0.0  # если сервис озвучки недоступен — не ждём его на каждом экране


def _cache_path(text: str, voice: str = VOICE) -> Path:
    h = hashlib.sha256(f"{voice}|{RATE}|{text}".encode()).hexdigest()[:16]
    return CACHE_DIR / f"{h}.mp3"


def speak_step(text: str, voice: str = VOICE) -> Path | None:
    """Сгенерировать и закэшировать озвучку. None — при любой ошибке."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(text, voice)
    if path.exists() and path.stat().st_size > 0:
        return path
    global _failed_until
    if time.time() < _failed_until:
        return None
    try:
        asyncio.run(_generate(text, path, voice))
        return path if path.exists() and path.stat().st_size > 0 else None
    except Exception:
        if path.exists():
            path.unlink()
        _failed_until = time.time() + 300
        return None


async def _generate(text: str, path: Path, voice: str = VOICE) -> None:
    comm = edge_tts.Communicate(text, voice, rate=RATE)
    await comm.save(str(path))
