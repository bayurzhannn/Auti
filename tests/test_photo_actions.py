"""Physical registration and occlusion checks on public or synthetic data only."""
from dataclasses import replace

import numpy as np
from PIL import Image

import photo_actions as poses
import room_photo as photos


def room(**edits):
    surface = Image.new("RGB", (1024, 1024), (208, 205, 200))
    base = photos.Room(surface, surface, (805, 278, 899, 438), (449, 433),
                       (432, 305), (498, 742), (852, 292), 834)
    return replace(base, **edits)


def test_same_grip_size_for_near_and_far_screen_edges():
    # Moving a handle to the side must translate the grip, not enlarge the hand.
    for name in ("tap", "off"):
        first = np.asarray(poses.grip(room(lever=(455, 289)), name)[1])
        other = np.asarray(poses.grip(room(lever=(695, 289)), name)[1])
        assert np.array_equal(first[:, 420:720], other[:, 660:960])
        assert first[250:361, 451:475].max() == 255
        assert other[:, -1].max() == 255


def test_basin_width_sets_hand_and_brush_scale():
    narrow, broad = room(basin_width=705), room(basin_width=1070)
    assert poses.brush_length(broad) > poses.brush_length(narrow)
    sizes = []
    for scene in (narrow, broad):
        _, alpha, (x, y) = poses.palms(scene, "wet", None)
        coverage = np.asarray(alpha)
        assert coverage[:scene.faucet[1]-10].max() == 0
        assert coverage[y, x] == 255
        assert coverage[-1].max() == 255
        sizes.append((coverage[y] > 128).sum())
    assert sizes[1] > sizes[0]*1.4


def test_brush_handle_disappears_behind_the_rim():
    for rim in ((240, 395), (852, 292)):
        _, alpha = poses.dental(room(rim=rim), "holder_blue", None)
        x, y = rim
        assert alpha.getpixel((x, y-10)) == 255
        assert alpha.getpixel((x, y+7)) == 0


def test_near_lip_follows_the_opening_at_different_angles():
    cup = (210, 250, 405, 550)
    for edge in (282, 303):
        pixels = np.full((1024, 1024, 3), 160, dtype=np.uint8)
        pixels[250:edge, 210:405] = 100
        pixels[edge:edge+2, 210:405] = 235
        pixels[240:edge, 300:308] = 15
        assert photos._cup_lip(Image.fromarray(pixels), cup) == (307, edge)


def test_clear_alpha_and_stable_colours_between_families():
    sheet = poses._tile("brush", 0)
    before = sheet.tobytes()
    assert sheet.getpixel((10, 100))[3] == 0
    assert sheet.getpixel((244, 177))[3] == 255
    green = poses._tint(sheet, (60, 200, 186))
    red = poses._tint(sheet, (0, 200, 186))
    assert green.getpixel((244, 177))[1] > red.getpixel((244, 177))[1]
    assert green.getpixel((305, 302)) == red.getpixel((305, 302))
    assert before == sheet.tobytes()


def test_missing_spout_never_layers_a_second_sink_over_the_photo():
    scene = room(faucet=None, lever=None, drain=None)
    for name in ("wet", "tap", "off"):
        checked = photos.verified(name)
        assert photos.compose(scene, checked, name) is checked
