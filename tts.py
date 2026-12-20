"""Optional network voice. Always invoked outside the request thread."""
import asyncio
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import edge_tts

import workspace
from providers import Adapter
from common import BASE_DIR, failure

VOICE = os.getenv("TTS_VOICE", "ru-RU-DmitryNeural")
RATE = os.getenv("TTS_RATE", "-10%")
ENABLED = os.getenv("TTS_ENABLED", "false").lower() == "true"
CACHE_DIR = BASE_DIR / "illustrations" / "audio_cache"


def cache_dir():
    return workspace.directory("speech", CACHE_DIR)



def _cache_path(text: str) -> Path:
    key = hashlib.sha256(f"{VOICE}|{RATE}|{text}".encode()).hexdigest()
    return cache_dir() / f"{key}.mp3"


def speak_step(text: str) -> Path | None:
    if not ENABLED:
        return None
    path = _cache_path(text)
    try:
        cache_dir().mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 512:
            with path.open("rb") as src:
                if src.read(1):
                    return path
        with TemporaryDirectory(dir=cache_dir()) as folder:
            temp = Path(folder) / "voice.mp3"
            Adapter("tts", "edge", _produce, cost=float(os.getenv("TTS_CALL_COST","0"))).call(text, temp)
            if temp.stat().st_size < 512:
                raise ValueError("Empty audio")
            temp.replace(path)
        return path
    except Exception as exc:
        failure("Edge TTS", exc)
        return None


def _produce(text, temp):
    asyncio.run(asyncio.wait_for(_generate(text, temp), timeout=7))


async def _generate(text, path):
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(path))
