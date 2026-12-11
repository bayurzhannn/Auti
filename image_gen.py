"""Генерация картинок для шагов.

Главное отличие от первой версии: картинка строится не из словаря слов
(«child picking up object»), а из подробного описания сцены, которое пишет LLM
для каждого шага. Плюс общий стиль, общее место действия и один seed на квест —
поэтому все картинки квеста похожи друг на друга и показывают ровно одно действие.

Провайдеры: Gemini (лучшее качество, нужен GEMINI_API_KEY) → Hugging Face
FLUX.1-schnell → Pollinations.ai (бесплатно) → локальная карточка с текстом
(рисуется Pillow, работает всегда, без интернета).

Gemini умеет принимать картинки-образцы:
  • фото комнаты ребёнка — сцена рисуется в его настоящей комнате;
  • картинка первого шага — на всех шагах тот же ребёнок и тот же стиль.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

CACHE_DIR = BASE_DIR / "illustrations" / "generated"
IMG_SIZE = int(os.getenv("IMG_SIZE", "768"))
GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
HF_IMAGE_MODEL = os.getenv("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")

STYLE = (
    "children's picture book illustration, flat vector style, clean bold outlines, "
    "soft friendly colors, plain light cream background, the action is in the center and large, "
    "objects are simple and easy to recognise, correct hands with five fingers, "
    "calm and friendly, no text, no letters, no numbers, no logos, no extra people, no clutter"
)

STYLES = {
    "Рисунок (рекомендуется)": STYLE,
    "Фото": ("realistic photo, soft natural daylight, plain uncluttered background, "
             "the action is in the center and large, sharp focus, correct hands with five fingers, "
             "no text, no logos, no extra people"),
    "Пиктограмма": ("simple pictogram icon, flat colors, thick black outlines, white background, "
                    "minimal details, like a visual schedule card, no text, no letters"),
}

_VERBS = {
    "взять": "picking up", "возьми": "picking up", "взял": "picked up",
    "положить": "putting down", "положи": "putting down", "кладёт": "putting",
    "открыть": "opening", "открой": "opening",
    "закрыть": "closing", "закрой": "closing",
    "налить": "pouring", "налей": "pouring",
    "помыть": "washing", "помой": "washing", "мыть": "washing",
    "почистить": "brushing", "почисти": "brushing", "чистить": "brushing",
    "надеть": "putting on", "надень": "putting on",
    "снять": "taking off", "сними": "taking off",
    "поставить": "placing", "поставь": "placing",
    "нанести": "applying", "нанеси": "applying",
    "прополоскать": "rinsing mouth", "прополощи": "rinsing mouth",
    "выключить": "turning off", "выключи": "turning off",
    "включить": "turning on", "включи": "turning on",
    "высушить": "drying", "высуши": "drying",
    "убрать": "putting away", "убери": "putting away",
    "застегнуть": "zipping up", "застегни": "zipping up",
    "расстегнуть": "unzipping", "расстегни": "unzipping",
    "выпить": "drinking", "выпей": "drinking",
    "съесть": "eating", "съешь": "eating",
    "одеть": "dressing", "оденься": "getting dressed",
    "умыться": "washing face", "умойся": "washing face",
    "причесать": "combing hair", "причешись": "combing hair",
    "завязать": "tying", "завяжи": "tying",
    "собрать": "packing", "соберём": "packing",
    "проверить": "checking", "проверь": "checking",
    "подготовить": "preparing", "подготовь": "preparing",
    "достать": "taking out", "достань": "taking out",
    "повесить": "hanging up", "повесь": "hanging up",
    "поднять": "picking up",
    "протереть": "wiping", "протри": "wiping",
    "постирать": "washing clothes", "погладить": "ironing",
    "нажать": "pressing button", "нажми": "pressing button",
    "нарезать": "cutting", "нарежь": "cutting",
    "перемешать": "stirring", "перемешай": "stirring",
    "готово": "completed successfully",
    "выполнено": "task completed",
    "собран": "is packed",
    "надет": "is wearing",
    "вымыты": "are washed",
    "почищены": "are brushed",
    "чистые": "are clean",
}

_NOUNS = {
    "щётка": "toothbrush", "зубная": "dental", "паста": "toothpaste",
    "кран": "water faucet", "вода": "water",
    "рюкзак": "school backpack", "портфель": "school bag",
    "рука": "hands", "руки": "hands",
    "мыло": "soap", "полотенце": "towel",
    "зуб": "tooth", "зубы": "teeth", "рот": "mouth",
    "стакан": "glass of water", "кружка": "mug", "чашка": "cup",
    "тарелка": "plate", "миска": "bowl",
    "ложка": "spoon", "вилка": "fork", "нож": "knife",
    "ребёнок": "child", "мальчик": "boy", "девочка": "girl",
    "пенал": "pencil case", "тетрадь": "notebook", "учебник": "textbook",
    "тетради": "notebooks", "учебники": "textbooks", "книга": "book",
    "одежда": "clothes", "рубашка": "shirt", "штаны": "pants",
    "носки": "socks", "обувь": "shoes", "ботинки": "shoes",
    "куртка": "jacket", "пальто": "coat", "шапка": "hat",
    "шарф": "scarf", "перчатки": "gloves",
    "расчёска": "comb",
    "телефон": "phone", "планшет": "tablet",
    "стол": "table", "стул": "chair", "кровать": "bed",
    "подушка": "pillow", "одеяло": "blanket",
    "пижама": "pajamas", "халат": "robe",
    "унитаз": "toilet", "раковина": "sink", "душ": "shower",
    "шампунь": "shampoo", "гель": "gel",
    "завтрак": "breakfast", "обед": "lunch", "ужин": "dinner",
    "каша": "porridge", "суп": "soup", "хлеб": "bread",
    "молоко": "milk", "сок": "juice",
    "ключ": "key", "дверь": "door", "окно": "window",
    "свет": "light", "лампа": "lamp",
    "мусор": "trash", "ведро": "trash bin",
    "пол": "floor", "комната": "room",
    "школа": "school", "класс": "classroom",
    "учитель": "teacher", "друг": "friend",
}

_RU_EN = {**_VERBS, **_NOUNS}


def legacy_scene(text: str, tags: list[str]) -> str:
    """Старый перевод по словарю — только для квестов без описания сцены."""
    words = [w.strip(".,!?;:()-\"'") for w in (text + " " + " ".join(tags)).lower().split()]
    verbs = [_VERBS[w] for w in words if w in _VERBS]
    nouns = list(dict.fromkeys(_NOUNS[w] for w in words if w in _NOUNS))
    verb = verbs[0] if verbs else "holding"
    obj = " and ".join(nouns[:2]) if nouns else "an everyday object"
    return f"close-up of a child's hands {verb} {obj}, at home"


def build_prompt(step: dict, setting: str = "", style: str = STYLE) -> str:
    scene = (step.get("scene") or "").strip() or legacy_scene(step.get("text", ""), step.get("tags", []))
    parts = [scene.rstrip(". ")]
    if setting:
        parts.append(f"setting: {setting.rstrip('. ')}")
    parts.append(style)
    return ". ".join(parts)


def seed_for(title: str, variant: int = 0) -> int:
    return int(hashlib.sha256(f"{title}|{variant}".encode()).hexdigest()[:8], 16) % 1_000_000


def _cache_path(prompt: str, seed: int, refs: list[bytes] | None = None) -> Path:
    ref_hash = "|".join(hashlib.sha256(r).hexdigest()[:12] for r in refs or [])
    h = hashlib.sha256(f"{prompt}|{seed}|{IMG_SIZE}|{ref_hash}".encode()).hexdigest()[:20]
    return CACHE_DIR / f"{h}.jpg"


def _is_image(data: bytes | None) -> bool:
    return bool(data) and len(data) > 2000 and (
        data[:2] == b"\xff\xd8" or data[:4] == b"\x89PNG" or data[:4] == b"RIFF")


def _get(req: urllib.request.Request, timeout: int) -> bytes:
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


LAST_ERROR: dict[str, str] = {}  # последняя ошибка сервиса — показываем родителю


def _read_ref(ref) -> bytes | None:
    if ref is None:
        return None
    if isinstance(ref, (bytes, bytearray)):
        return bytes(ref) or None
    p = Path(ref)
    return p.read_bytes() if str(ref) and p.is_file() else None


def gemini_prompt(prompt: str, has_room: bool, has_style: bool) -> str:
    """Текст для Gemini: что нарисовать и как использовать картинки-образцы."""
    lines = [f"Draw one illustration for a visual schedule card for an autistic child: {prompt}."]
    n = 1
    if has_room:
        lines.append(f"Image {n} is a photo of the child's real room. Draw the scene in THIS room: "
                     "keep the same furniture, layout, wall and floor colors, so the child recognises "
                     "the place, but redraw it in the requested style and remove clutter.")
        n += 1
    if has_style:
        lines.append(f"Image {n} is the previous card of the same schedule. Keep the same child "
                     "(face, hair, clothes), the same drawing style and colors.")
    lines.append("Show exactly one action, large and in the center. Square image. "
                 "No text, letters or numbers anywhere in the picture.")
    return "\n".join(lines)


def _generate_gemini(prompt: str, room: bytes | None, style_ref: bytes | None) -> bytes | None:
    """Gemini image model через официальный SDK google-genai."""
    if not os.getenv("GEMINI_API_KEY"):
        return None
    try:
        from google import genai
        from google.genai import types
        from PIL import Image

        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        contents: list = [gemini_prompt(prompt, bool(room), bool(style_ref))]
        for ref in (room, style_ref):
            if ref:
                img = Image.open(io.BytesIO(ref)).convert("RGB")
                img.thumbnail((1024, 1024))
                contents.append(img)
        resp = client.models.generate_content(
            model=GEMINI_IMAGE_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio="1:1", image_size="1K"),
            ),
        )
        for part in resp.parts or []:
            if part.inline_data is not None and part.inline_data.data:
                LAST_ERROR.pop("Gemini", None)
                return part.inline_data.data
        LAST_ERROR["Gemini"] = "модель не вернула картинку"
    except Exception as e:  # неверный ключ, лимит, сеть
        LAST_ERROR["Gemini"] = str(e)[:300]
    return None


def _generate_hf(prompt: str, seed: int) -> bytes | None:
    token = os.getenv("HF_TOKEN")
    if not token:
        return None
    url = f"https://router.huggingface.co/hf-inference/models/{HF_IMAGE_MODEL}"
    body = json.dumps({"inputs": prompt, "parameters": {
        "num_inference_steps": 4, "width": IMG_SIZE, "height": IMG_SIZE, "seed": seed}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        "Accept": "image/jpeg", "User-Agent": "NeuroStep/2.0"})
    for attempt in range(3):
        try:
            data = _get(req, 120)
            if _is_image(data):
                return data
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 402, 403, 404):  # токен, лимит или модель — повтор не поможет
                return None
        except urllib.error.URLError:
            return None  # нет сети до сервиса
        except Exception:
            pass
        time.sleep(4 * (attempt + 1))  # модель «просыпается»
    return None


def _generate_pollinations(prompt: str, seed: int) -> bytes | None:
    q = urllib.parse.urlencode({"width": IMG_SIZE, "height": IMG_SIZE, "model": "flux",
                                "seed": seed, "nologo": "true", "private": "true",
                                "enhance": "false", "safe": "true"})
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?{q}"
    headers = {"User-Agent": "NeuroStep/2.0"}
    if os.getenv("POLLINATIONS_TOKEN"):
        headers["Authorization"] = f"Bearer {os.getenv('POLLINATIONS_TOKEN')}"
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(3):
        try:
            data = _get(req, 90)
            if _is_image(data):
                return data
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 402, 403):
                return None
        except urllib.error.URLError:
            return None
        except Exception:
            pass
        time.sleep(3 * (attempt + 1))
    return None


def generate_step_image(step: dict | str, tags: list[str] | None = None, *, setting: str = "",
                        seed: int = 0, style: str = STYLE, room_photo=None,
                        style_ref=None) -> Path | None:
    """Сгенерировать (или взять из кэша) картинку шага. None — если сервисы недоступны.

    room_photo — фото комнаты (путь или байты), style_ref — картинка первого шага.
    Оба используются только Gemini; другие сервисы рисуют по тексту.
    """
    if isinstance(step, str):  # старый вызов generate_step_image(text, tags)
        step = {"text": step, "tags": tags or []}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(step, setting, style)
    room, ref = _read_ref(room_photo), _read_ref(style_ref)
    cache = _cache_path(prompt, seed, [r for r in (room, ref) if r])
    if cache.exists():
        return cache
    if os.getenv("DISABLE_IMAGE_API", "").lower() in ("1", "true", "yes"):
        return None
    data = (_generate_gemini(prompt, room, ref) or _generate_hf(prompt, seed)
            or _generate_pollinations(prompt, seed))
    if not data:
        return None
    try:  # нормализуем в JPEG, чтобы любой формат открывался везде
        from PIL import Image
        img = Image.open(io.BytesIO(data)).convert("RGB")
        img.save(cache, "JPEG", quality=92)
    except Exception:
        cache.write_bytes(data)
    return cache


# ───────────── карточка-заглушка (всегда работает) ─────────────
_FONT_CANDIDATES = [
    "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf", "arialbd.ttf",
]
_COLORS = [(214, 234, 248), (232, 245, 233), (255, 243, 224), (243, 229, 245),
           (255, 235, 238), (224, 247, 250), (249, 251, 231), (237, 231, 246)]


def _font(size: int):
    from PIL import ImageFont
    for f in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for w in text.split():
        trial = f"{line} {w}".strip()
        if draw.textlength(trial, font=font) <= width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def make_card(text: str, number: int | None = None, out: Path | None = None) -> Path:
    """Простая крупная карточка: номер шага и текст. Используется, если картинка не сгенерировалась."""
    from PIL import Image, ImageDraw
    out = out or CACHE_DIR / f"card_{hashlib.sha256(f'{number}|{text}'.encode()).hexdigest()[:16]}.jpg"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    s = IMG_SIZE
    bg = _COLORS[(number or 0) % len(_COLORS)]
    img = Image.new("RGB", (s, s), bg)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([24, 24, s - 24, s - 24], radius=48, outline=(90, 80, 160), width=8)
    if number is not None:
        r = s // 9
        cx, cy = s // 2, s // 4
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(90, 80, 160))
        nf = _font(int(r * 1.2))
        d.text((cx, cy), str(number), font=nf, fill="white", anchor="mm")
    f = _font(s // 11)
    lines = _wrap(d, text, f, s - 140)[:4]
    lh = int(s / 11 * 1.3)
    y = s // 2 + 20 - (len(lines) - 1) * lh // 2
    for ln in lines:
        d.text((s // 2, y), ln, font=f, fill=(45, 27, 105), anchor="mm")
        y += lh
    img.save(out, "JPEG", quality=90)
    return out
