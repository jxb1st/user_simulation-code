"""Tick ↔ frame arithmetic and the side-by-side composite the assistant sees (IVG's headless_render layout: two panes, a 2 px pad, a
26 px caption bar with the pane labels, JPEG quality 85; ours 520×292 panes → 1042×318)."""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from userloop import constants as C

LABELS = ("external camera", "first-person")


def tick_to_frame(tick):
    return int(tick) * C.FRAMES_PER_TICK


def frames_for_ticks(t0, t1):
    """(frame_start, frame_end, step) covering ticks t0..t1 inclusive, one frame per tick."""
    return tick_to_frame(t0), tick_to_frame(t1), C.FRAMES_PER_TICK


def _font(size=14):
    for name in ("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def composite(external_png, ego_png, tick):
    """One JPEG: external pane | 2 px pad | first-person pane, over a caption bar with the two labels (no timestamp, as IVG)."""
    W, H = C.COMPOSITE
    im = Image.new("RGB", (W, H), (0, 0, 0))
    for i, src in enumerate((external_png, ego_png)):
        pane = Image.open(Path(src)).convert("RGB")
        if pane.size != (C.PANE_W, C.PANE_H):
            pane = pane.resize((C.PANE_W, C.PANE_H), Image.LANCZOS)
        im.paste(pane, (i * (C.PANE_W + C.PAD), 0))
    d = ImageDraw.Draw(im)
    d.rectangle([0, C.PANE_H, W, H], fill=(24, 24, 24))
    f = _font(14)
    for i, label in enumerate(LABELS):
        d.text((i * (C.PANE_W + C.PAD) + 8, C.PANE_H + 6), label, fill=(220, 220, 220), font=f)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=C.JPEG_QUALITY)
    return buf.getvalue()
