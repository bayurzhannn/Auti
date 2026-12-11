"""NeuroStep — генерация шагов через LLM (без GPU/SDXL)."""
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

# local — модель работает локально (требует GPU).
# api   — через Hugging Face Inference Providers (нужен HF_TOKEN).
# groq  — через Groq API (бесплатно, нужен GROQ_API_KEY).
LLM_BACKEND = os.getenv("LLM_BACKEND", "groq")
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
LIBRARY = BASE_DIR / os.getenv("LIBRARY_DIR", "library")

SYSTEM_PROMPT = """Ты помогаешь ребёнку с расстройством аутистического спектра выполнить бытовую задачу.
Разбей задачу на 5–8 шагов. Верни ТОЛЬКО JSON без пояснений:
{"steps": [{"text": "...", "tags": ["...", "..."]}]}
Правила для "text" (читает ребёнок):
- на русском, повелительное наклонение, одно физическое действие, не больше 6 слов;
- конкретно и буквально, без метафор.
Правила для "tags" (для поиска картинки):
- 2–4 ключевых слова по-русски, существительные и глаголы;
- называй главный предмет и действие (например: ["щётка", "взять"] или ["вода", "кран", "открыть"]).
Последний шаг — результат задачи (задача выполнена)."""


# ---------- 1. Разбивка задачи на шаги ----------
def _parse_steps(raw: str) -> list[dict]:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("LLM не вернула JSON")
    steps = json.loads(m.group(0))["steps"]
    steps = [
        {"text": s["text"].strip(), "tags": [t.strip() for t in s.get("tags", [])]}
        for s in steps
        if s.get("text") and s.get("tags")
    ]
    if len(steps) < 5:
        raise ValueError(f"Получено {len(steps)} шагов вместо 5–8")
    return steps[:8]


_llm = None


def _get_llm():
    global _llm
    if _llm is None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        tok = AutoTokenizer.from_pretrained(LLM_MODEL)
        quant = {} if "bnb-4bit" in LLM_MODEL else {"quantization_config": BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16)}
        model = AutoModelForCausalLM.from_pretrained(LLM_MODEL, device_map="cuda", **quant)
        _llm = (tok, model)
    return _llm


def _chat_local(messages: list[dict], sample: bool) -> str:
    tok, model = _get_llm()
    ids = tok.apply_chat_template(messages, add_generation_prompt=True,
                                  return_tensors="pt", return_dict=True).to(model.device)
    out = model.generate(**ids, max_new_tokens=700, do_sample=sample,
                         **({"temperature": 0.7} if sample else {}))
    return tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)


def _chat_api(messages: list[dict], sample: bool) -> str:
    from huggingface_hub import InferenceClient

    token = os.getenv("HF_TOKEN")
    if not token:
        raise EnvironmentError("HF_TOKEN не найден в .env")
    resp = InferenceClient(api_key=token).chat_completion(
        model=LLM_MODEL, messages=messages, max_tokens=700,
        temperature=0.7 if sample else 0.0)
    return resp.choices[0].message.content


def _chat_groq(messages: list[dict], sample: bool) -> str:
    import urllib.request
    token = os.getenv("GROQ_API_KEY")
    if not token:
        raise EnvironmentError(
            "GROQ_API_KEY не найден в .env. "
            "Получите бесплатный ключ: https://console.groq.com/keys")
    body = json.dumps({
        "model": LLM_MODEL,
        "messages": messages,
        "max_tokens": 700,
        "temperature": 0.7 if sample else 0.0,
    }).encode()
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "NeuroStep/1.0 (compatible; Python/3.x)",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return data["choices"][0]["message"]["content"]


def split_task(task: str, details: str = "") -> list[dict]:
    if LLM_BACKEND == "groq":
        chat = _chat_groq
    elif LLM_BACKEND == "api":
        chat = _chat_api
    else:
        chat = _chat_local
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Задача: {task}\nДетали: {details or 'нет'}"},
    ]
    last_err = None
    for attempt in range(2):
        try:
            return _parse_steps(chat(messages, sample=attempt > 0))
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            last_err = e
    raise RuntimeError(f"Не удалось получить шаги: {last_err}")


# ---------- 2. Библиотека квестов ----------
def slug(task: str) -> str:
    s = re.sub(r"[^\w\s-]", "", task.lower()).strip()
    return re.sub(r"\s+", "_", s)[:40] or "task"


def save_task(task: str, steps: list[dict]) -> Path:
    d = LIBRARY / slug(task)
    d.mkdir(parents=True, exist_ok=True)
    (d / "steps.json").write_text(
        json.dumps({"task": task, "steps": steps}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return d


def list_tasks() -> list[Path]:
    return sorted(p for p in LIBRARY.glob("*") if (p / "steps.json").exists()) if LIBRARY.exists() else []


def load_task(d: Path) -> tuple[str, list[dict]]:
    data = json.loads((d / "steps.json").read_text(encoding="utf-8"))
    steps = [{"text": s["text"], "tags": s.get("tags", [])} for s in data["steps"]]
    return data["task"], steps
