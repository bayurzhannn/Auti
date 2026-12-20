import base64
from io import BytesIO

from PIL import Image
import pytest

import app
import demo
import matcher
import webapp


def test_responsive_art():
    for width in (480, 960):
        data = webapp.cover(f"desk-{width}.webp")
        assert len(data) <= 200000
        with Image.open(BytesIO(data)) as im:
            assert im.width == width


@pytest.mark.parametrize("title", list(demo.QUESTS))
def test_player_budget(title):
    for key in demo.QUESTS[title]:
        path = matcher.BASE / matcher.load_index()[key]["file"]
        prefix, data = app.encode(path, 0, False).split(",")
        assert prefix == "data:image/webp;base64"
        assert len(base64.b64decode(data)) <= 200000


def test_smaller_preview():
    path = webapp.STATIC / "desk.png"
    for mode, limit in [(True, 380), ("review", 640), (False, 1024)]:
        data = app.encode(path, 0, mode).split(",")[1]
        with Image.open(BytesIO(base64.b64decode(data))) as im:
            assert im.width == limit
