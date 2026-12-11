"""NeuroStep MVP — visual quest app for children with ASD."""
import concurrent.futures
import time

import streamlit as st

import generator as g
from matcher import match_illustration
from tts import speak_step

st.set_page_config(
    page_title="NeuroStep",
    page_icon="🧩",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ── Global CSS ──────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700;800;900&display=swap');

html, body, [class*="css"] {
    font-family: 'Nunito', sans-serif !important;
}

/* Page background */
.stApp {
    background: linear-gradient(135deg, #667eea22 0%, #764ba222 50%, #f093fb11 100%);
    min-height: 100vh;
}

/* Main container */
.block-container {
    max-width: 680px !important;
    padding-top: 1.5rem !important;
    padding-bottom: 3rem !important;
}

/* Hide default streamlit chrome */
#MainMenu, footer, header {visibility: hidden;}

/* ── Buttons ── */
div.stButton > button {
    font-family: 'Nunito', sans-serif !important;
    font-weight: 800;
    font-size: 20px;
    padding: 14px 24px;
    border-radius: 20px;
    border: none;
    width: 100%;
    transition: transform 0.15s ease, box-shadow 0.15s ease;
    cursor: pointer;
}
div.stButton > button:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 25px rgba(0,0,0,0.15);
}
div.stButton > button:active { transform: translateY(0); }

/* Primary action button */
div[data-testid="stButton"]:has(button[kind="primary"]) > button,
div.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #667eea, #764ba2);
    color: white;
}

/* ── Cards ── */
.ns-card {
    background: white;
    border-radius: 24px;
    padding: 28px;
    margin: 12px 0;
    box-shadow: 0 4px 20px rgba(102,126,234,0.12);
    border: 2px solid rgba(102,126,234,0.08);
}

/* ── Home screen ── */
.ns-logo {
    text-align: center;
    font-size: 56px;
    margin: 8px 0 4px;
    line-height: 1;
}
.ns-title {
    text-align: center;
    font-size: 36px;
    font-weight: 900;
    background: linear-gradient(135deg, #667eea, #764ba2);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0 0 4px;
}
.ns-subtitle {
    text-align: center;
    font-size: 17px;
    color: #888;
    margin: 0 0 24px;
}

/* Saved quest button */
.ns-quest-btn button {
    background: linear-gradient(135deg, #f093fb22, #f5576c11) !important;
    border: 2px solid #f093fb66 !important;
    color: #5a3fa0 !important;
    text-align: left !important;
    font-size: 18px !important;
}
.ns-quest-btn button:hover {
    background: linear-gradient(135deg, #f093fb44, #f5576c22) !important;
    border-color: #f093fb !important;
}

/* New quest form */
.ns-form-card {
    background: white;
    border-radius: 24px;
    padding: 24px;
    box-shadow: 0 4px 20px rgba(102,126,234,0.10);
}
.stTextInput input {
    border-radius: 14px !important;
    border: 2px solid #e0e0e0 !important;
    font-size: 17px !important;
    padding: 12px 16px !important;
    font-family: 'Nunito', sans-serif !important;
    transition: border-color 0.2s;
}
.stTextInput input:focus {
    border-color: #667eea !important;
    box-shadow: 0 0 0 3px rgba(102,126,234,0.15) !important;
}

/* ── Player screen ── */
.ns-step-label {
    font-size: 15px;
    font-weight: 700;
    color: #667eea;
    text-align: center;
    letter-spacing: 1px;
    text-transform: uppercase;
    margin-bottom: 4px;
}
.ns-step-text {
    font-size: 36px;
    font-weight: 900;
    text-align: center;
    color: #2d1b69;
    line-height: 1.25;
    margin: 16px 0 20px;
}
.ns-img-wrap {
    display: flex;
    justify-content: center;
    margin: 12px 0;
}
.ns-img-wrap img {
    border-radius: 24px;
    box-shadow: 0 8px 32px rgba(102,126,234,0.18);
    max-height: 320px;
    object-fit: cover;
}

/* Progress dots */
.ns-dots {
    display: flex;
    justify-content: center;
    gap: 8px;
    margin: 16px 0 8px;
}
.ns-dot {
    width: 10px; height: 10px;
    border-radius: 50%;
    background: #e0e0f0;
}
.ns-dot.active { background: #667eea; transform: scale(1.3); }
.ns-dot.done   { background: #a78bfa; }

/* Done button */
.ns-done-btn button {
    background: linear-gradient(135deg, #43e97b, #38f9d7) !important;
    color: #1a4a3a !important;
    font-size: 24px !important;
    padding: 18px !important;
    border-radius: 24px !important;
}

/* Audio button */
.ns-audio-btn button {
    background: linear-gradient(135deg, #667eea, #764ba2) !important;
    color: white !important;
    font-size: 18px !important;
    border-radius: 20px !important;
}

/* Back button */
.ns-back-btn button {
    background: #f5f5ff !important;
    color: #667eea !important;
    border: 2px solid #e0e0ff !important;
    font-size: 17px !important;
}

/* ── Finale ── */
.ns-finale {
    text-align: center;
    padding: 32px 16px;
}
.ns-finale-emoji { font-size: 80px; margin-bottom: 8px; }
.ns-finale-title {
    font-size: 40px;
    font-weight: 900;
    background: linear-gradient(135deg, #f093fb, #f5576c);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 8px 0;
}
.ns-finale-sub { font-size: 20px; color: #888; margin: 4px 0 24px; }

/* Section headers */
.ns-section {
    font-size: 13px;
    font-weight: 800;
    color: #aaa;
    letter-spacing: 1.5px;
    text-transform: uppercase;
    margin: 20px 0 10px;
}

/* Spinner override */
.stSpinner > div { border-top-color: #667eea !important; }
</style>
""", unsafe_allow_html=True)

ss = st.session_state

@st.cache_resource
def _get_executor():
    return concurrent.futures.ThreadPoolExecutor(max_workers=4)
if "screen" not in ss:
    ss.screen = "home"


def _dots_html(total: int, current: int) -> str:
    dots = []
    for i in range(total):
        if i < current:
            dots.append('<div class="ns-dot done"></div>')
        elif i == current:
            dots.append('<div class="ns-dot active"></div>')
        else:
            dots.append('<div class="ns-dot"></div>')
    return f'<div class="ns-dots">{"".join(dots)}</div>'


def _get_image(step: dict) -> str:
    """Return image path: generated > matched > placeholder."""
    tags = step.get("tags", [])
    text = step.get("text", "")
    # Try generated image first (if token available)
    try:
        from image_gen import generate_step_image
        gen = generate_step_image(text, tags)
        if gen:
            return str(gen)
    except Exception:
        pass
    return str(match_illustration(tags))


# ── HOME ──────────────────────────────────────────────────────────────────────
def screen_home():
    st.markdown('<div class="ns-logo">🧩</div>', unsafe_allow_html=True)
    st.markdown('<div class="ns-title">NeuroStep</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="ns-subtitle">Пошаговые квесты для детей</div>',
        unsafe_allow_html=True,
    )

    # Saved quests
    saved = g.list_tasks()
    if saved:
        st.markdown('<div class="ns-section">📂 Готовые квесты</div>', unsafe_allow_html=True)
        for d in saved:
            title, steps = g.load_task(d)
            with st.container():
                st.markdown('<div class="ns-quest-btn">', unsafe_allow_html=True)
                if st.button(f"▶  {title}", key=f"sq_{d.name}", use_container_width=True):
                    ss.steps = steps
                    ss.task_title = title
                    ss.current_step = 0
                    ss.screen = "loading"
                    ss.pop("img_futures", None)
                    st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)

    # New quest
    st.markdown('<div class="ns-section">✨ Новый квест</div>', unsafe_allow_html=True)
    with st.container():
        st.markdown('<div class="ns-form-card">', unsafe_allow_html=True)
        task = st.text_input(
            "Задача",
            placeholder="Почистить зубы / Собрать рюкзак / Поход к врачу",
            label_visibility="collapsed",
        )
        details = st.text_input(
            "Детали",
            placeholder="Доп. детали — цвет щётки, особенности… (необязательно)",
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

    if st.button("✨ Создать квест", disabled=not task, use_container_width=True, type="primary"):
        with st.spinner("Составляю шаги…"):
            try:
                ss.steps = g.split_task(task, details)
                ss.task_title = task
                ss.current_step = 0
                ss.screen = "preview"
                st.rerun()
            except Exception as e:
                st.error(f"Не получилось составить шаги: {e}")


# ── LOADING (pre-generate images in background) ───────────────────────────────
def screen_loading():
    steps = ss.get("steps", [])
    total = len(steps)
    if not total:
        ss.screen = "player"
        st.rerun()
        return

    # Submit all generation jobs on first run
    if "img_futures" not in ss:
        ex = _get_executor()
        ss.img_futures = {i: ex.submit(_get_image, s) for i, s in enumerate(steps)}

    done = sum(1 for f in ss.img_futures.values() if f.done())

    st.markdown(
        "<div style='text-align:center;padding:40px 0'>", unsafe_allow_html=True
    )
    st.markdown("### 🖼️ Подготовка картинок...", unsafe_allow_html=True)
    st.progress(done / total)
    st.markdown(
        f"<div style='text-align:center;font-size:20px;color:#667eea'>"        f"<b>{done}</b> из <b>{total}</b></div>",
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)

    if done < total:
        time.sleep(1)
        st.rerun()
    else:
        ss.pop("img_futures", None)
        ss.screen = "player"
        st.rerun()


# ── PREVIEW ───────────────────────────────────────────────────────────────────
def screen_preview():
    st.markdown(
        '<div class="ns-title" style="font-size:28px">Проверьте шаги</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="ns-subtitle">Убедитесь, что всё понятно ребёнку. '
        'Картинки генерируются автоматически.</div>',
        unsafe_allow_html=True,
    )

    for i, s in enumerate(ss.steps):
        with st.container():
            st.markdown('<div class="ns-card">', unsafe_allow_html=True)
            col_img, col_text = st.columns([1, 3])
            with col_img:
                with st.spinner(""):
                    img_path = _get_image(s)
                st.image(img_path, width=110)
            with col_text:
                st.markdown(
                    f'<div style="font-size:13px;color:#aaa;font-weight:800;'
                    f'letter-spacing:1px">ШАГ {i+1}</div>',
                    unsafe_allow_html=True,
                )
                ss.steps[i]["text"] = st.text_input(
                    f"step_{i}",
                    s["text"],
                    key=f"edit_{i}",
                    label_visibility="collapsed",
                )
            st.markdown("</div>", unsafe_allow_html=True)

    st.write("")
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown('<div class="ns-back-btn">', unsafe_allow_html=True)
        if st.button("← Назад", use_container_width=True):
            ss.screen = "home"
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)
    with col_b:
        if st.button("▶ Начать квест", use_container_width=True, type="primary"):
            g.save_task(ss.task_title, ss.steps)
            ss.current_step = 0
            ss.screen = "loading"
            ss.pop("img_futures", None)
            st.rerun()


# ── PLAYER ────────────────────────────────────────────────────────────────────
def screen_player():
    if "steps" not in ss or not ss.steps:
        ss.screen = "home"
        st.rerun()
        return

    steps = ss.steps
    i = ss.current_step

    if i >= len(steps):
        ss.screen = "finale"
        st.rerun()
        return

    total = len(steps)

    # Header: task title + step counter
    st.markdown(
        f'<div class="ns-step-label">{ss.get("task_title", "Квест")} · '
        f'Шаг {i+1} из {total}</div>',
        unsafe_allow_html=True,
    )

    # Progress dots
    st.markdown(_dots_html(total, i), unsafe_allow_html=True)

    # Progress bar (slim)
    st.progress((i) / total)

    # Illustration
    with st.container():
        st.markdown('<div class="ns-card" style="padding:16px">', unsafe_allow_html=True)
        img_path = _get_image(steps[i])
        st.image(img_path, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)

    # Step text
    st.markdown(
        f'<div class="ns-step-text">{steps[i]["text"]}</div>',
        unsafe_allow_html=True,
    )

    # Buttons row
    audio_path = speak_step(steps[i]["text"])
    if audio_path:
        col1, col2 = st.columns([1, 2])
        with col1:
            st.markdown('<div class="ns-audio-btn">', unsafe_allow_html=True)
            if st.button("🔊", use_container_width=True):
                st.audio(str(audio_path))
            st.markdown("</div>", unsafe_allow_html=True)
        with col2:
            st.markdown('<div class="ns-done-btn">', unsafe_allow_html=True)
            if st.button("✅  Готово!", use_container_width=True):
                ss.current_step += 1
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)
    else:
        st.markdown('<div class="ns-done-btn">', unsafe_allow_html=True)
        if st.button("✅  Готово!", use_container_width=True):
            ss.current_step += 1
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    # Back link
    if st.button("← На главную", use_container_width=False):
        ss.screen = "home"
        st.rerun()


# ── FINALE ────────────────────────────────────────────────────────────────────
def screen_finale():
    st.balloons()
    st.markdown("""
    <div class="ns-finale">
        <div class="ns-finale-emoji">🏆</div>
        <div class="ns-finale-title">Молодец!</div>
        <div class="ns-finale-sub">Ты справился со всеми шагами! 🎉</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown(
        f'<div style="text-align:center;font-size:40px;margin:12px 0">⭐⭐⭐</div>',
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns(2)
    with col1:
        st.markdown('<div class="ns-back-btn">', unsafe_allow_html=True)
        if st.button("🔄 Ещё раз", use_container_width=True):
            ss.current_step = 0
            ss.screen = "player"
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)
    with col2:
        if st.button("🏠 На главную", use_container_width=True, type="primary"):
            ss.screen = "home"
            if "steps" in ss:
                del ss.steps
            st.rerun()


# ── ROUTER ────────────────────────────────────────────────────────────────────
screens = {
    "home": screen_home,
    "loading": screen_loading,
    "preview": screen_preview,
    "player": screen_player,
    "finale": screen_finale,
}
screens.get(ss.screen, screen_home)()
