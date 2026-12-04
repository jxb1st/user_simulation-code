"""Render the demo footage of an episode's final bake at a frame step (15 fps = every 2nd trajectory frame of the 30 fps bake) and
encode the two view videos the presentation cut expects (videos/demo/{external,ego}.mp4). `device_video render` renders every
trajectory frame whatever the profile says (its fps only labels the video), which doubles the cost; this module renders the frames
through device_video.render.render_frames with --resume (frames already on disk are kept) and encodes only the stepped frames.

    python -m userloop.demo_render --run <run_id> [--step 2] [--views external,ego] [--device GPU]"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from device_video.render import _run_dir_ok, render_frames


def encode_stepped(frames_dir, out_mp4, frames, fps):
    lst = frames_dir / f"frames_fps{fps}.txt"
    lst.write_text("".join(f"file '{(frames_dir / f'frame_{f:06d}.png').resolve()}'\nduration {1 / fps:.6f}\n" for f in frames))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", f"setpts=N/{fps}/TB,format=yuv420p",   # one output frame per listed image: the
                                                                                                                            # fps filter's resampling dropped the last frame of 10 of 21 runs (2026-12-02)
           "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-r", str(fps), "-movflags", "+faststart", str(out_mp4)]
    subprocess.run(cmd, check=True)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries", "stream=nb_read_frames,r_frame_rate,width,height",
                            "-of", "json", str(out_mp4)], check=True, capture_output=True, text=True).stdout
    return json.loads(probe)["streams"][0]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True); ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--views", default="external,ego"); ap.add_argument("--device", default="GPU", choices=["GPU", "CPU"])
    ap.add_argument("--encode-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="render and encode again even when the view's video exists")
    ap.add_argument("--keep-frames", action="store_true", help="keep the PNG frames after the video is encoded (default: delete them; quota, 2026-12-03)")
    a = ap.parse_args(argv)
    run_dir = _run_dir_ok(a.run)
    timing = json.loads((run_dir / "manifest.json").read_text())["timing"]
    n, fps_bake = int(timing["n_frames"]), int(timing["fps"])
    if fps_bake % a.step:
        raise ValueError(f"bake fps {fps_bake} is not a multiple of the step {a.step}")
    fps = fps_bake // a.step
    frames = list(range(0, n, a.step))
    for view in a.views.split(","):
        frames_dir = run_dir / "frames" / "demo" / view
        out_mp4 = run_dir / "videos" / "demo" / f"{view}.mp4"
        if out_mp4.exists() and not a.force and not frames_dir.exists():       # encoded earlier and its frames already cleaned up
            print(f"[demo_render] {view}: {out_mp4} exists (frames cleaned up); --force renders again", flush=True)
            continue
        if not a.encode_only:
            print(f"[demo_render] {view}: {len(frames)} frames (step {a.step} of {n}) → {frames_dir}", flush=True)
            render_frames(a.run, "demo", view, 0, n - 1, a.step, frames_dir, device=a.device, resume=True)
        missing = [f for f in frames if not (frames_dir / f"frame_{f:06d}.png").exists()]
        if missing:
            raise FileNotFoundError(f"{view}: {len(missing)} of {len(frames)} frames missing, first {missing[0]}")
        info = encode_stepped(frames_dir, out_mp4, frames, fps)
        print(f"[demo_render] {view}: {info}", flush=True)
        if int(info["nb_read_frames"]) != len(frames):
            raise RuntimeError(f"{view}: encoded {info['nb_read_frames']} frames, expected {len(frames)}")
        if not a.keep_frames:                                                # the video is the product; the frames (GBs per view) are not kept
            shutil.rmtree(frames_dir)
            print(f"[demo_render] {view}: frames removed ({len(frames)} PNGs)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
