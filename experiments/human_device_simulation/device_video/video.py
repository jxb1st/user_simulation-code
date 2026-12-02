"""FFmpeg encode, ffprobe inspection, decode and motion checks."""
import json
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from device_video.paths import load_project_config


def _tool(name, override):
    return override or load_project_config()["tools"][name]


def list_frames(frames_dir, prefix="frame_", suffix=".png"):
    """Sorted frame numbers of <prefix>NNNNNN<suffix> files; raises on an empty dir or an interior gap."""
    frames_dir = Path(frames_dir)
    pattern = re.compile("^" + re.escape(prefix) + r"(\d{6})" + re.escape(suffix) + "$")
    nums = sorted(int(m.group(1)) for p in frames_dir.glob(f"{prefix}*{suffix}") if (m := pattern.match(p.name)))
    if not nums:
        raise FileNotFoundError(f"no {prefix}NNNNNN{suffix} files in {frames_dir}")
    for prev, cur in zip(nums, nums[1:]):
        if cur != prev + 1:
            raise ValueError(f"frame gap in {frames_dir}: frame {prev + 1} missing (between {prev} and {cur})")
    return nums


def encode_frames(frames_dir, out_path, fps=30, crf=18, ffmpeg=None, expected_first=0, expected_count=None):
    """Encode frame_%06d.png → H.264 MP4. The sequence must start at expected_first (default 0, the frame map origin)
    and, when given, contain exactly expected_count frames; otherwise a ValueError names the discrepancy."""
    nums = list_frames(frames_dir)
    if expected_first is not None and nums[0] != expected_first:
        raise ValueError(f"{frames_dir}: first frame is {nums[0]}, expected {expected_first} (frame map offset)")
    if expected_count is not None and len(nums) != expected_count:
        raise ValueError(f"{frames_dir}: frame count {len(nums)} != expected count {expected_count}")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_tool("ffmpeg", ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
           "-framerate", str(fps), "-start_number", str(nums[0]), "-i", str(Path(frames_dir) / "frame_%06d.png"),
           "-frames:v", str(len(nums)), "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out_path)]
    subprocess.run(cmd, check=True)
    return out_path


def _parse_probe_json(text):
    s = json.loads(text)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"codec": s["codec_name"], "width": int(s["width"]), "height": int(s["height"]),
            "pix_fmt": s["pix_fmt"], "fps": float(num) / float(den),
            "frames": int(s["nb_read_frames"]), "duration_s": float(s["duration"])}


def probe(path, ffprobe=None):
    cmd = [_tool("ffprobe", ffprobe), "-v", "error", "-select_streams", "v:0", "-count_frames",
           "-show_entries", "stream=codec_name,width,height,pix_fmt,r_frame_rate,nb_read_frames,duration",
           "-of", "json", str(path)]
    return _parse_probe_json(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)


def decode_check(path, ffmpeg=None):
    subprocess.run([_tool("ffmpeg", ffmpeg), "-v", "error", "-i", str(path), "-f", "null", "-"], check=True)


def extract_frame(path, frame_index, out_png, ffmpeg=None):
    """Write decoded frame number `frame_index` (0-based) to out_png; frame-exact via the select filter."""
    out_png = Path(out_png)
    out_png.unlink(missing_ok=True)                      # never accept a stale file as this frame
    subprocess.run([_tool("ffmpeg", ffmpeg), "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
                    "-vf", f"select=eq(n\\,{int(frame_index)})", "-vsync", "0", "-frames:v", "1", str(out_png)],
                   check=True)
    if not out_png.exists():
        raise FileNotFoundError(f"ffmpeg produced no frame {frame_index} from {path}")
    return out_png


def png_size(path):
    with Image.open(path) as im:
        return im.size            # (width, height)


def motion_score(mp4, n_frames, scratch_dir, ffmpeg=None):
    """Largest mean-abs-difference between frame 0 and frames at 1/4, 1/2, 3/4 and the end: a sequence that returns to
    its rest pose still scores high, a still image scores ~0."""
    scratch_dir = Path(scratch_dir)
    scratch_dir.mkdir(parents=True, exist_ok=True)
    first = extract_frame(mp4, 0, scratch_dir / "motion_0.png", ffmpeg)
    best = 0.0
    for frac in (0.25, 0.5, 0.75, 1.0):
        idx = min(n_frames - 1, int(round((n_frames - 1) * frac)))
        other = extract_frame(mp4, idx, scratch_dir / f"motion_{idx}.png", ffmpeg)
        best = max(best, mean_abs_diff(first, other))
    return best


def mean_abs_diff(png_a, png_b):
    a = np.asarray(Image.open(png_a).convert("RGB"), dtype=np.float32)
    b = np.asarray(Image.open(png_b).convert("RGB"), dtype=np.float32)
    if a.shape != b.shape:
        raise ValueError(f"frame size mismatch {a.shape} vs {b.shape}")
    return float(np.abs(a - b).mean())
