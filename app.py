"""NeuroStep MVP — visual quest app for children with ASD."""
import streamlit as st

import generator as g
from matcher import match_illustration
from tts import speak_step

st.set_page_config(page_title="NeuroStep", page_icon="🧩", layout="centered")
st.markdown("""<style>
div.stButton > button {font-size:28px; padding:16px 0; width:100%; border-radius:16px;}
.step-text {font-size:38px; font-weight:700; text-align:center; margin:12px 0; line-height:1.3;}
</style>""", unsafe_allow_html=True)

ss = st.session_state
if "screen" not in ss:
    ss.screen = "home"


# ── HOME ──────────────────────────────────────────────────────────────────────
def screen_home():
    st.title("NeuroStep 🧩")
    st.write("Введите задачу — получите пошаговый квест для ребёнка.")

    saved = g.list_tasks()
    if saved:
        st.subheader("Готовые квесты")
        for d in saved:
            title, steps = g.load_task(d)
            if st.button(f"▶ {title}", key=str(d)):
                ss.steps = steps
                ss.task_title = title
                ss.current_step = 0
                ss.screen = "player"
                st.rerun()
        st.divider()

    task = st.text_input("Задача", placeholder="Почистить зубы / Собрать рюкзак / Поход к врачу")
    details = st.text_input("Детали (необязательно)", placeholder="синяя щётка, белая раковина")

    if st.button("✨ Создать квест", disabled=not task):
        with st.spinner("Составляю шаги…"):
            try:
                ss.steps = g.split_task(task, details)
                ss.task_title = task
                ss.current_step = 0
                ss.screen = "preview"
                st.rerun()
            except Exception as e:
                st.error(f"Не получилось составить шаги: {e}")


# ── PREVIEW ───────────────────────────────────────────────────────────────────
def screen_preview():
    st.title("Проверьте шаги")
    st.write("Убедитесь, что все шаги понятны ребёнку.")

    for i, s in enumerate(ss.steps):
        col1, col2 = st.columns([1, 3])
        col1.image(str(match_illustration(s["tags"])), width=100)
        ss.steps[i]["text"] = col2.text_input(f"Шаг {i+1}", s["text"], key=f"step_{i}")

    col_a, col_b = st.columns(2)
    if col_a.button("← Назад"):
        ss.screen = "home"
        st.rerun()
    if col_b.button("▶ Начать квест"):
        g.save_task(ss.task_title, ss.steps)
        ss.current_step = 0
        ss.screen = "player"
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

    st.progress(i / len(steps), f"Шаг {i+1} из {len(steps)}")
    img_path = match_illustration(steps[i]["tags"])
    st.image(str(img_path), use_container_width=True)
    st.markdown(f'<div class="step-text">{steps[i]["text"]}</div>', unsafe_allow_html=True)

    audio_path = speak_step(steps[i]["text"])
    if audio_path:
        col1, col2 = st.columns([1, 1])
        with col1:
            if st.button("🔊 Послушать"):
                st.audio(str(audio_path))
        with col2:
            if st.button("✅ Готово"):
                ss.current_step += 1
                st.rerun()
    else:
        if st.button("✅ Готово"):
            ss.current_step += 1
            st.rerun()


# ── FINALE ────────────────────────────────────────────────────────────────────
def screen_finale():
    st.balloons()
    st.markdown('<div class="step-text">Молодец! Всё получилось! 🎉</div>', unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    if col1.button("🔄 Ещё раз"):
        ss.current_step = 0
        ss.screen = "player"
        st.rerun()
    if col2.button("🏠 На главную"):
        ss.screen = "home"
        if "steps" in ss:
            del ss.steps
        st.rerun()


# ── ROUTER ────────────────────────────────────────────────────────────────────
screens = {
    "home": screen_home,
    "preview": screen_preview,
    "player": screen_player,
    "finale": screen_finale,
}
screens.get(ss.screen, screen_home)()
