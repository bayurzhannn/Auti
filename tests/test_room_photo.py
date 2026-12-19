"""Geometric checks on synthetic landmarks, without using any family photos."""
import cv2
import numpy as np
from PIL import Image

import room_photo as rp


def test_oblique_basin_uses_overflow_and_drain_not_box_centre():
    rgb = np.full((1024, 1024, 3), 225, np.uint8)
    cv2.circle(rgb, (423, 555), 14, (20, 20, 20), -1)
    cv2.ellipse(rgb, (479, 764), (33, 20), 0, 0, 360, (70, 70, 70), -1)
    # The bottle is dark but too far from the basin axis.
    cv2.circle(rgb, (819, 487), 17, (20, 20, 20), -1)
    spout, lever, drain = rp._basin_points(Image.fromarray(rgb), (100, 428, 900, 945))
    assert abs(spout[0]-423) <= 2 and abs(spout[1]-435) <= 2
    assert lever[0] < spout[0] and lever[1] < spout[1]
    assert abs(drain[0]-479) <= 2 and abs(drain[1]-764) <= 2


def test_stream_stops_at_contact_and_tracks_projection():
    hand = Image.new("RGB", (1024, 1024))
    mask = Image.new("L", hand.size)
    _, water = rp._stream(hand, mask, rp.verified("tap"), (376, 420), (452, 800), 610)
    opacity = np.asarray(water)
    assert not opacity[:420].any() and not opacity[610:].any()
    assert opacity[422, 376] > 175 and opacity[580, 408] > 140
    assert not opacity[580, 376]


def test_wide_shot_keeps_small_cup_and_enlarges_work_area():
    rgb = np.full((1200, 1700, 3), 180, np.uint8)
    room = rp.prepare(rgb, {71: (540, 540, 1040, 860), 41: (1000, 461, 1040, 544)})
    assert room.faucet and room.rim and room.cup
    assert room.faucet[1] < room.drain[1]
    x, y, r, b = room.cup
    assert 40 < r-x < 70 and x < room.rim[0] < r and y < room.rim[1] < b
    assert room.view.size == (1024, 1024)
    close, rim = rp._cup_detail(room.view, room.cup, room.rim)
    assert close is not room.view and close.size == room.view.size
    assert abs(rim[0]-512) < abs(room.rim[0]-512)
    assert rp._cup_detail(room.view, room.cup, (120, 450))[0] is room.view


def test_no_false_landmarks_without_a_sink():
    room = rp.prepare(np.zeros((500, 640, 3), np.uint8), {})
    assert room.faucet is room.drain is room.lever is room.rim is None
