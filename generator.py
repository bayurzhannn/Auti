"""NeuroStep — разбивка задачи на шаги через LLM.

Каждый шаг содержит:
    text      — что читает и слышит ребёнок (≤ 6 слов, одно действие);
    hint      — подсказка родителю (как помочь, что подготовить);
    scene     — точное описание картинки на английском для генератора;
    scene_ru  — то же описание по-русски, чтобы родитель видел, что будет нарисовано;
    emoji     — значок шага.

Порядок провайдеров: Claude (лучшее качество, нужен ANTHROPIC_API_KEY) → Groq →
Hugging Face → Pollinations (бесплатно, без ключа) → готовые шаблоны. Поэтому приложение не ломается, если какой-то сервис недоступен.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

import templates

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
CLAUDE_EFFORT = os.getenv("CLAUDE_EFFORT", "medium")
GROQ_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
HF_LLM_MODEL = os.getenv("HF_LLM_MODEL", "Qwen/Qwen2.5-72B-Instruct")
MIN_STEPS, MAX_STEPS = 4, 8
MAX_WORDS = 6

# Слова, которые делают инструкцию размытой для ребёнка с РАС.
VAGUE_WORDS = [
    "немного", "аккуратно", "осторожно", "как обычно", "хорошо", "правильно",
    "нужно", "надо", "попробуй", "постарайся", "можно", "потом", "быстро",
    "медленно", "чуть-чуть", "как следует", "нормально", "приведи в порядок",
]


class LLMUnavailable(RuntimeError):
    """Ни один провайдер LLM не ответил."""


# ───────────────────────────── промпт ─────────────────────────────
def _example() -> str:
    tpl = templates.TEMPLATES[1]  # «Помыть руки» — эталон детализации
    ex = {
        "title": tpl["title"], "emoji": tpl["emoji"], "setting": tpl["setting"],
        "materials": tpl["materials"],
        "steps": [{k: s[k] for k in ("text", "hint", "scene", "scene_ru", "emoji")}
                  for s in tpl["steps"][:4]],
    }
    return json.dumps(ex, ensure_ascii=False, indent=1)


SYSTEM_PROMPT = f"""Ты — специалист по визуальным расписаниям для детей с расстройством аутистического спектра (РАС).
Родитель называет бытовую задачу. Ты разбиваешь её на {MIN_STEPS}–{MAX_STEPS} шагов.
Верни ТОЛЬКО JSON такого вида, без пояснений и без markdown:
{{"title": "...", "emoji": "...", "setting": "...", "materials": ["..."], "steps": [{{"text": "...", "hint": "...", "scene": "...", "scene_ru": "...", "emoji": "..."}}]}}

ПРАВИЛА ДЛЯ "text" (это читает и слышит ребёнок):
- по-русски, повелительное наклонение, начинается с глагола: «Возьми», «Открой», «Положи»;
- ровно одно физическое действие, не больше {MAX_WORDS} слов;
- называй конкретный предмет и, если родитель указал, его цвет: «Возьми синюю щётку»;
- запрещены слова: {", ".join(VAGUE_WORDS)};
- без метафор, шуток, вопросов и отрицаний («не трогай» → «Положи руки на колени»);
- последний шаг — тоже действие, которое завершает задачу.

ПРАВИЛА ДЛЯ "scene" (описание картинки для генератора, по-английски, 20–45 слов):
- один застывший момент этого шага: КТО (a child's hand / a 7-year-old child), ЧТО делает, С ЧЕМ, ГДЕ;
- обязательно цвет и форма главного предмета; учитывай детали родителя (цвет щётки, форма раковины);
- видно результат действия: течёт вода, паста на щётке, молния закрыта;
- для действий руками — "close-up" или "first-person view of a child's hands"; для действий телом — весь ребёнок;
- никаких абстракций ("doing the task", "getting ready"), никаких букв и надписей.

"scene_ru" — то же описание одной фразой по-русски для родителя.
"hint" — 0–1 короткая фраза родителю: как подготовить место или помочь. Можно пустую строку.
"setting" — по-английски, одна строка: общее место всех шагов (комната, мебель, цвета), чтобы картинки были в одном стиле.
"materials" — что подготовить заранее (по-русски, 1–6 пунктов).
"emoji" — один подходящий эмодзи.

ПРИМЕР хорошего ответа (сокращён до 4 шагов):
{_example()}
"""

STEP_PROMPT = """Ты помогаешь составить визуальную инструкцию для ребёнка с РАС.
Дан текст шага, общее место действия и детали от родителя.
Верни ТОЛЬКО JSON: {"text": "...", "hint": "", "scene": "...", "scene_ru": "...", "emoji": "..."}
"text" оставь как есть, если он уже повелительный, ≤6 слов и без размытых слов; иначе исправь.
"scene" — по-английски, 20–45 слов, один момент: кто, что делает, с чем (цвет, форма), где, виден результат.
"scene_ru" — то же по-русски одной фразой."""


# ───────────────────────────── провайдеры ─────────────────────────────
def _post_json(url: str, body: dict, headers: dict, timeout: int = 45) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "NeuroStep/2.0", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _openai_chat(url: str, key: str | None, model: str, messages: list[dict],
                 temperature: float, json_mode: bool = True) -> str:
    body = {"model": model, "messages": messages, "max_tokens": 1800,
            "temperature": temperature}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    data = _post_json(url, body, headers)
    return data["choices"][0]["message"]["content"]


def _claude_chat(messages: list[dict], temperature: float) -> str:
    """Шаги и сцены через Claude (официальный SDK anthropic).

    temperature не передаём: у текущих моделей Claude её задавать нельзя.
    Если модель отказалась отвечать, сервер сам повторит запрос на запасной модели
    (fallbacks="default").
    """
    import anthropic

    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"),
                                 timeout=120.0, max_retries=2)
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    convo = [{"role": m["role"], "content": m["content"]}
             for m in messages if m["role"] in ("user", "assistant")]
    resp = client.beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=8000,
        system=system,
        messages=convo,
        output_config={"effort": CLAUDE_EFFORT},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude отказался отвечать на этот запрос")
    text = "".join(b.text for b in resp.content if b.type == "text")
    if not text.strip():
        raise RuntimeError("Claude вернул пустой ответ")
    return text


def _providers() -> list[tuple[str, callable]]:
    out = []
    if os.getenv("ANTHROPIC_API_KEY"):
        out.append(("Claude", _claude_chat))
    if os.getenv("GROQ_API_KEY"):
        out.append(("Groq", lambda m, t: _openai_chat(
            "https://api.groq.com/openai/v1/chat/completions",
            os.getenv("GROQ_API_KEY"), GROQ_MODEL, m, t)))
    if os.getenv("HF_TOKEN"):
        out.append(("Hugging Face", lambda m, t: _openai_chat(
            "https://router.huggingface.co/v1/chat/completions",
            os.getenv("HF_TOKEN"), HF_LLM_MODEL, m, t, json_mode=False)))
    if os.getenv("DISABLE_FREE_LLM", "").lower() not in ("1", "true", "yes"):
        out.append(("Pollinations", lambda m, t: _openai_chat(
            "https://text.pollinations.ai/openai", os.getenv("POLLINATIONS_TOKEN"),
            "openai", m, t, json_mode=False)))
    return out


def _chat(messages: list[dict], temperature: float = 0.3) -> tuple[str, str]:
    errors = []
    for name, fn in _providers():
        try:
            return fn(messages, temperature), name
        except Exception as e:  # сеть, лимит, неверный ключ
            errors.append(f"{name}: {e}")
    raise LLMUnavailable("; ".join(errors) or "нет настроенных провайдеров")


# ───────────────────────────── разбор и проверка ─────────────────────────────
def _extract_json(raw: str) -> dict:
    raw = re.sub(r"```(?:json)?", "", raw)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("LLM не вернула JSON")
    return json.loads(m.group(0))


def _clean_step(s: dict) -> dict | None:
    text = re.sub(r"\s+", " ", str(s.get("text", ""))).strip().rstrip(".")
    if not text:
        return None
    text = text[0].upper() + text[1:]
    tags = [str(t).strip() for t in s.get("tags", []) if str(t).strip()]
    return {
        "text": text,
        "hint": str(s.get("hint", "") or "").strip(),
        "scene": str(s.get("scene", "") or "").strip(),
        "scene_ru": str(s.get("scene_ru", "") or "").strip(),
        "emoji": str(s.get("emoji", "") or "").strip()[:4],
        "tags": tags,
    }


def _parse_steps(raw: str) -> list[dict]:
    """Совместимость со старым форматом: {"steps": [{"text", "tags"}]}."""
    data = _extract_json(raw)
    steps = []
    for s in data["steps"]:
        if not s.get("text") or not (s.get("tags") or s.get("scene")):
            continue
        st = _clean_step(s)
        if st:
            steps.append(st)
    if len(steps) < 5:
        raise ValueError(f"Получено {len(steps)} шагов вместо 5–8")
    return steps[:MAX_STEPS]


def parse_quest(raw: str) -> dict:
    data = _extract_json(raw)
    steps = [st for st in (_clean_step(s) for s in data.get("steps", [])) if st]
    if len(steps) < MIN_STEPS:
        raise ValueError(f"Получено {len(steps)} шагов, нужно минимум {MIN_STEPS}")
    return {
        "title": str(data.get("title", "")).strip(),
        "emoji": str(data.get("emoji", "") or "⭐").strip()[:4],
        "setting": str(data.get("setting", "") or "").strip(),
        "materials": [str(m).strip() for m in data.get("materials", []) if str(m).strip()][:6],
        "steps": steps[:MAX_STEPS],
    }


def step_problems(text: str) -> list[str]:
    """Что не так с текстом шага с точки зрения понятности для ребёнка."""
    problems = []
    low = text.lower()
    words = re.findall(r"[\w-]+", low)
    if len(words) > MAX_WORDS:
        problems.append(f"больше {MAX_WORDS} слов")
    for w in VAGUE_WORDS:
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", low):
            problems.append(f"размытое слово «{w}»")
    if words and words[0] in ("не", "нельзя"):
        problems.append("начинается с запрета")
    if "?" in text:
        problems.append("вопрос вместо действия")
    if re.search(r"\sи\s.+\sи\s", low) or low.count(",") >= 1:
        problems.append("похоже на несколько действий")
    return problems


def quest_problems(quest: dict) -> list[str]:
    out = []
    for i, s in enumerate(quest["steps"], 1):
        for p in step_problems(s["text"]):
            out.append(f"шаг {i} «{s['text']}»: {p}")
        if len(s.get("scene", "").split()) < 8:
            out.append(f"шаг {i}: описание картинки слишком короткое")
    return out


# ───────────────────────────── публичные функции ─────────────────────────────
def _child_line(child: dict | None) -> str:
    if not child:
        return ""
    parts = []
    if child.get("age"):
        parts.append(f"возраст {child['age']} лет")
    if child.get("gender") in ("мальчик", "девочка"):
        parts.append(child["gender"])
    return ("Ребёнок: " + ", ".join(parts) + ". На картинках рисуй именно такого ребёнка.\n") if parts else ""


def generate_quest(task: str, details: str = "", child: dict | None = None,
                   n_steps: int | None = None) -> dict:
    """Главная функция: задача → квест. Не бросает исключения при недоступном LLM,
    если есть подходящий шаблон."""
    user = (f"Задача: {task}\n"
            f"Детали от родителя (учти их в тексте и картинках): {details or 'нет'}\n"
            f"{_child_line(child)}"
            + (f"Количество шагов: ровно {n_steps}.\n" if n_steps else ""))
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user}]
    try:
        quest, provider, last_err = None, None, None
        for attempt in range(2):
            raw, provider = _chat(messages, temperature=0.3 + 0.3 * attempt)
            try:
                quest = parse_quest(raw)
                break
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                last_err = e
        if quest is None:
            raise ValueError(f"Модель вернула непонятный ответ: {last_err}")

        # Один раунд исправления, если текст размытый или картинки описаны бедно.
        problems = quest_problems(quest)
        if problems:
            messages += [{"role": "assistant", "content": raw},
                         {"role": "user", "content":
                          "Исправь эти нарушения правил и верни весь JSON заново:\n- "
                          + "\n- ".join(problems)}]
            try:
                fixed = parse_quest(_chat(messages, temperature=0.2)[0])
                if len(quest_problems(fixed)) < len(problems):
                    quest = fixed
            except Exception:
                pass

        quest["title"] = quest["title"] or task.strip().capitalize()
        quest["source"] = provider
        return _finalize(quest)
    except LLMUnavailable:
        tpl = templates.find_template(task)
        if tpl:
            q = templates.as_quest(tpl)
            q["source"] = "template"
            return _finalize(q)
        raise LLMUnavailable(
            "Сервис генерации шагов сейчас недоступен. Добавьте ANTHROPIC_API_KEY (лучшее "
            "качество) или GROQ_API_KEY в настройки, или выберите готовый квест из примеров.")


def describe_step(text: str, setting: str = "", details: str = "") -> dict:
    """Описать картинку для одного шага (после правки текста родителем)."""
    try:
        raw, _ = _chat([
            {"role": "system", "content": STEP_PROMPT},
            {"role": "user", "content":
             f"Текст шага: {text}\nМесто: {setting or 'дом'}\nДетали: {details or 'нет'}"},
        ], temperature=0.2)
        s = _clean_step(_extract_json(raw))
        if s and len(s["scene"].split()) >= 6:
            return s
    except Exception:
        pass
    from image_gen import legacy_scene
    return {"text": text, "hint": "", "scene": legacy_scene(text, []),
            "scene_ru": "", "emoji": "", "tags": []}


def _finalize(quest: dict) -> dict:
    for s in quest["steps"]:
        s.setdefault("hint", "")
        s.setdefault("emoji", "")
        s.setdefault("tags", [])
    return quest


def split_task(task: str, details: str = "") -> list[dict]:
    """Старый интерфейс: только список шагов."""
    return generate_quest(task, details)["steps"]
