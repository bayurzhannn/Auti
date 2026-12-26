"""Session-local state for one-photo drafts. No file is committed until adult sign-off."""
import hashlib
import time
from dataclasses import dataclass, field, replace

import demo
import library
import privacy
import room_photo
import reference
import series
from common import failure, open_test
from validation import validate_task, validate_step

PERSONAL = ("upload", "reference")
SCALES = (82, 100, 118)


def deadline(seconds):
    """The free test server has a tenth of a processor, so the same work takes longer."""
    return time.monotonic() + seconds * (10 if open_test() else 1)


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
    local_only: bool = False
    teaching_model: bool | None = None
    detailed: bool = False

    def cancel(self):
        self.consent = False
        for future in self.jobs.values():
            future.cancel()
        self.jobs.clear()
        self.pending.clear()

    @staticmethod
    def targets(steps):
        return {i: s for i, s in enumerate(steps) if s.get("source") not in PERSONAL and not s.get("clip")}

    def modes(self, eligible):
        return [mode for mode in reference.options(list(eligible.values()))
                if mode != "cloud" or not self.local_only]

    def set_sheet(self, steps, pool, encoded=None, example=None, *, local=False):
        eligible = self.targets(steps)
        if local and (not example or example not in series.prepared() or len(eligible) != len(steps)):
            raise ValueError("Выберите доступную серию в библиотеке.")
        if not eligible or (not example and not self.scene):
            raise ValueError("Сначала выберите фото обстановки.")
        if example and (not self.from_home or example not in series.EXAMPLES or
                        [s["text"] for s in steps] != [s["text"] for s in demo.steps(example)]):
            raise ValueError("Выберите пример из библиотеки.")
        for step in eligible.values():
            validate_step(step["text"])
        self.cancel()
        self.frames.clear()
        self.errors.clear()
        self.mode = "prepared" if local else ("example" if example else "sheet")
        self.local_only = self.local_only or local
        self.jobs["sheet"] = pool.submit(series.load, list(eligible), encoded, example, local=local)
        self.phase = "unpack"
        self.until = deadline(45)

    def set_photo(self, encoded, pool, *, checked_photo=None):
        self.cancel()
        self.scene = None
        self.mode = ""
        self.errors.clear()
        self.frames.clear()
        if self.local_only and checked_photo is not None:
            self.jobs["analysis"] = pool.submit(reference.analyse_checked, checked_photo)
        else:
            self.jobs["analysis"] = pool.submit(reference.analyse, encoded)
        self.phase = "analysis"
        self.until = deadline(30)

    def begin(self, steps, event, pool, retry=False):
        eligible = self.targets(steps)
        if not self.scene or not eligible:
            raise ValueError("Добавьте фото и хотя бы один шаг без личного снимка.")
        mode = self.mode if retry else event.get("mode")
        if mode not in self.modes(eligible):
            raise ValueError("Выберите доступный формат для этих шагов.")
        if mode == "cloud" and event.get("consent") is not True:
            raise ValueError("Подтвердите разрешение на отправку фото в OpenAI.")
        for s in steps:
            validate_step(s["text"])
        if not retry:
            colors = reference.palette(event.get("colors"))
            if mode != "cloud" and any(k in event for k in room_photo.LIMITS):
                material = self.scene.material
                room = room_photo.adjust_points(material.room, event)
                self.scene = replace(self.scene, material=replace(material, room=room))
            if type(event.get("teachingModel")) is bool:
                self.teaching_model = event["teachingModel"]
            self.colors = colors
            self.mode = mode
            self.frames.clear()
        if self.teaching_model is not None:
            eligible = {i: dict(s, model=self.teaching_model) if reference.card(s) == "teeth" else s
                        for i, s in eligible.items()}
        self.errors.clear()
        self.until = deadline(180 if mode == "cloud" else 45)
        self.consent = mode == "cloud" and event.get("consent") is True
        self.detailed = self.consent and event.get("detailed") is True
        if mode == "cloud":
            import accounts
            import workspace
            import guard
            owner = workspace.family_id.get()
            if owner:
                with accounts.database(True) as db:
                    guard.consent(db, owner, "photo-openai", "retry" if retry else "sheet")
        if mode == "cloud" and not retry:
            self.phase = "generate"
            self.jobs["generate"] = pool.submit(series.generate, self.scene,
                {i: dict(s) for i, s in eligible.items()}, self.colors.copy(), self.consent, self.detailed)
            return
        self.pending = [(i, dict(s)) for i, s in eligible.items() if i not in self.frames]
        self.phase = "render"
        self.schedule(pool)

    def schedule(self, pool):
        while self.pending and len(self.jobs) < 2:
            i, s = self.pending.pop(0)
            self.jobs[i] = pool.submit(reference.render, self.scene, s, self.mode,
                                       self.colors.copy(), self.consent, self.detailed)

    def rescale(self, steps, percent, pool):
        """Recompose locally from the original view. Never resize finished frames."""
        if (self.phase != "review" or self.mode not in ("colors", "quick")
                or not self.scene or not self.scene.material or self.jobs
                or type(percent) is not int or percent not in SCALES):
            raise ValueError("Выберите доступный размер для локальной серии.")
        material = self.scene.material
        room = replace(material.room, action_scale=percent/100)
        self.scene = replace(self.scene, material=replace(material, room=room))
        self.begin(steps, dict(mode=self.mode, colors=self.colors), pool)

    def poll(self, pool, steps=None):
        expired = time.monotonic() >= self.until
        if self.phase == "generate":
            future = self.jobs["generate"]
            if future.done():
                self.jobs.clear()
                self.phase = "setup"
                self.consent = False
                try:
                    self.frames, self.errors = future.result()
                except Exception as exc:
                    code = failure("reference series", exc)
                    if code in (400, 401, 402, 403, 404, 429):
                        raise ValueError("Проверьте доступ к модели или лимит запросов. Повтор не запущен.") from None
                    if isinstance(exc, ValueError):
                        raise ValueError("Не удалось разделить ответ на шаги. Проверьте настройки или загрузите готовую серию.") from None
                    raise ValueError("Нет ответа от генератора. Автоматических повторов не будет.") from None
                self.phase = "review"
            elif expired:
                self.cancel()
                self.phase = "setup"
                raise ValueError("Время ожидания истекло. Запрос уже мог быть обработан. Повтор не запущен.")
            return
        if self.phase == "unpack":
            future = self.jobs["sheet"]
            if future.done():
                self.jobs.clear()
                self.phase = "setup"
                sample, frames = future.result()
                if sample:
                    self.scene = sample
                    self.colors = sample.colors.copy()
                self.frames = frames
                self.phase = "review"
            elif expired:
                self.cancel()
                self.phase = "setup"
                raise ValueError("Серия не успела пройти проверку. Попробуйте файл поменьше.")
            return
        if self.phase == "analysis":
            future = self.jobs["analysis"]
            if future.done():
                self.jobs.clear()
                self.phase = "setup"
                self.scene = future.result()
                self.colors = self.scene.colors.copy()
                if steps:
                    modes = self.modes(self.targets(steps))
                    if modes and modes[0] in ("quick", "colors"):
                        self.begin(steps, dict(mode=modes[0], colors=self.colors), pool)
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
        modes = self.modes(eligible)
        room = self.scene.material.room if self.scene and self.scene.material else None
        kinds = {reference.card(s): s for s in eligible.values()}
        controls = []
        if kinds.keys() & {"wet", "wash", "off", "tap", "rinse"}:
            controls.append("faucet")
            if kinds.keys() & {"off", "tap"}:
                controls.append("lever")
            controls.append("drain")
        if "holder" in kinds:
            controls.append("rim")
        show_crop = room and controls and self.phase == "setup" and any(m in modes for m in ("colors", "quick"))
        local = room and self.mode in ("quick", "colors")
        bath = bool(kinds.keys() & {"tap", "wet", "soap", "wash", "off", "dry"})
        dental = bool(kinds.keys() & {"brush", "paste", "teeth", "rinse", "holder"})
        scalable = local and (dental or (bath and room.faucet))
        fallback = ""
        if local and not room.faucet and bath:
            fallback = "Кран не найден. Для мытья рук показаны готовые фотографии."
        elif local and not room.faucet and "rinse" in kinds:
            fallback = "Кран не найден. Для полоскания щётки показан носик из готовой серии."
        if local and not room.rim and "holder" in kinds:
            fallback += " Стакан не найден. Его держит вторая рука."
        model = self.teaching_model if self.teaching_model is not None else bool(kinds.get("teeth", {}).get("model"))
        return dict(phase=self.phase, fromHome=self.from_home, presets=list(demo.QUESTS),
                    targetCount=len(eligible), kept=len(steps)-len(eligible), modes=modes, mode=self.mode,
                    colors=self.colors, found=self.scene.found if self.scene else [],
                    detected=bool(self.scene and self.scene.detected_brush),
                    photo=reference.photo_uri(self.scene.photo) if self.scene and self.phase in ("setup", "review") else "",
                    crop=reference.photo_uri(reference.jpeg(room.view)) if show_crop else "",
                    faucet=room.faucet if show_crop else None,
                    points={k: getattr(room, k) for k in controls} if show_crop else {},
                    limits={k: room_photo.LIMITS[k] for k in controls} if show_crop else {},
                    actionScale=round(room.action_scale*100) if scalable else None,
                    fallback=fallback.strip(),
                    teachingModel=model if "teeth" in kinds else None,
                    detailed=self.detailed if self.phase == "review" else False,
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
