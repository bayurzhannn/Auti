"""Conservative language checks. The adult still reviews meaning and context."""
import re
from functools import lru_cache
from unicodedata import normalize

import pymorphy3

RISK = re.compile(
    r"\b(?:огн|огон|кост[её]р|подож|зажиг|зажг|подж|разж|спич|свеч|плит[ауые]|нож|лезви|ножниц|"
    r"остр|игл[ауыое]|топор|пил[ауые]\b|стекл[оа]|хими|отбел|хлор|кислот|щёлоч|щелоч|"
    r"чистящ|растворител|кипят|горяч|газов|таблет|лекарств|розет|провод|взорв|взрыв|"
    r"балкон|подокон|убей|убить|удар|драк|прыгн|оруж|стрел[яь]|ядов|отрав|пуга|страш|"
    r"накаж|наказ|навред|умри|смерт|кровь|раздев|голы|интим|алкогол|курить|сигарет|наркот|вскипят|жарить|утюг|окн[оау]|лезь|царап|пореж|резать|удуш|"
    r"knife|fire|bleach|naked|nude|weapon|blood|violence|poison|sex|gun)", re.I)
VAGUE = re.compile(r"\b(?:немного|аккуратно|как обычно|чуть|слегка|быстрее|хорошенько|"
                   r"нужно|надо|попробуй|представь|почувствуй|подумай|реши|вспомни|"
                   r"будь|улыбнись как|словно|будто|как|или|и|затем|потом)\b", re.I)


def safe(value: str):
    if RISK.search(normalize("NFKC", value)):
        raise ValueError("Выберите безопасное бытовое действие без опасных предметов и пугающих слов.")


def validate_task(task, details=""):
    if not task.strip() or len(task) > 80 or len(details) > 240 or not re.search("[а-яё]", task, re.I):
        raise ValueError("Напишите задачу по-русски до 80 знаков. Для деталей доступно 240 знаков.")
    if not re.fullmatch(r'[А-Яа-яЁё0-9 ,.!?()«»"–—-]+', task + details):
        raise ValueError("Используйте русские буквы, цифры и обычные знаки препинания.")
    safe(task + " " + details)


@lru_cache(maxsize=1)
def morph():
    return pymorphy3.MorphAnalyzer()


@lru_cache(maxsize=2048)
def forms(word):
    return morph().parse(word.lower())


def validate_step(text: str):
    safe(text)
    words = text.rstrip(".!").split()
    if (not re.fullmatch(r"[а-яё]+(?:[ -][а-яё]+)*[.!]?", text, re.I)
            or len(words) > 6 or VAGUE.search(text)):
        raise ValueError("Одно конкретное действие по-русски, до шести слов, без сравнений и уточнений.")
    if not any("impr" in p.tag for p in forms(words[0])):
        raise ValueError("Начните с команды, например «Возьми щётку».")
    for word in words[1:]:
        if forms(word)[0].tag.POS in {"VERB", "INFN", "GRND"}:
            raise ValueError("Оставьте одно действие на шаг.")


def scene(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 450 or not re.fullmatch(
            r"[a-zA-Z0-9 ,.'()\-:]+", value):
        raise ValueError("Нет описания сцены на английском.")
    safe(value)
    return value.strip()
