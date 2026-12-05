"""Edge TTS voice narration with file cache for NeuroStep."""
import asyncio
import hashlib
from pathlib import Path

import edge_tts

VOICE = "ru-RU-DmitryNeural"
CACHE_DIR = Path(__file__).parent / "illustrations" / "audio_cache"


def _cache_path(text: str) -> Path:
    h = hashlib.sha256(text.encode()).hexdigest()[:16]
    return CACHE_DIR / f"{h}.mp3"


def speak_step(text: str) -> Path | None:
    """Generate and cache TTS audio. Returns Path on success, None on any error."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(text)
    if path.exists():
        return path
    try:
        asyncio.run(_generate(text, path))
        return path if path.exists() else None
    except Exception:
        return None


async def _generate(text: str, path: Path) -> None:
    comm = edge_tts.Communicate(text, VOICE)
    await comm.save(str(path))
