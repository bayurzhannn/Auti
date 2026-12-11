"""Image generation via HuggingFace FLUX.1-schnell (primary) + Pollinations.ai (fallback)."""
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

CACHE_DIR = BASE_DIR / "illustrations" / "generated"

# HuggingFace FLUX.1-schnell — best free open-source image model
HF_TOKEN = os.getenv("HF_TOKEN", "")
HF_IMAGE_URL = "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell"

STYLE = (
    "clean photorealistic educational photo, "
    "one young child clearly performing a single action with an object, "
    "white background, bright natural lighting, "
    "sharp focus, detailed, easy to understand, "
    "no text, no watermark, no busy background"
)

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


def _is_latin(word: str) -> bool:
    return all(c.isascii() for c in word)


def _clean(w: str) -> str:
    return w.strip(".,!?;:()-\"'")


def _translate(text: str, tags: list[str]) -> str:
    all_words = (text + " " + " ".join(tags)).lower().split()
    verbs_found = []
    nouns_found = []

    for raw in all_words:
        w = _clean(raw)
        if not w:
            continue
        t = _RU_EN.get(w)
        if t:
            if w in _VERBS:
                verbs_found.append(t)
            else:
                nouns_found.append(t)
        elif _is_latin(w) and len(w) > 2:
            nouns_found.append(w)

    completion_verbs = {"completed successfully", "task completed", "is packed",
                        "is wearing", "are washed", "are brushed", "are clean"}
    if verbs_found and verbs_found[0] in completion_verbs:
        nouns = nouns_found[0] if nouns_found else "task"
        return f"happy smiling child with completed {nouns}, success"

    verb = verbs_found[0] if verbs_found else "holding"
    nouns = " and ".join(dict.fromkeys(nouns_found[:2])) if nouns_found else "object"
    return f"child {verb} {nouns}"


def _cache_path(key: str) -> Path:
    h = hashlib.sha256(key.encode()).hexdigest()[:16]
    return CACHE_DIR / f"{h}.jpg"


def _generate_hf(prompt: str) -> bytes | None:
    """Generate via HuggingFace FLUX.1-schnell — best free open-source model."""
    if not HF_TOKEN:
        return None
    body = json.dumps({
        "inputs": prompt,
        "parameters": {
            "num_inference_steps": 8,
            "guidance_scale": 0.0,
            "width": 512,
            "height": 512,
        }
    }).encode()
    req = urllib.request.Request(
        HF_IMAGE_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {HF_TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "NeuroStep/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
        # HF returns raw image bytes; check magic bytes for JPEG/PNG
        if len(data) > 1000 and (data[:2] == b'\xff\xd8' or data[:4] == b'\x89PNG'):
            return data
        # Model loading: HF returns JSON {"error": ..., "estimated_time": N}
        try:
            err = json.loads(data)
            wait = err.get("estimated_time", 20)
            time.sleep(min(wait, 30))
            with urllib.request.urlopen(req, timeout=120) as resp2:
                data2 = resp2.read()
            if len(data2) > 1000 and (data2[:2] == b'\xff\xd8' or data2[:4] == b'\x89PNG'):
                return data2
        except (json.JSONDecodeError, Exception):
            pass
    except Exception:
        pass
    return None


def _generate_pollinations(prompt: str) -> bytes | None:
    """Fallback: Pollinations.ai (free, no key)."""
    enc = urllib.parse.quote(prompt)
    url = (
        f"https://image.pollinations.ai/prompt/{enc}"
        f"?width=512&height=512&model=flux&nologo=true&nofeed=true"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "NeuroStep/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
        if len(data) > 1000:
            return data
    except Exception:
        try:
            time.sleep(3)
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            if len(data) > 1000:
                return data
        except Exception:
            pass
    return None


def generate_step_image(text: str, tags: list[str]) -> Path | None:
    """Generate and cache a step illustration. Returns Path on success, None on error."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    scene = _translate(text, tags)
    prompt = f"{scene}, {STYLE}"
    cache = _cache_path(prompt)

    if cache.exists():
        return cache

    # Try HF FLUX.1-schnell first (best quality)
    data = _generate_hf(prompt)

    # Fallback to Pollinations
    if data is None:
        data = _generate_pollinations(prompt)

    if data and len(data) > 1000:
        cache.write_bytes(data)
        return cache

    return None
