"""Optional network voice. Always invoked outside the Streamlit render thread."""
import asyncio
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import edge_tts

from common import BASE_DIR, failure

VOICE = os.getenv("TTS_VOICE", "ru-RU-DmitryNeural")
RATE = os.getenv("TTS_RATE", "-10%")
ENABLED = os.getenv("TTS_ENABLED", "false").lower() == "true"
CACHE_DIR = BASE_DIR / "illustrations" / "audio_cache"


def _cache_path(text: str) -> Path:
    key = hashlib.sha256(f"{VOICE}|{RATE}|{text}".encode()).hexdigest()
    return CACHE_DIR / f"{key}.mp3"


def speak_step(text: str) -> Path | None:
    if not ENABLED:
        return None
    path = _cache_path(text)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 512:
            with path.open("rb") as src:
                if src.read(1):
                    return path
        with TemporaryDirectory(dir=CACHE_DIR) as folder:
            temp = Path(folder) / "voice.mp3"
            asyncio.run(asyncio.wait_for(_generate(text, temp), timeout=7))
            if temp.stat().st_size < 512:
                raise ValueError("Empty audio")
            temp.replace(path)
        return path
    except Exception as exc:
        failure("Edge TTS", exc)
        return None


async def _generate(text, path):
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(path))
