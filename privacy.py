"""Fail closed on unknown images. No recognition or storage of biometrics."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from threading import Lock, local

from PIL import Image, ImageOps, ImageFilter

from common import BASE_DIR, failure

CHECKS = BASE_DIR / "illustrations" / "checks"
MODEL = CHECKS / "yunet.onnx"
MODEL_HASH = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
_worker = local()
_engine_lock = Lock()


@lru_cache(maxsize=1)
def engine():
    import cv2
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_HASH:
        raise OSError("Model checksum")
    # The quest already uses parallel workers. Do not start another pool per frame.
    cv2.setNumThreads(1)
    return cv2


class UnsafeFrame(ValueError):
    pass


@lru_cache(maxsize=1)
def approved():
    return json.loads((CHECKS / "reviewed.json").read_text("utf8"))


def face_boxes(image):
    import numpy as np

    with _engine_lock:
        cv2 = engine()
    if not hasattr(_worker, "detector"):
        _worker.detector = cv2.FaceDetectorYN.create(str(MODEL), "", (512, 512), 0.76)
    detector = _worker.detector
    for side in (512, 256):
        view = ImageOps.pad(image.convert("RGB"), (side, side))
        frame = cv2.cvtColor(np.asarray(view), cv2.COLOR_RGB2BGR)
        detector.setInputSize((side, side))
        for rotation in (0, 1, 3, 2) if side == 512 else (0,):
            found = detector.detect(np.ascontiguousarray(np.rot90(frame, rotation)))[1]
            if found is None:
                continue
            scale = side / max(image.size)
            dx, dy = ((side - n*scale)/2 for n in image.size)
            for x, y, w, h, *_ in found:
                x, y = x + w/2, y + h/2
                for _ in range(rotation):
                    x, y = side-y, x
                    w, h = h, w
                x, y = (x-dx)/scale, (y-dy)/scale
                w, h = w/scale, h/scale
                yield (max(0, int(x-w)), max(0, int(y-h)),
                       min(image.width, int(x+w)), min(image.height, int(y+h)))


def detect(image):
    return next(face_boxes(image), None) is not None


def obscure(image):
    # One opaque, strongly blurred patch per detection. Never keep the original.
    try:
        boxes = list(face_boxes(image))
        for box in boxes:
            crop = image.crop(box)
            fill = crop.resize((2, 2)).resize(crop.size).filter(ImageFilter.GaussianBlur(25))
            image.paste(fill, box)
        inspect_image(image)
    except Exception:
        raise UnsafeFrame("Не удалось надёжно скрыть лицо. Выберите другой снимок.") from None


def inspect_image(image):
    try:
        found = detect(image)
    except Exception as exc:
        failure("local image check", exc)
        raise UnsafeFrame("Не удалось проверить фото на устройстве. Выберите готовую карточку.") from None
    if found:
        raise UnsafeFrame("На снимке возможно лицо. Снимите предмет или руки сверху, без людей и зеркал.")


@lru_cache(maxsize=256)
def _inspect(path, digest):
    # Cache verdicts by content. Never cache an unreviewed image in the UI.
    if digest not in approved():
        with Image.open(path) as image:
            if max(image.size) > 4096 or getattr(image, "n_frames", 1) != 1:
                raise UnsafeFrame("Выберите один кадр до 4096 пикселей.")
            inspect_image(ImageOps.exif_transpose(image))
    return digest


def inspect_file(path: Path):
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    return _inspect(path, digest)


def review_needed(path, step):
    code = inspect_file(path)
    return code not in approved() and code != step.get("reviewed")
