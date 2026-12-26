"""Turn short local clips into silent, checked WebP loops, with a JPEG for print."""
import base64
from functools import lru_cache
import hashlib
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps, ImageStat, ImageChops

import accounts
import privacy
import guard
from common import atomic_write, failure, open_test

LIMIT = 6_000
MAX_BYTES = 12_000_000
SIZE = (480, 480)
INVALID = "Выберите короткий GIF или видео до 6 секунд и 12 МБ."
UNSAFE = "Слишком резкая смена света. Выберите спокойный ролик с ровным освещением."


def _decode(payload):
    if open_test():
        raise accounts.Problem("В тестовой версии можно загружать только фото, без видео.")
    if not isinstance(payload, str) or len(payload) > 16_000_000:
        raise ValueError(INVALID)
    raw = base64.b64decode(payload, validate=True)
    guard.scan(raw)
    return raw


def _from_gif(payload):
    frames, duration = [], 0
    with Image.open(BytesIO(_decode(payload)), formats=["GIF"]) as source:
        if max(source.size) > 1920 or source.width * source.height > 2073600:
            raise ValueError("Для GIF выберите кадр не больше 1920 × 1080.")
        for index in range(181):
            try:
                source.seek(index)
            except EOFError:
                break
            if index == 180:
                raise ValueError(INVALID)
            delay = max(20, int(source.info.get("duration") or 100))
            if duration + delay > LIMIT:
                raise ValueError(INVALID)
            if len(frames) * 125 < duration + delay:
                rgba = source.convert("RGBA")
                tile = Image.new("RGB", source.size, "white")
                tile.paste(rgba, mask=rgba.getchannel("A"))
                tile = ImageOps.pad(tile, SIZE, color="white")
                while len(frames) * 125 < duration + delay:
                    frames.append(tile.copy())
            duration += delay
    return frames, duration


def _from_video(data):
    # Browser decodes a local file to a bounded set of silent frames.
    payloads, duration = data.get("frames"), data.get("duration")
    if (not isinstance(duration, int) or not 250 <= duration <= LIMIT or
            not isinstance(payloads, list) or not 2 <= len(payloads) <= 48 or
            len(payloads) * 100 > duration or sum(map(len, payloads)) > 16_000_000):
        raise ValueError(INVALID)
    frames = []
    for payload in payloads:
        with Image.open(BytesIO(_decode(payload)), formats=["JPEG"]) as frame:
            if frame.size != SIZE:
                raise ValueError(INVALID)
            frames.append(frame.convert("RGB"))
    return frames, duration


def digest(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=48)
def _inspect(path, checksum):
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES or digest(raw) != checksum:
        raise ValueError(INVALID)
    with Image.open(BytesIO(raw), formats=["WEBP"]) as clip:
        if clip.size != SIZE or not 2 <= clip.n_frames <= 48:
            raise ValueError("Выберите ролик, в котором видно движение.")
        duration = 0
        lights = []
        for i in range(clip.n_frames):
            clip.seek(i)
            frame = clip.convert("RGB")
            delay = clip.info.get("duration", 0)
            duration += delay
            if delay < 100 or duration > LIMIT:
                raise ValueError(INVALID)
            privacy.inspect_image(frame)
            lights.append(frame.convert("L").resize((24, 24)))
        for i, light in enumerate(lights):
            delta = ImageChops.difference(light, lights[i-1])
            if ImageStat.Stat(delta).mean[0] > 65:
                raise ValueError(UNSAFE)
    return checksum


def checked_bytes(path, checksum):
    if not isinstance(path, Path) or path.stat().st_size > MAX_BYTES or path.is_symlink():
        raise ValueError(INVALID)
    raw = path.read_bytes()
    if digest(raw) != checksum:
        raise ValueError("Ролик изменился. Загрузите и проверьте его снова.")
    _inspect(path, checksum)
    return raw


def uri(path, step):
    if not step.get("clip"):
        return ""
    raw = checked_bytes(path, step["clip"])
    return "data:image/webp;base64," + base64.b64encode(raw).decode()


def prepare(data, folder):
    key = uuid4().hex
    poster, path = folder / (key + ".jpg"), folder / (key + ".webp")
    try:
        frames, duration = _from_gif(data["gif"]) if "gif" in data else _from_video(data)
        if len(frames) < 2 or duration < 250:
            raise ValueError(INVALID)
        animation = BytesIO()
        frames[0].save(animation, "WEBP", save_all=True, append_images=frames[1:],
                       loop=0, duration=duration // len(frames), quality=86, method=3)
        raw = animation.getvalue()
        checksum = digest(raw)
        atomic_write(path, raw)
        checked_bytes(path, checksum)
        still = BytesIO()
        frames[0].save(still, "JPEG", quality=92)
        atomic_write(poster, still.getvalue())
        privacy.inspect_file(poster)
        return poster, path, checksum
    except Exception as exc:
        # An unaccepted upload does not stay in the local cache.
        path.unlink(missing_ok=True)
        poster.unlink(missing_ok=True)
        failure("clip", exc)
        if isinstance(exc, privacy.UnsafeFrame) or (type(exc) is ValueError and str(exc) in {
                INVALID, UNSAFE, "Для GIF выберите кадр не больше 1920 × 1080.",
                "Выберите ролик, в котором видно движение."}):
            raise
        raise ValueError(INVALID) from None
