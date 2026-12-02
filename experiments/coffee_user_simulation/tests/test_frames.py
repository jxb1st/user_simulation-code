import io

from PIL import Image

from userloop import frames


def test_tick_frames():
    assert frames.tick_to_frame(5) == 180 and frames.frames_for_ticks(3, 5) == (108, 180, 36)


def test_composite_is_ivg_sized(tmp_path):
    for n in ("ext", "ego"):
        Image.new("RGB", (520, 292), (10, 20, 30)).save(tmp_path / f"{n}.png")
    jpg = frames.composite(tmp_path / "ext.png", tmp_path / "ego.png", tick=7)
    im = Image.open(io.BytesIO(jpg))
    assert im.size == (1042, 318) and im.format == "JPEG"
