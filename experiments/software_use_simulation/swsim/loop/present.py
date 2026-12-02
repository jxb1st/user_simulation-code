"""The presentation cut of an episode, after the coffee loop's: the Blender window at 1280 × 720 over a 180 px caption band with the
ASSISTANT (blue) and USER (amber) lines in pages of at most two rows, a monospace tick counter at the band's bottom right, event
markers at its bottom left (forced mistake / committed / prevented) and an end card; 0.8 s per tick, 25 fps. This ffmpeg has no libass, so the captions
are drawtext overlays with one text file per page; the same pages go to demo.mp4.timeline.json."""
import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from swsim.clips import FFMPEG
from swsim.constants import PRESENT_TICK_S

TICK_S, FPS = PRESENT_TICK_S, 25
VIEW, BAND = (1280, 720), 210
SIZE = (VIEW[0], VIEW[1] + BAND)
CARD_S = 4.0
CHARS_PER_ROW = 72                                           # 28 px DejaVu Sans across 1232 px
FONT_SIZE, ROW_H = 28, 34
Y_ASSISTANT = VIEW[1] + 14
Y_USER = Y_ASSISTANT + 2 * ROW_H + 12
Y_FOOT = VIEW[1] + BAND - 36                                 # the tick counter (right) and event markers (left), under the lines
SHOW_MAX_S = 12 * TICK_S                                     # a line stays until the same speaker's next line, at most this long
MARK_S = 2.4
STYLE_COLOR = {"ASSISTANT": "#4FA3FF", "USER": "#FFC94F", "EVENT": "#B0B0B0"}
FONT_CANDIDATES = ("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
MONO_CANDIDATES = ("/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf", "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", *FONT_CANDIDATES)


def _font_file(cands=FONT_CANDIDATES):
    for p in cands:
        if Path(p).exists():
            return p
    return None


def speaker_of(row):
    return "assistant" if row["speaker"] == "vlm" else "user"


def words(catalogue_id):
    return str(catalogue_id).replace("_", " ")


def timeline(rec):
    """Presentation times from a record, in seconds of the cut (0.8 s per tick, frames 0..ticks): utterances (an utterance ends at the
    same speaker's next line, after SHOW_MAX_S or with the footage), the forced mistakes, sub-goals and actions."""
    n = int(rec["ticks"])
    footage = round((n + 1) * TICK_S, 3)
    utt = [r for r in rec.get("conversation", []) if r.get("text")]
    events = []
    for i, r in enumerate(utt):
        sp = speaker_of(r)
        start = round(r["t"] * TICK_S, 3)
        nxt = next((u for u in utt[i + 1:] if speaker_of(u) == sp and u["t"] > r["t"]), None)
        end = min(start + SHOW_MAX_S, footage)
        if nxt:
            end = min(end, nxt["t"] * TICK_S)
        events.append({"start": start, "end": round(end, 3), "speaker": sp, "text": r["text"], "tick": r["t"], "flag": r.get("flag")})
    inj = [{"err": i["catalogue"], "words": words(i["catalogue"]), "injected_s": round(i["injected"] * TICK_S, 3),
            "committed_s": round(i["committed_at"] * TICK_S, 3) if i.get("committed_at") is not None else None,
            "released_s": round(i["released"] * TICK_S, 3) if i.get("released") is not None else None,
            "reason": i.get("released_reason"), "prevented": bool(i.get("prevented"))} for i in rec.get("injections", [])]
    subs = [{"id": s["id"], "words": s["words"], "true_at_s": round(s["first_true_tick"] * TICK_S, 3) if s.get("first_true_tick") is not None else None}
            for s in rec.get("subgoals", [])]
    acts = [{"cmd": a["cmd"], "start": round(a["t_issue"] * TICK_S, 3), "end": round((a["t_done"] if a.get("t_done") is not None else n) * TICK_S, 3),
             "status": a["status"], "kind": a.get("kind", "user")} for a in rec.get("actions", [])]
    return {"tick_s": TICK_S, "ticks": n, "events": events, "injections": inj, "subgoals": subs, "actions": acts, "duration_s": footage,
            "outcome": rec.get("outcome"), "persona": rec.get("persona"), "case": rec.get("case")}


def caption_pages(tl):
    """Caption pages: an utterance wrapped to CHARS_PER_ROW, two rows per page, its span split evenly; event markers as EVENT pages
    (forced mistake at the injection, committed or prevented when that happens), one at a time."""
    pages = []
    for e in tl["events"]:
        style = "ASSISTANT" if e["speaker"] == "assistant" else "USER"
        rows = textwrap.wrap(f"{style} — {e['text']}", CHARS_PER_ROW) or [f"{style} —"]
        chunks = [rows[i:i + 2] for i in range(0, len(rows), 2)]
        span = (e["end"] - e["start"]) / len(chunks)
        for j, ch in enumerate(chunks):
            pages.append({"style": style, "text": "\n".join(ch), "start": round(e["start"] + j * span, 3), "end": round(e["start"] + (j + 1) * span, 3), "tick": e["tick"]})
    marks = []
    for i in tl["injections"]:
        marks.append({"style": "EVENT", "text": f"[forced mistake: {i['words']}]", "start": i["injected_s"], "end": round(i["injected_s"] + MARK_S, 3), "tick": None})
        if i["prevented"] and i["released_s"] is not None:
            marks.append({"style": "EVENT", "text": f"[prevented: {i['words']}]", "start": i["released_s"], "end": round(i["released_s"] + MARK_S, 3), "tick": None})
        elif i["committed_s"] is not None:
            marks.append({"style": "EVENT", "text": f"[committed: {i['words']}]", "start": i["committed_s"], "end": round(i["committed_s"] + MARK_S, 3), "tick": None})
    marks.sort(key=lambda m: m["start"])
    for a, b in zip(marks, marks[1:]):
        a["end"] = min(a["end"], b["start"])
    return pages + marks


def end_card(tl, path):
    im = Image.new("RGB", SIZE, (16, 18, 20)); d = ImageDraw.Draw(im)
    ff = _font_file()
    f_big = ImageFont.truetype(ff, 40) if ff else ImageFont.load_default()
    f = ImageFont.truetype(ff, 26) if ff else ImageFont.load_default()
    lines = [f"outcome: {tl['outcome']}", f"task {tl['case']} · persona {tl['persona']} · {tl['ticks']} ticks"]
    for i in tl["injections"]:
        at = f"forced mistake, {i['words']}: tick {round(i['injected_s'] / TICK_S)}"
        if i["prevented"] and i["released_s"] is not None:
            at += f", prevented at tick {round(i['released_s'] / TICK_S)}"
        elif i["committed_s"] is not None:
            at += f", committed at tick {round(i['committed_s'] / TICK_S)}"
        lines.append(at)
    lines.append("playback 0.8 s per 1.2 s tick")
    d.text((72, 110), "Software-use simulation · Blender", fill=(230, 230, 230), font=f_big)
    for k, l in enumerate(lines):
        d.text((72, 200 + 44 * k), l, fill=(200, 200, 200), font=f)
    im.save(path)
    return path


def _ffmpeg(cmd):
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg exit {proc.returncode}: {proc.stderr.strip()[-1500:]}")


def _drawtext(text=None, textfile=None, x="20", y="20", size=22, color="white", mono=False, enable=None, text_raw=None):
    """One drawtext filter: `text` a plain label (quoted and escaped), `text_raw` passed as written (an expansion), `textfile` a page."""
    ff = _font_file(MONO_CANDIDATES if mono else FONT_CANDIDATES)
    parts = []
    if textfile:
        parts += [f"textfile={textfile}", "expansion=none"]
    elif text_raw is not None:
        parts.append(f"text={text_raw}")
    else:
        parts.append("text='" + text.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:") + "'")
    if ff:
        parts.append(f"fontfile={ff}")
    parts += [f"fontsize={size}", f"fontcolor={color}", f"x={x}", f"y={y}"]
    if enable:
        parts.append(f"enable='{enable}'")
    return "drawtext=" + ":".join(parts)


def compose(frames_dir, tl, out_mp4, threads=None):
    """Write out_mp4 (+ .timeline.json, demo_caps/, demo_card.png) from the episode's per-tick PNG frames. Returns out_mp4."""
    out_mp4 = Path(out_mp4); out_dir = out_mp4.parent; out_dir.mkdir(parents=True, exist_ok=True)
    threads = threads or int(os.environ.get("SLURM_CPUS_PER_TASK", "1"))
    pages = caption_pages(tl)
    caps = out_dir / "demo_caps"
    if caps.exists():
        shutil.rmtree(caps)
    caps.mkdir()
    out_mp4.with_name(out_mp4.name + ".timeline.json").write_text(json.dumps({**tl, "pages": pages}, indent=1, ensure_ascii=False))
    card = end_card(tl, out_dir / "demo_card.png")
    W, H = SIZE
    draws = [_drawtext(text_raw="'tick %{eif\\:floor(t/" + str(TICK_S) + ")\\:d}'", x="w-text_w-24", y=str(Y_FOOT), size=22, color="white", mono=True)]
    for k, p in enumerate(pages):
        f = caps / f"cap_{k:03d}.txt"; f.write_text(p["text"])
        if p["style"] == "EVENT":
            x, y, size = "24", str(Y_FOOT), 22
        else:
            x, y, size = "(w-text_w)/2", str(Y_ASSISTANT if p["style"] == "ASSISTANT" else Y_USER), FONT_SIZE
        draws.append(_drawtext(textfile=str(f), x=x, y=y, size=size, color=STYLE_COLOR[p["style"]], enable=f"between(t,{p['start']},{p['end']})"))
    chain = ",".join(draws)
    pattern = str(Path(frames_dir) / "frame_%05d.png")
    fg = (f"[0:v]fps={FPS},scale={VIEW[0]}:{VIEW[1]},pad={W}:{H}:0:0:black,{chain},format=yuv420p,setsar=1[main];"
          f"[1:v]scale={W}:{H},fps={FPS},format=yuv420p,setsar=1[card];[main][card]concat=n=2:v=1:a=0[out]")
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-framerate", f"{1 / TICK_S:g}", "-start_number", "0", "-i", pattern,
           "-loop", "1", "-framerate", str(FPS), "-t", f"{CARD_S:g}", "-i", str(card), "-filter_complex", fg, "-map", "[out]",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-r", str(FPS), "-threads", str(threads), "-movflags", "+faststart", str(out_mp4)]
    _ffmpeg(cmd)
    return out_mp4


def present_episode(episode_dir, out_dir, force=False):
    """results/<episode>/demo.mp4 (+ timeline, caption files, card, a copy of record.json) from outputs/<episode>; skipped when the
    cut is newer than the record unless `force`. Returns (out_mp4, made)."""
    episode_dir, out_dir = Path(episode_dir), Path(out_dir)
    rec_path = episode_dir / "record.json"
    out = out_dir / "demo.mp4"
    if out.exists() and not force and out.stat().st_mtime >= rec_path.stat().st_mtime:
        return out, False
    rec = json.loads(rec_path.read_text())
    if int(rec["ticks"]) <= 0:
        raise ValueError(f"{episode_dir.name}: no ticks, nothing to cut")
    compose(episode_dir / "frames", timeline(rec), out)
    shutil.copy2(rec_path, out_dir / "record.json")
    return out, True


def present_all(episodes_dir, out_root, force=False, only=None):
    """Every episode under episodes_dir (a record.json each) → out_root/<episode>/demo.mp4, with a progress line per episode."""
    import time
    dirs = [d for d in sorted(Path(episodes_dir).iterdir()) if (d / "record.json").exists() and (not only or d.name in only)]
    if not dirs:
        raise FileNotFoundError(f"no episodes with record.json under {episodes_dir}")
    t0 = time.time()
    for k, d in enumerate(dirs, 1):
        t1 = time.time()
        out, made = present_episode(d, Path(out_root) / d.name, force=force)
        print(f"[{k}/{len(dirs)}] {d.name}: {'cut' if made else 'kept'} {out.stat().st_size // 1024} KB in {time.time() - t1:.0f} s "
              f"(elapsed {time.time() - t0:.0f} s)", flush=True)
    return len(dirs)
