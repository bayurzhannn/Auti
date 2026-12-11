"""NeuroStep — пошаговые визуальные квесты для детей с РАС.

Два режима:
  • ребёнок  — выбирает квест по картинке и проходит шаги по одному;
  • взрослый — создаёт квест, проверяет текст и картинки, управляет библиотекой.
"""
from __future__ import annotations

import concurrent.futures
import html
import io
import os
import uuid

import streamlit as st

# Секреты Streamlit Cloud → переменные окружения (до импорта модулей с ключами).
try:
    for _k, _v in st.secrets.items():
        if isinstance(_v, str):
            os.environ.setdefault(_k, _v)
except Exception:
    pass

import generator as g  # noqa: E402
import image_gen  # noqa: E402
import library as lib  # noqa: E402
import templates  # noqa: E402
from tts import VOICES, speak_step  # noqa: E402

st.set_page_config(page_title="NeuroStep", page_icon="🧩", layout="centered",
                   initial_sidebar_state="collapsed")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;700;800;900&display=swap');
html, body, [class*="css"], .stMarkdown, button, input, textarea { font-family: 'Nunito', sans-serif !important; }
.stApp { background: #f6f5fb; }
.block-container { max-width: 720px !important; padding-top: 1.2rem !important; padding-bottom: 4rem !important; }
#MainMenu, footer, header { visibility: hidden; }
div.stButton > button { font-weight: 800; border-radius: 16px; min-height: 48px; font-size: 17px; }
div.stButton > button[kind="primary"] { background: #5b4fc4; border: none; }
div.stButton > button[kind="primary"]:hover { background: #4a3fb0; }
.ns-title { text-align:center; font-size: 34px; font-weight: 900; color:#3b2f8f; margin: 0; }
.ns-sub { text-align:center; font-size: 17px; color:#6b6790; margin: 2px 0 18px; }
.ns-h { font-size: 13px; font-weight: 800; color:#8a86a8; letter-spacing: 1.4px; text-transform: uppercase; margin: 18px 0 8px; }
.ns-step-label { text-align:center; font-weight:800; color:#5b4fc4; font-size:16px; }
.ns-step-text { text-align:center; font-size: clamp(28px, 7vw, 40px); font-weight: 900; color:#2d2366; line-height:1.2; margin: 14px 0 14px; }
.ns-dots { display:flex; justify-content:center; gap:10px; margin: 10px 0 6px; flex-wrap: wrap; }
.ns-dot { width:14px; height:14px; border-radius:50%; background:#dcd9ee; }
.ns-dot.done { background:#9b92e0; } .ns-dot.now { background:#5b4fc4; outline: 3px solid #c9c3f3; }
.ns-then { display:flex; align-items:center; gap:10px; background:#fff; border-radius:16px; padding:10px 14px;
           border: 2px dashed #d6d2ef; color:#6b6790; font-size:17px; margin-top: 8px; }
.ns-then b { color:#3b2f8f; }
.ns-finale { text-align:center; padding: 24px 8px; }
.ns-finale .big { font-size: 84px; } .ns-finale .t { font-size: 42px; font-weight: 900; color:#3b2f8f; }
.ns-warn { color:#a15c00; font-size: 14px; }
.ns-muted { color:#7d7a99; font-size: 14px; }
[data-testid="stImage"] img { border-radius: 20px; }
@media (max-width: 640px) {
  .block-container { padding-left: 0.8rem !important; padding-right: 0.8rem !important; }
  .ns-title { font-size: 28px; }
}
</style>
""", unsafe_allow_html=True)

ss = st.session_state
ss.setdefault("screen", "home")
SETTINGS = lib.load_settings()


def go(screen: str) -> None:
    ss.screen = screen
    st.rerun()


@st.cache_resource
def _executor():
    return concurrent.futures.ThreadPoolExecutor(max_workers=4)


# ───────────────────────────── картинки ─────────────────────────────
def style_text() -> str:
    return image_gen.STYLES.get(SETTINGS.get("image_style"), image_gen.STYLE)


def step_image(quest: dict, i: int) -> str:
    """Путь к картинке шага: сохранённая → сгенерированная → карточка с текстом."""
    s = quest["steps"][i]
    p = s.get("image_path")
    if p and os.path.exists(p):
        return p
    return str(image_gen.make_card(s["text"], i + 1))


def room_of(q: dict):
    """Фото комнаты квеста: байты (черновик) или путь (сохранённый квест)."""
    return q.get("room_bytes") or q.get("room_path") or None


def _explain(err: str) -> str:
    e = err.lower()
    if "429" in e or "quota" in e or "exhausted" in e or "402" in e or "credit" in e:
        return "закончился бесплатный лимит (нужно подождать или включить оплату)"
    if "403" in e or "permission" in e or "forbidden" in e:
        return ("у токена нет нужных прав. Для Hugging Face создайте Fine-grained токен "
                "с галочкой «Make calls to Inference Providers»")
    if "401" in e or "invalid" in e or "unauthorized" in e:
        return "ключ неверный — скопируйте его заново без пробелов"
    return err[:200]


def image_problem_text() -> str:
    """Понятное объяснение, почему картинки не нарисовались."""
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("HF_TOKEN")):
        return ("Не задан ни GEMINI_API_KEY, ни HF_TOKEN. Добавьте токен в Secrets "
                "(Manage app → ⋮ → Settings → Secrets), сайт перезапустится сам.")
    parts = [f"**{name}:** {_explain(err)}" for name, err in image_gen.LAST_ERROR.items()]
    return "  \n".join(parts) if parts else "Сервисы картинок не ответили — попробуйте ещё раз."


def gemini_on() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


def _gen_one(quest: dict, s: dict) -> str:
    seed = quest.get("seed", 0) + 1000 * s.get("variant", 0)
    first = quest["steps"][0] if quest.get("steps") else None
    # Картинка первого шага — образец для остальных: тот же ребёнок и стиль (только Gemini).
    ref = first.get("image_path") if gemini_on() and first is not None and first is not s else None
    p = image_gen.generate_step_image(s, setting=quest.get("setting", ""), seed=seed,
                                      style=style_text(), room_photo=room_of(quest),
                                      style_ref=ref or None)
    return str(p) if p else ""


def generate_missing_images(quest: dict, force: bool = False) -> int:
    """Нарисовать картинки для шагов без картинки. Возвращает число неудач."""
    todo = [s for s in quest["steps"] if force or not s.get("image_path")]
    if not todo:
        return 0
    total, done, failed = len(todo), 0, 0
    bar = st.progress(0.0, text=f"Рисую картинки: 0 из {total}")

    def finish(s, path):
        nonlocal done, failed
        s["image_path"] = path
        done += 1
        failed += not path
        bar.progress(done / total, text=f"Рисую картинки: {done} из {total}")

    # С Gemini сначала рисуем первый шаг: он станет образцом для остальных.
    if gemini_on() and todo[0] is quest["steps"][0]:
        s0 = todo.pop(0)
        try:
            finish(s0, _gen_one(quest, s0))
        except Exception:
            finish(s0, "")
    futures = {_executor().submit(_gen_one, quest, s): s for s in todo}
    for f in concurrent.futures.as_completed(futures):
        try:
            finish(futures[f], f.result())
        except Exception:
            finish(futures[f], "")
    bar.empty()
    return failed


# ───────────────────────────── общие элементы ─────────────────────────────
def dots(total: int, cur: int) -> str:
    cls = lambda i: "done" if i < cur else ("now" if i == cur else "")  # noqa: E731
    return '<div class="ns-dots">' + "".join(
        f'<div class="ns-dot {cls(i)}"></div>' for i in range(total)) + "</div>"


def child_name() -> str:
    return (SETTINGS.get("child_name") or "").strip()


def new_draft(quest: dict, task: str = "", details: str = "") -> dict:
    q = dict(quest)
    q["task"] = task or q.get("title", "")
    q["details"] = details
    q.setdefault("seed", image_gen.seed_for(q["title"]))
    q["steps"] = [dict(s, uid=s.get("uid") or uuid.uuid4().hex[:8]) for s in q["steps"]]
    return q


# ═════════════════════════════ РЕБЁНОК ═════════════════════════════
def screen_home():
    st.markdown('<div class="ns-title">🧩 NeuroStep</div>', unsafe_allow_html=True)
    name = child_name()
    st.markdown(f'<div class="ns-sub">{"Привет, " + html.escape(name) + "! " if name else ""}'
                f'Выбери, что будем делать</div>', unsafe_allow_html=True)

    quests = lib.list_quests()
    if not quests:
        st.info("Здесь пока нет квестов. Взрослый может создать первый квест — это займёт минуту.")
        if st.button("👤 Создать первый квест", type="primary", width="stretch"):
            ss.parent_ok = not SETTINGS.get("parent_pin")
            go("parent" if ss.parent_ok else "gate")
        return

    cols = st.columns(2, gap="medium")
    for n, q in enumerate(quests):
        with cols[n % 2]:
            with st.container(border=True):
                st.image(step_image(q, 0), width="stretch")
                if st.button(f"{q['emoji']}  {q['title']}", key=f"play_{q['id']}",
                             type="primary", width="stretch"):
                    start_quest(q)

    st.write("")
    if st.button("👤 Для взрослых", width="content"):
        go("parent" if ss.get("parent_ok") or not SETTINGS.get("parent_pin") else "gate")


def start_quest(q: dict):
    ss.quest = q
    ss.current_step = 0
    go("prepare" if q.get("materials") else "player")


def screen_prepare():
    q = ss.quest
    st.markdown(f'<div class="ns-title">{q["emoji"]} {html.escape(q["title"])}</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="ns-sub">Сначала приготовь:</div>', unsafe_allow_html=True)
    with st.container(border=True):
        for m in q["materials"]:
            st.markdown(f"<div style='font-size:24px;font-weight:800;color:#2d2366;padding:4px 0'>"
                        f"☐ {html.escape(m)}</div>", unsafe_allow_html=True)
    st.markdown(f'<div class="ns-sub" style="margin-top:12px">Всего шагов: {len(q["steps"])}</div>',
                unsafe_allow_html=True)
    if st.button("▶  Всё готово, начинаем", type="primary", width="stretch"):
        go("player")
    if st.button("← Назад", width="content"):
        go("home")


def screen_player():
    q = ss.get("quest")
    if not q:
        go("home")
    steps, i, total = q["steps"], ss.current_step, len(q["steps"])
    if i >= total:
        if q.get("id"):
            lib.record_run(q["id"])
        go("finale")

    s = steps[i]
    st.markdown(f'<div class="ns-step-label">{q["emoji"]} {html.escape(q["title"])} · '
                f'шаг {i + 1} из {total}</div>', unsafe_allow_html=True)
    st.markdown(dots(total, i), unsafe_allow_html=True)
    st.image(step_image(q, i), width="stretch")
    st.markdown(f'<div class="ns-step-text">{html.escape(s["text"])}</div>', unsafe_allow_html=True)

    audio = speak_step(s["text"], SETTINGS.get("voice", "ru-RU-SvetlanaNeural"))
    if audio:
        st.audio(str(audio), format="audio/mp3", autoplay=bool(SETTINGS.get("auto_voice", True)))

    if st.button("✅  Готово!", type="primary", width="stretch", key=f"done_{i}"):
        ss.current_step += 1
        st.rerun()

    if SETTINGS.get("show_next", True) and i + 1 < total:
        nxt = steps[i + 1]
        st.markdown(f'<div class="ns-then">Потом: <b>{html.escape(nxt.get("emoji") or "➡️")} '
                    f'{html.escape(nxt["text"])}</b></div>', unsafe_allow_html=True)

    st.write("")
    c1, c2 = st.columns(2)
    with c1:
        if i > 0 and st.button("↩ Предыдущий шаг", width="stretch"):
            ss.current_step -= 1
            st.rerun()
    with c2:
        if st.button("🏠 Выйти", width="stretch"):
            go("home")


def screen_finale():
    q = ss.get("quest") or {"title": "", "emoji": "⭐"}
    if SETTINGS.get("celebrate", True):
        st.balloons()
    name = child_name()
    st.markdown(f"""<div class="ns-finale"><div class="big">🏆</div>
        <div class="t">{"Молодец, " + html.escape(name) + "!" if name else "Молодец!"}</div>
        <div class="ns-sub">Ты сделал все шаги: {html.escape(q["title"])} {q["emoji"]}</div>
        <div style="font-size:44px">⭐⭐⭐</div></div>""", unsafe_allow_html=True)
    praise = speak_step(f"Молодец{', ' + name if name else ''}! Всё получилось!",
                        SETTINGS.get("voice", "ru-RU-SvetlanaNeural"))
    if praise:
        st.audio(str(praise), format="audio/mp3", autoplay=bool(SETTINGS.get("auto_voice", True)))
    c1, c2 = st.columns(2)
    with c1:
        if st.button("🔄 Ещё раз", width="stretch"):
            ss.current_step = 0
            go("player")
    with c2:
        if st.button("🏠 На главную", type="primary", width="stretch"):
            go("home")


# ═════════════════════════════ ВЗРОСЛЫЙ ═════════════════════════════
def screen_gate():
    st.markdown('<div class="ns-title">👤 Для взрослых</div>', unsafe_allow_html=True)
    pin = st.text_input("PIN-код", type="password", max_chars=8)
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Войти", type="primary", width="stretch"):
            if pin == SETTINGS.get("parent_pin"):
                ss.parent_ok = True
                go("parent")
            st.error("Неверный PIN")
    with c2:
        if st.button("← Назад", width="stretch"):
            go("home")


def screen_parent():
    st.markdown('<div class="ns-title">👤 Для взрослых</div>', unsafe_allow_html=True)
    if st.button("← К выбору квестов (режим ребёнка)"):
        go("home")
    tab_new, tab_lib, tab_set = st.tabs(["✨ Новый квест", "📚 Мои квесты", "⚙️ Настройки"])
    with tab_new:
        parent_new()
    with tab_lib:
        parent_library()
    with tab_set:
        parent_settings()


def room_uploader(key: str) -> bytes | None:
    """Загрузка фото комнаты. Возвращает байты JPEG или None."""
    if not gemini_on():
        st.caption("📷 Фото комнаты можно будет добавить, когда в настройках сервера есть "
                   "GEMINI_API_KEY: тогда картинки рисуются в вашей настоящей комнате.")
        return None
    f = st.file_uploader(
        "📷 Фото места, где ребёнок делает задачу (необязательно)",
        type=["jpg", "jpeg", "png", "webp"], key=key,
        help="Картинки нарисуют в этой комнате, и ребёнок её узнает. Фото отправляется в Google "
             "Gemini только для рисования. Лучше без людей в кадре.")
    if not f:
        return None
    try:
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
        img.thumbnail((1280, 1280))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        st.image(buf.getvalue(), width=220)
        return buf.getvalue()
    except Exception:
        st.warning("Не получилось открыть это фото. Попробуйте другой файл (JPG или PNG).")
        return None


def parent_new():
    st.markdown('<div class="ns-h">Что должен сделать ребёнок?</div>', unsafe_allow_html=True)
    task = st.text_input("Задача", placeholder="Например: помыть яблоко, сходить в душ, полить цветок",
                         label_visibility="collapsed")
    details = st.text_area(
        "Детали обстановки (сделают картинки точнее)",
        placeholder="Как выглядят предметы и место: «синяя щётка, белая круглая раковина, "
                    "полотенце жёлтое на крючке». Что ребёнок уже умеет, чего боится.",
        height=90)
    n = st.select_slider("Сколько шагов", options=["Авто", 4, 5, 6, 7, 8], value="Авто")
    room = room_uploader("new_room")
    if st.button("✨ Составить шаги и картинки", type="primary", width="stretch",
                 disabled=not task.strip()):
        child = {"age": SETTINGS.get("child_age"), "gender": SETTINGS.get("child_gender")}
        with st.spinner("Составляю шаги…"):
            try:
                quest = g.generate_quest(task.strip(), details.strip(), child,
                                         None if n == "Авто" else int(n))
            except g.LLMUnavailable as e:
                st.error(str(e))
                return
            except Exception as e:
                st.error(f"Не получилось составить шаги. Попробуйте ещё раз или переформулируйте "
                         f"задачу. ({e})")
                return
        if quest.get("source") == "template":
            st.info("Сервис генерации недоступен, поэтому взят готовый проверенный квест. "
                    "Его можно отредактировать.")
        ss.draft = new_draft(quest, task.strip(), details.strip())
        if room:
            ss.draft["room_bytes"] = room
        ss.draft_need_images = True
        go("editor")

    st.markdown('<div class="ns-h">Или возьмите готовый квест</div>', unsafe_allow_html=True)
    cols = st.columns(len(templates.TEMPLATES))
    for c, tpl in zip(cols, templates.TEMPLATES):
        with c:
            if st.button(f"{tpl['emoji']}\n{tpl['title']}", key=f"tpl_{tpl['title']}",
                         width="stretch"):
                ss.draft = new_draft(templates.as_quest(tpl))
                if room:
                    ss.draft["room_bytes"] = room
                ss.draft_need_images = True
                go("editor")


def parent_library():
    quests = lib.list_quests()
    if not quests:
        st.caption("Пока пусто. Создайте квест во вкладке «Новый квест».")
        return
    for q in quests:
        with st.container(border=True):
            c_img, c_txt = st.columns([1, 3], vertical_alignment="center")
            with c_img:
                st.image(step_image(q, 0), width="stretch")
            with c_txt:
                st.markdown(f"**{q['emoji']} {html.escape(q['title'])}**  \n"
                            f"<span class='ns-muted'>{len(q['steps'])} шагов · пройден "
                            f"{q.get('runs', 0)} раз"
                            f"{' · последний раз ' + q['last_run'] if q.get('last_run') else ''}"
                            f"</span>", unsafe_allow_html=True)
                b1, b2, b3 = st.columns(3)
                with b1:
                    if st.button("▶ Запустить", key=f"r_{q['id']}", width="stretch"):
                        start_quest(q)
                with b2:
                    if st.button("✏️ Изменить", key=f"e_{q['id']}", width="stretch"):
                        ss.draft = new_draft(q, q.get("task", ""), q.get("details", ""))
                        ss.draft_need_images = False
                        go("editor")
                with b3:
                    if ss.get("confirm_del") == q["id"]:
                        if st.button("Точно удалить", key=f"dd_{q['id']}", type="primary",
                                     width="stretch"):
                            lib.delete_quest(q["id"])
                            ss.confirm_del = None
                            st.rerun()
                    elif st.button("🗑 Удалить", key=f"d_{q['id']}", width="stretch"):
                        ss.confirm_del = q["id"]
                        st.rerun()


def parent_settings():
    s = dict(SETTINGS)
    s["child_name"] = st.text_input("Имя ребёнка (для похвалы)", s["child_name"])
    c1, c2 = st.columns(2)
    with c1:
        s["child_age"] = st.text_input("Возраст", s["child_age"])
    with c2:
        opts = ["не важно", "мальчик", "девочка"]
        s["child_gender"] = st.selectbox("На картинках рисовать", opts,
                                         index=opts.index(s["child_gender"]) if s["child_gender"] in opts else 0)
    names = list(VOICES)
    cur = next((k for k, v in VOICES.items() if v == s["voice"]), names[0])
    s["voice"] = VOICES[st.selectbox("Голос озвучки", names, index=names.index(cur))]
    styles = list(image_gen.STYLES)
    s["image_style"] = st.selectbox("Стиль картинок", styles,
                                    index=styles.index(s["image_style"]) if s["image_style"] in styles else 0)
    s["auto_voice"] = st.toggle("Озвучивать шаг автоматически", s["auto_voice"])
    s["show_next"] = st.toggle("Показывать следующий шаг («Потом: …»)", s["show_next"])
    s["celebrate"] = st.toggle("Шарики на финале (выключите, если ребёнка это перевозбуждает)",
                               s["celebrate"])
    s["parent_pin"] = st.text_input("PIN для входа взрослых (пусто — без PIN)", s["parent_pin"],
                                    type="password", max_chars=8)
    if st.button("💾 Сохранить настройки", type="primary"):
        lib.save_settings(s)
        st.success("Сохранено")
        st.rerun()


# ───────────────────────────── редактор квеста ─────────────────────────────
def _sync_widgets(q: dict):
    for s in q["steps"]:
        u = s["uid"]
        for f in ("text", "hint", "scene"):
            if f"{f}_{u}" in ss:
                s[f] = ss[f"{f}_{u}"].strip()


def _set_widget(s: dict):
    """Виджеты нельзя менять после отрисовки — откладываем до следующего прогона."""
    pend = ss.setdefault("pending_widgets", {})
    for f in ("text", "hint", "scene"):
        pend[f"{f}_{s['uid']}"] = s.get(f, "")


def screen_editor():
    q = ss.get("draft")
    if not q:
        go("parent")
    for k, v in ss.pop("pending_widgets", {}).items():
        ss[k] = v
    _sync_widgets(q)

    st.markdown('<div class="ns-title" style="font-size:28px">Проверьте квест</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="ns-sub">Ребёнок увидит ровно эти слова и картинки. '
                'Исправьте всё, что не похоже на ваш дом.</div>', unsafe_allow_html=True)

    force = ss.pop("draft_need_images_force", False)
    if ss.pop("draft_need_images", False) or force:
        failed = generate_missing_images(q, force=force)
        if failed:
            st.warning(f"{failed} картинок не удалось нарисовать — вместо них карточка с текстом. "
                       "Нажмите «↻ Перерисовать» у шага, чтобы попробовать снова.\n\n"
                       + image_problem_text())

    c1, c2 = st.columns([1, 4])
    with c1:
        q["emoji"] = st.text_input("Значок", q.get("emoji", "⭐"), max_chars=4)
    with c2:
        q["title"] = st.text_input("Название квеста", q["title"])
    mats = st.text_input("Что приготовить заранее (через запятую)", ", ".join(q.get("materials", [])))
    q["materials"] = [m.strip() for m in mats.split(",") if m.strip()]

    if gemini_on():
        with st.expander("📷 Фото комнаты" + (" (добавлено)" if room_of(q) else "")):
            cur = room_of(q)
            if cur:
                st.image(cur, width=240)
                if st.button("Убрать фото и перерисовать всё", key="room_rm"):
                    q.pop("room_bytes", None)
                    q.pop("room_path", None)
                    q["room_removed"] = True
                    ss.draft_need_images_force = True
                    st.rerun()
            new_room = room_uploader("ed_room_" + str(ss.get("room_ver", 0)))
            if new_room and st.button("Нарисовать все шаги в этой комнате", type="primary",
                                      key="room_apply"):
                q["room_bytes"] = new_room
                q.pop("room_removed", None)
                ss.room_ver = ss.get("room_ver", 0) + 1
                ss.draft_need_images_force = True
                st.rerun()

    for i, s in enumerate(list(q["steps"])):
        u = s["uid"]
        with st.container(border=True):
            ci, ct = st.columns([2, 3])
            with ci:
                st.image(step_image(q, i), width="stretch")
            with ct:
                st.markdown(f"**Шаг {i + 1}** {s.get('emoji', '')}")
                ss.setdefault(f"text_{u}", s["text"])
                st.text_input("Текст для ребёнка", key=f"text_{u}")
                for p in g.step_problems(ss[f"text_{u}"]):
                    st.markdown(f"<div class='ns-warn'>⚠️ {p}</div>", unsafe_allow_html=True)
                ss.setdefault(f"hint_{u}", s.get("hint", ""))
                st.text_input("Подсказка для взрослого", key=f"hint_{u}")
            if s.get("scene_ru"):
                st.markdown(f"<div class='ns-muted'>🖼 На картинке: {html.escape(s['scene_ru'])}</div>",
                            unsafe_allow_html=True)
            with st.expander("Описание картинки для генератора (можно править)"):
                ss.setdefault(f"scene_{u}", s.get("scene", ""))
                st.text_area("scene", key=f"scene_{u}", height=90, label_visibility="collapsed")

            b = st.columns(5)
            if b[0].button("↻ Перерисовать", key=f"rg_{u}", width="stretch",
                           help="Другая версия картинки по тому же описанию"):
                s["variant"] = s.get("variant", 0) + 1
                with st.spinner("Рисую…"):
                    s["image_path"] = _gen_one(q, s)
                if not s["image_path"]:
                    st.warning("Сервис картинок не ответил. Попробуйте ещё раз через минуту.")
                else:
                    st.rerun()
            if b[1].button("✍️ По тексту", key=f"rd_{u}", width="stretch",
                           help="Заново описать картинку по исправленному тексту шага"):
                with st.spinner("Описываю и рисую…"):
                    new = g.describe_step(s["text"], q.get("setting", ""), q.get("details", ""))
                    s.update({k: new[k] for k in ("scene", "scene_ru") if new.get(k)})
                    if new.get("text") and not g.step_problems(new["text"]):
                        s["text"] = new["text"]
                    _set_widget(s)
                    s["image_path"] = _gen_one(q, s)
                st.rerun()
            if b[2].button("↑", key=f"up_{u}", width="stretch", disabled=i == 0):
                q["steps"][i - 1], q["steps"][i] = q["steps"][i], q["steps"][i - 1]
                st.rerun()
            if b[3].button("↓", key=f"dn_{u}", width="stretch", disabled=i == len(q["steps"]) - 1):
                q["steps"][i + 1], q["steps"][i] = q["steps"][i], q["steps"][i + 1]
                st.rerun()
            if b[4].button("🗑", key=f"rm_{u}", width="stretch", disabled=len(q["steps"]) <= 2):
                q["steps"].pop(i)
                st.rerun()

    with st.container(border=True):
        new_text = st.text_input("➕ Добавить шаг в конец", placeholder="Например: Повесь полотенце")
        if st.button("Добавить шаг", disabled=not new_text.strip()):
            with st.spinner("Описываю картинку…"):
                s = g.describe_step(new_text.strip(), q.get("setting", ""), q.get("details", ""))
                s["text"] = new_text.strip()
                s["uid"] = uuid.uuid4().hex[:8]
                s["image_path"] = _gen_one(q, s)
            q["steps"].append(s)
            st.rerun()

    problems = sum(len(g.step_problems(s["text"])) for s in q["steps"])
    if problems:
        st.markdown(f"<div class='ns-warn'>⚠️ Замечаний к текстам: {problems}. Можно сохранить и так, "
                    f"но короткие конкретные фразы ребёнку понятнее.</div>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("← Отмена", width="stretch"):
            ss.draft = None
            go("parent")
    with c2:
        if st.button("💾 Сохранить", width="stretch"):
            q["id"] = lib.save_quest(q)
            st.toast("Квест сохранён")
            ss.draft = None
            go("parent")
    with c3:
        if st.button("▶ Сохранить и начать", type="primary", width="stretch"):
            qid = lib.save_quest(q)
            ss.draft = None
            start_quest(lib.load_quest(qid))


# ───────────────────────────── маршрутизация ─────────────────────────────
PARENT_SCREENS = {"parent", "editor"}
if ss.screen in PARENT_SCREENS and SETTINGS.get("parent_pin") and not ss.get("parent_ok"):
    ss.screen = "gate"

{
    "home": screen_home, "prepare": screen_prepare, "player": screen_player,
    "finale": screen_finale, "gate": screen_gate, "parent": screen_parent,
    "editor": screen_editor,
}.get(ss.screen, screen_home)()
