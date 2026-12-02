"""The frames the assistant sees: the window PNG of a tick, downscaled to 1280×720 JPEG (quality 85), cached next to the PNG."""
import io
from pathlib import Path

from PIL import Image

from swsim.loop import constants as C


def jpeg_of(png_path):
    """JPEG bytes of the frame; a .jpg sibling is written once and reused."""
    png = Path(png_path)
    jpg = png.with_suffix(".jpg")
    if jpg.exists():
        return jpg.read_bytes()
    im = Image.open(png).convert("RGB")
    if im.size != C.FRAME_SIZE:
        im = im.resize(C.FRAME_SIZE, Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=C.JPEG_QUALITY)
    data = buf.getvalue()
    jpg.write_bytes(data)
    return data
