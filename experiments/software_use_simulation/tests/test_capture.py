"""Task 5a: the framebuffer capture (blender/capture.py, numpy only): XWD read, PNG write, the cursor sprite."""
import io
import struct

import numpy as np
import pytest
from PIL import Image

import capture


def xwd_bytes(rgb, byte_order=0, ncolors=0):
    h, w, _ = rgb.shape
    bpl = w * 4
    header = struct.pack(">25I", 100, 7, 2, 24, w, h, 0, byte_order, 32, 0, 32, 32, bpl, 4, 0xFF0000, 0xFF00, 0xFF, 8, 256, ncolors, w, h, 0, 0, 0)
    px = np.zeros((h, w, 4), dtype=np.uint8)
    if byte_order == 0:
        px[:, :, 0], px[:, :, 1], px[:, :, 2] = rgb[:, :, 2], rgb[:, :, 1], rgb[:, :, 0]
    else:
        px[:, :, 1], px[:, :, 2], px[:, :, 3] = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    return header + b"\0" * (ncolors * 12) + px.tobytes()


@pytest.mark.parametrize("byte_order", [0, 1])
def test_read_xwd_round_trip(tmp_path, byte_order):
    rgb = (np.random.default_rng(0).random((4, 8, 3)) * 255).astype(np.uint8)
    p = tmp_path / "fb"
    p.write_bytes(xwd_bytes(rgb, byte_order, ncolors=3))
    out = capture.read_xwd(str(p))
    assert out.shape == (4, 8, 3) and np.array_equal(out, rgb)


def test_write_png_is_readable_by_pil(tmp_path):
    rgb = np.zeros((6, 5, 3), dtype=np.uint8); rgb[2, 3] = (10, 200, 30)
    p = tmp_path / "f.png"
    capture.write_png(str(p), rgb)
    im = np.asarray(Image.open(p).convert("RGB"))
    assert im.shape == (6, 5, 3) and tuple(im[2, 3]) == (10, 200, 30)


def test_cursor_touches_only_its_box():
    rgb = np.full((100, 100, 3), 77, dtype=np.uint8)
    capture.draw_cursor(rgb, 40, 50)
    changed = np.argwhere((rgb != 77).any(axis=2))
    assert len(changed) > 50
    ys, xs = changed[:, 0], changed[:, 1]
    assert xs.min() >= 39 and xs.max() <= 40 + 14 and ys.min() >= 49 and ys.max() <= 50 + 23


def test_cursor_at_the_edge_does_not_crash():
    rgb = np.zeros((20, 20, 3), dtype=np.uint8)
    capture.draw_cursor(rgb, 19, 19)
    capture.draw_cursor(rgb, -5, 0)
