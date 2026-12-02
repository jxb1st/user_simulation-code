"""Framebuffer capture (design Part 1): Blender's own screenshot operator is black under llvmpipe, so the frame is Xvfb's `-fbdir`
file (XWD format, updated live) read with numpy, the cursor sprite composited at the last warp, written as PNG with zlib. No PIL
(Blender's Python has none); importable outside Blender too (the tests)."""
import struct
import zlib

import numpy as np

CURSOR_POLY = [(0, 0), (0, 18), (4, 14), (7, 21), (10, 20), (7, 13), (12, 13)]     # the classic arrow, tip at (0, 0)


def read_xwd(path):
    """The screen as an (H, W, 3) uint8 RGB array from an XWD dump (ZPixmap, 32 bits per pixel, 24-bit depth)."""
    with open(path, "rb") as f:
        data = f.read()
    (header_size, _version, pixmap_format, depth, width, height, _xoff, byte_order, _unit, _bit_order, _pad, bpp, bytes_per_line,
     _visual, _rmask, _gmask, _bmask, _bits_per_rgb, _cmap_entries, ncolors, *_rest) = struct.unpack(">25I", data[:100])
    if pixmap_format != 2 or bpp != 32 or depth != 24:
        raise ValueError(f"unsupported XWD: format {pixmap_format}, {bpp} bpp, depth {depth}")
    off = header_size + ncolors * 12
    img = np.frombuffer(data, dtype=np.uint8, count=height * bytes_per_line, offset=off).reshape(height, bytes_per_line)
    px = img[:, : width * 4].reshape(height, width, 4)
    rgb = px[:, :, [2, 1, 0]] if byte_order == 0 else px[:, :, [1, 2, 3]]          # LSBFirst: BGRX; MSBFirst: XRGB
    return np.ascontiguousarray(rgb)


def write_png(path, rgb, level=4):
    """An 8-bit RGB PNG (no filter), good enough for 1080p UI frames at ~0.7 MB."""
    hgt, wid, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(hgt))

    def chunk(tag, body):
        c = tag + body
        return struct.pack(">I", len(body)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wid, hgt, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, level)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def _inside(px, py, pts=CURSOR_POLY):
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1 + 1e-9) + x1:
            inside = not inside
    return inside


def _mask():
    body = np.zeros((24, 15), dtype=bool)
    for dy in range(24):
        for dx in range(15):
            body[dy, dx] = _inside(dx - 1 + 0.5, dy - 1 + 0.5)
    outline = np.zeros_like(body)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            outline |= np.roll(np.roll(body, oy, axis=0), ox, axis=1)
    outline &= ~body
    return body, outline


_BODY, _OUTLINE = _mask()


def draw_cursor(rgb, x, y):
    """A white arrow with a black outline, tip at pixel (x, y), origin top-left; clipped at the edges. In place."""
    H, W, _ = rgb.shape
    y0, x0 = y - 1, x - 1
    ys, xs = np.nonzero(_BODY | _OUTLINE)
    for dy, dx in zip(ys, xs):
        Y, X = y0 + dy, x0 + dx
        if 0 <= X < W and 0 <= Y < H:
            rgb[Y, X] = (255, 255, 255) if _BODY[dy, dx] else (0, 0, 0)
    return rgb


def capture_frame(fb_path, out_path, cursor=None):
    """Read the framebuffer, draw the cursor at (x, y) (top-left origin) when given, write the PNG; returns the mean pixel value."""
    rgb = read_xwd(fb_path)
    if cursor is not None:
        draw_cursor(rgb, int(cursor[0]), int(cursor[1]))
    write_png(out_path, rgb)
    return float(rgb.mean())
