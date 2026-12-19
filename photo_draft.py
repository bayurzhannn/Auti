"""Session-local state for one-photo drafts. No file is committed until adult sign-off."""
import hashlib
import time
from dataclasses import dataclass, field

import demo
import library
import privacy
import reference
from common import failure
from validation import validate_task, validate_step

PERSONAL = ("upload", "reference")


@dataclass
class Draft:
    from_home: bool
    scene: reference.Scene | None = None
    mode: str = ""
    colors: dict = field(default_factory=dict)
    pending: list = field(default_factory=list)
    frames: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    jobs: dict = field(default_factory=dict)
    until: float = 0
    phase: str = "setup"
    consent: bool = False

    def cancel(self):
        self.consent = False
        for future in self.jobs.values():
            future.cancel()
        self.jobs.clear()
        self.pending.clear()

    @staticmethod
    def targets(steps):
        return {i: s for i, s in enumerate(steps) if s.get("source") not in PERSONAL and not s.get("clip")}

    def set_photo(self, encoded, pool):
        self.cancel()
        self.scene = None
        self.errors.clear()
        self.frames.clear()
        self.jobs["analysis"] = pool.submit(reference.analyse, encoded)
        self.phase = "analysis"
        self.until = time.monotonic() + 30

    def begin(self, steps, event, pool, retry=False):
        eligible = self.targets(steps)
        if not self.scene or not eligible:
            raise ValueError("Добавьте фото и хотя бы один шаг без личного снимка.")
        mode = self.mode if retry else event.get("mode")
        if mode not in reference.options(list(eligible.values())):
            raise ValueError("Выберите доступный формат для этих шагов.")
        if mode == "cloud" and event.get("consent") is not True:
            raise ValueError("Подтвердите разрешение на отправку фото в OpenAI.")
        for s in steps:
            validate_step(s["text"])
        if not retry:
            self.colors = reference.palette(event.get("colors"))
            self.mode = mode
            self.frames.clear()
        self.errors.clear()
        self.pending = [(i, dict(s)) for i, s in eligible.items() if i not in self.frames]
        self.until = time.monotonic() + (180 if mode == "cloud" else 45)
        self.consent = mode == "cloud" and event.get("consent") is True
        self.phase = "render"
        self.schedule(pool)

    def schedule(self, pool):
        while self.pending and len(self.jobs) < 2:
            i, s = self.pending.pop(0)
            self.jobs[i] = pool.submit(reference.render, self.scene, s, self.mode,
                                       self.colors.copy(), self.consent)

    def poll(self, pool):
        expired = time.monotonic() >= self.until
        if self.phase == "analysis":
            future = self.jobs["analysis"]
            if future.done():
                self.jobs.clear()
                self.phase = "setup"
                self.scene = future.result()
                self.colors = self.scene.colors.copy()
            elif expired:
                self.cancel()
                self.phase = "setup"
                raise ValueError("Проверка снимка заняла слишком много времени. Выберите другой файл.")
            return
        if self.phase != "render":
            return
        for i, future in list(self.jobs.items()):
            if not future.done():
                continue
            self.jobs.pop(i)
            try:
                self.frames[i] = future.result()
            except Exception as exc:
                code = failure("reference generation", exc)
                if isinstance(exc, privacy.UnsafeFrame):
                    self.errors[i] = "Кадр скрыт при проверке лиц."
                elif code in (400, 401, 402, 403, 404, 429):
                    self.errors[i] = "Проверьте доступ к модели или лимит запросов."
                    for j, _ in self.pending:
                        self.errors[j] = "Запрос отменён."
                    self.pending.clear()
                else:
                    self.errors[i] = "Кадр не готов. Попробуйте ещё раз."
        if expired:
            for i in [*self.jobs, *(k for k, _ in self.pending)]:
                self.errors[i] = "Время ожидания истекло."
            self.cancel()
        self.schedule(pool)
        if not self.pending and not self.jobs:
            self.consent = False
            self.phase = "review"

    def describe(self, steps):
        eligible = self.targets(steps)
        modes = reference.options(list(eligible.values()))
        return dict(phase=self.phase, fromHome=self.from_home, presets=list(demo.QUESTS),
                    targetCount=len(eligible), kept=len(steps)-len(eligible), modes=modes, mode=self.mode,
                    colors=self.colors, found=self.scene.found if self.scene else [],
                    detected=bool(self.scene and self.scene.detected_brush),
                    photo=reference.photo_uri(self.scene.photo) if self.scene and self.phase == "setup" else "",
                    finished=len(self.frames)+len(self.errors), failed=len(self.errors),
                    series=[dict(text=steps[i]["text"], number=i+1, error=self.errors.get(i, ""),
                                 image=reference.photo_uri(self.frames[i]) if i in self.frames else "")
                            for i in eligible] if self.phase == "review" else [])

    def commit(self, title, steps, images, videos, reviewed):
        eligible = self.targets(steps)
        if self.phase != "review" or not eligible or set(eligible) != set(self.frames) or self.errors:
            raise ValueError("Дождитесь полной серии. Исходный квест сохранён.")
        if reviewed is not True:
            raise ValueError("Сначала просмотрите и подтвердите всю серию.")
        validate_task(title)
        revised, files, loops = [], [], []
        for i, old in enumerate(steps):
            validate_step(old["text"])
            step = dict(old)
            step["symbols"] = False
            if i in eligible:
                raw = self.frames[i]
                files.append(raw)
                loops.append(None)
                # Never reuse old scene descriptions or cloud settings for a new photograph.
                step = dict(text=step["text"], tags=step.get("tags", []), source="reference",
                            reviewed=hashlib.sha256(raw).hexdigest(), symbols=False)
            else:
                path = images[step["id"]]
                if privacy.review_needed(path, step) or (step.get("clip") and step.get("clip_reviewed") != step["clip"]):
                    raise ValueError("Проверьте свои файлы в редакторе перед продолжением.")
                files.append(path)
                loops.append(videos.get(step["id"]))
            step.pop("id", None)
            step.pop("retry", None)
            revised.append(step)
        return library.save_task(title, revised, files, clips=loops)
