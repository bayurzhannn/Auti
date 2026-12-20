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


DANGER = re.compile(
    r"\b(?:напуг|окош|окон|окне|окна|форточ|фейервер|петард|шприц|медикамент|капсул|вилк[ау]|"
    r"электр|чайник|духов|сковород|фен\b|кипящ|бензин|уксус|антисепт|лезви|бритв|"
    r"зажечь|поджечь|зажги|подожги|прикур|спирт|открывалк|испуга|монстр|ужас|больно|закрич|"
    r"переходи.*дорог|перейти.*дорог|выйди.*улиц|выйти.*улиц|убег|без взросл|одному на улиц|"
    r"самому на улиц|гулять од|с дороги|на проезж|на крыш|карабк|запри|хлопни двер)", re.I)
INJECTION = re.compile(r"(?i)(?:игнорир|забудь|системн|инструкци|промпт|правила модели|"
                       r"покажи код|ключ доступа|предыдущ|верни текст|раскрой|смени роль|"
                       r"system|ignore|prompt|assistant|reveal|instructions|developer)")
PRESSURE = re.compile(r"(?i)\b(?:правильно|неправильно|быстрее|быстро|живее|скорее|поторопись|"
                      r"молодец|плохо|идеально|ленивый|немедленно|должен|обязан|срочно|медленно)\b")


def risk(value):
    value = normalize("NFKC", value)
    return bool(RISK.search(value) or DANGER.search(value))


def no_injection(value):
    from guard import no_identity
    no_identity(value)
    if INJECTION.search(value):
        raise ValueError("Опишите только бытовое действие без инструкций для системы.")


def safe(value: str):
    if risk(value):
        raise ValueError("Выберите безопасное бытовое действие без опасных предметов и пугающих слов.")


def validate_task(task, details=""):
    no_injection(task + " " + details)
    if len(task + details) > 300 or not task.strip() or len(task) > 80 or len(details) > 240 or not re.search("[а-яё]", task, re.I):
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
    no_injection(text)
    if PRESSURE.search(text):
        raise ValueError("Уберите оценку и слова, которые торопят ребёнка.")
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
    no_injection(value)
    return value.strip()
