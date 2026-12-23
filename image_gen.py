"""One bounded illustration pipeline for new, legacy and edited steps."""
import hashlib
import json
import quality
from providers import Adapter
import os
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageStat

import generator
import privacy
import visuals
import workspace
from common import BASE_DIR, atomic_write, failure, log
from matcher import PLACEHOLDER, match_illustration
from validation import scene, validate_step

CACHE_DIR = BASE_DIR / "illustrations" / "generated"


def cache_dir():
    return workspace.directory("generated", CACHE_DIR)

STYLE = (
    "Single photorealistic first-person view looking down at one everyday action. "
    "Strictly faceless, frame only the object and hands, or feet for footwear. "
    "Keep all heads, faces, people, portraits, reflections and mirrors outside the frame. "
    "Only objects for personal hygiene. Plain neutral real home, soft daylight. "
    "Same small hands in plain sage sleeves. Keep natural human and object scale, no fused edges. "
    "Natural hand anatomy, clear point of contact, no text or logos, no collage. "
)


@dataclass(frozen=True)
class Picture:
    path: Path
    source: str
    seed: int
    prompt: str = ""
    warning: str = ""
    trace: dict | None = None


OFF = "Новые картинки ИИ не подключены."
KEYS = ("HF_TOKEN", "POLLINATIONS_API_KEY")


def available():
    """Without the reviewer every new frame is refused, so do not pay for it."""
    return quality.configured() and any(os.getenv(key) for key in KEYS)


def refusal(code):
    if code == 402:
        return "На счёте сервиса картинок нет средств."
    if code == 429:
        return "Исчерпан лимит картинок."
    return "Сервис картинок отклонил запрос. Проверьте ключ и доступ к модели."


def new_seed():
    return secrets.randbelow(2**31 - 10) + 1


def _cache_path(prompt, seed):
    key = f"{prompt}|{seed}|{os.getenv('HF_IMAGE_MODEL', '')}|{os.getenv('POLLINATIONS_MODEL', '')}"
    return cache_dir() / (hashlib.sha256(key.encode()).hexdigest() + ".jpg")


def _generate_hf(prompt, seed, timeout):
    from huggingface_hub import InferenceClient
    client = InferenceClient(api_key=os.environ["HF_TOKEN"], timeout=timeout,
                             provider=os.getenv("HF_PROVIDER", "auto"))
    return client.text_to_image(prompt, model=os.getenv("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell"),
                                width=1024, height=1024, seed=seed)


def _generate_pollinations(prompt, seed, timeout):
    params = urllib.parse.urlencode(dict(width=1024, height=1024, seed=seed, safe="true",
                                         model=os.getenv("POLLINATIONS_MODEL", "flux")))
    url = "https://gen.pollinations.ai/image/" + urllib.parse.quote(prompt, safe="") + "?" + params
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["POLLINATIONS_API_KEY"]})
    # Fixed HTTPS origin and quoted path.
    with urllib.request.urlopen(req, timeout=timeout) as result:  # nosec B310
        return result.read(16_000_001)


def checked(data):
    if isinstance(data, bytes):
        if not 4096 <= len(data) <= 16_000_000:
            raise ValueError("Image byte size")
        with Image.open(BytesIO(data)) as probe:
            probe.verify()
        data = Image.open(BytesIO(data))
    if min(data.size) < 768 or max(data.size) > 4096 or data.width != data.height:
        raise ValueError("Image dimensions")
    data.load()
    rgb = data.convert("RGB")
    if max(ImageStat.Stat(rgb.resize((64, 64))).stddev) < 6:
        raise ValueError("Empty image")
    return rgb


def local(step, seed, warning=""):
    path = match_illustration(step.get("tags", []), step["text"])
    if path == PLACEHOLDER:
        return Picture(path, "placeholder", seed,
                       warning=(warning or "Для некоторых шагов нет готовых картинок.") + " Добавьте свои фото.")
    path = visuals.local_file(path, step)
    return Picture(path, "local", seed, step.get("image_prompt", ""),
                   warning and warning + " Выбрана готовая карточка.")


def generate_step_image(step, seed, *, offline=False, refresh=False):
    validate_step(step["text"])
    providers = [("HF_TOKEN", _generate_hf), ("POLLINATIONS_API_KEY", _generate_pollinations)]
    closed = OFF if any(os.getenv(key) for key in KEYS) else ""
    if offline or (not step.get("image_prompt") and not available()):
        log.info("Local mode or image generation is not connected")
        return local(step, seed, "" if offline else closed)
    try:
        description = scene(step.get("image_prompt") or generator.describe(step["text"]))
    except (ValueError, RuntimeError) as exc:
        failure("scene", exc)
        return local(step, seed, "Не удалось описать сцену.")
    prompt = STYLE + visuals.context(step) + description
    if refresh and step.get("trace", {}).get("prompt"):
        prompt = step["trace"]["prompt"]
    path = _cache_path(prompt, seed)
    if path.is_file() and not refresh:
        try:
            raw = path.read_bytes()
            checked(raw)
            privacy.inspect_file(path)
            trace = json.loads(path.with_suffix(".json").read_text("utf8"))
            if trace.get("digest") != hashlib.sha256(raw).hexdigest() or trace.get("text") != step["text"]:
                raise ValueError("Unverified cached image")
            return Picture(path, "cache", seed, description, trace=trace)
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            failure("cache", exc)
    if not available():
        log.info("Image generation is not connected, matching locally")
        return local(step, seed, closed)
    started = time.monotonic()
    deadline = started + 32
    warning = "Сервис картинок не ответил."
    for key, generate in providers:
        if not os.getenv(key):
            log.info("Skipping %s: not configured", generate.__name__)
            continue
        for attempt in range(3):
            remaining = deadline - time.monotonic()
            if remaining < 1:
                log.warning("Image deadline reached")
                break
            actual = seed + attempt
            try:
                result = checked(Adapter("image", generate.__name__, generate, bool(attempt), float(os.getenv("HF_IMAGE_COST" if key=="HF_TOKEN" else "POLLINATIONS_IMAGE_COST","0"))).call(prompt, actual, min(6, remaining)))
                checks = quality.evaluate(result, step["text"])
                buf = BytesIO()
                result.save(buf, format="JPEG", quality=95, subsampling=0)
                data = buf.getvalue()
                provider = "hf" if key == "HF_TOKEN" else "pollinations"
                model = (os.getenv("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
                         if provider=="hf" else os.getenv("POLLINATIONS_MODEL", "flux"))
                trace = dict(prompt=prompt, model=model, version=os.getenv("IMAGE_REVISION","unreported"),
                             provider=provider, ms=round((time.monotonic()-started)*1000),
                             cost=float(os.getenv(provider.upper()+"_IMAGE_COST","0")), checks=checks,
                             digest=hashlib.sha256(data).hexdigest(), text=step["text"])
                target = _cache_path(prompt, actual)
                if refresh:
                    target = target.with_stem(target.stem + "-" + trace["digest"][:12])
                atomic_write(target, data)
                atomic_write(target.with_suffix(".json"), json.dumps(trace).encode())
                return Picture(target, generate.__name__, actual, description, trace=trace)
            except Exception as exc:
                code = failure(generate.__name__, exc)
                if isinstance(exc, privacy.UnsafeFrame):
                    warning = "Кадр не прошёл проверку на лица."
                if isinstance(exc, quality.Unavailable):
                    return local(step, seed, "Проверка картинок не отвечает.")
                if code in (400, 401, 402, 403, 404, 429):
                    warning = refusal(code)
                    break
                if attempt and (isinstance(exc, TimeoutError) or not isinstance(exc, (ValueError, OSError))):
                    break
                if attempt < 2:
                    time.sleep(0.25)
    return local(step, seed, warning)
