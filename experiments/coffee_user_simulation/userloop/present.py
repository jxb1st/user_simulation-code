"""The presentation cut of an episode, after IVG's present_video.py: 1920×790, LEFT first-person | RIGHT external (960×640 panes),
a 150 px caption band with ASSISTANT (blue) / USER (amber) lines in ≤ 2-row pages, a monospace tick counter, event markers, an
end card; 0.8 s per tick (footage at 15 fps played at 1.5×), 25 fps. This ffmpeg has no libass, so captions are drawtext overlays
with one text file per page (the same pages feed the page player through demo.timeline.json)."""
import json
import shutil
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from userloop import constants as C

TICK_S, FPS, SIZE, PANE = C.PRESENT_TICK_S, C.PRESENT_FPS, C.PRESENT_SIZE, C.PRESENT_PANE
CHARS_PER_ROW = 70
CAPTION_Y = PANE[1] + 12                                   # the 150 px band: ASSISTANT (up to 2 rows), USER +64; EVENT markers sit in the top bar
STYLE_COLOR = {"ASSISTANT": "#4FA3FF", "USER": "#FFC94F", "EVENT": "#B0B0B0"}      # IVG's &H00FFA34F / &H004FC9FF as RGB
EVENT_WORDS = {"omit_subgoal": "skip tamping", "mis_prep": "milk steamed to thick foam", "wrong_order": "brew before locking in",
               "leave_unattended": "steam left running", "repeat_step": "grind twice", "forget_next_step": "stall", "add_foreign": "added something foreign",
               "serve_raw": "unsteamed milk poured"}
FONT_CANDIDATES = ("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
MONO_CANDIDATES = ("/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf", "/usr/share/fonts/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", *FONT_CANDIDATES)


def _font_file(cands=FONT_CANDIDATES):
    for p in cands:
        if Path(p).exists():
            return p
    return None


def timeline(rec):
    """Presentation times from a record: ticks, utterances (end = the next utterance at a later tick or +3 s), injections, sub-goals,
    actions — all in seconds of the cut (0.8 s per tick)."""
    n = int(rec["ticks"])
    ticks = [{"tick": k, "start": round(k * TICK_S, 3), "end": round((k + 1) * TICK_S, 3)} for k in range(n)]
    utt = [r for r in rec.get("conversation", []) if r.get("text")]
    events = []
    for i, r in enumerate(utt):
        start = round(r["t"] * TICK_S, 3)
        nxt = next((u for u in utt[i + 1:] if u["t"] > r["t"]), None)
        end = round(min(nxt["t"] * TICK_S, start + 3.0) if nxt else start + 3.0, 3)
        events.append({"start": start, "end": end, "speaker": "assistant" if r["speaker"] == "vlm" else "user", "text": r["text"], "tick": r["t"]})
    inj = [{"err": i["err"], "words": EVENT_WORDS.get(i["err"], i["err"]), "injected_s": round(i["injected"] * TICK_S, 3),
            "released_s": round(i["released"] * TICK_S, 3) if i.get("released") is not None else None, "reason": i.get("released_reason"), "prevented": i.get("prevented")}
           for i in rec.get("injections", [])]
    subs = [{"id": s["id"], "words": s["words"], "true_at_s": round(s["first_true"] * TICK_S, 3) if s.get("first_true") is not None else None} for s in rec.get("subgoals", [])]
    acts = [{"cmd": a["cmd"], "start": round(a["t_issue"] * TICK_S, 3), "end": round((a["t_done"] if a.get("t_done") is not None else n) * TICK_S, 3),
             "status": a["status"], "kind": a.get("kind", "user")} for a in rec.get("actions", [])]
    return {"tick_s": TICK_S, "ticks": ticks, "events": events, "injections": inj, "subgoals": subs, "actions": acts, "duration_s": round(n * TICK_S, 3),
            "outcome": rec.get("outcome"), "persona": rec.get("persona"), "case": rec.get("case")}


def caption_pages(tl):
    """Caption pages: an utterance wrapped to CHARS_PER_ROW, two rows per page, the window split evenly; event markers as EVENT pages."""
    pages = []
    for e in tl["events"]:
        style = "ASSISTANT" if e["speaker"] == "assistant" else "USER"
        rows = textwrap.wrap(f"{style} — {e['text']}", CHARS_PER_ROW) or [f"{style} —"]
        chunks = [rows[i:i + 2] for i in range(0, len(rows), 2)]
        span = (e["end"] - e["start"]) / len(chunks)
        for j, ch in enumerate(chunks):
            pages.append({"style": style, "text": "\n".join(ch), "start": round(e["start"] + j * span, 3), "end": round(e["start"] + (j + 1) * span, 3), "tick": e["tick"]})
    events = []
    for i in tl["injections"]:
        events.append({"style": "EVENT", "text": f"[event: {i['words']} — injected]", "start": i["injected_s"], "end": round(i["injected_s"] + 2.4, 3), "tick": None})
        if i["released_s"] is not None:
            events.append({"style": "EVENT", "text": f"[released: {i['reason']}]", "start": i["released_s"], "end": round(i["released_s"] + 2.4, 3), "tick": None})
    events.sort(key=lambda e: e["start"])
    for a, b in zip(events, events[1:]):                      # one event marker at a time: an injection released 2 ticks later ends its page early
        a["end"] = min(a["end"], b["start"])
    return pages + events


def end_card(tl, path):
    im = Image.new("RGB", SIZE, (16, 18, 20)); d = ImageDraw.Draw(im)
    f_big = ImageFont.truetype(_font_file(), 44) if _font_file() else ImageFont.load_default()
    f = ImageFont.truetype(_font_file(), 28) if _font_file() else ImageFont.load_default()
    lines = [f"outcome: {tl['outcome']}", f"case {tl['case']} · persona {tl['persona']} · {len(tl['ticks'])} ticks"]
    for i in tl["injections"]:
        lines.append(f"event {i['words']}: injected at tick {round(i['injected_s'] / TICK_S)}" + (f", released at tick {round(i['released_s'] / TICK_S)} ({i['reason']}{', prevented' if i['prevented'] else ''})" if i["released_s"] is not None else ", never released"))
    lines.append("playback 1.5× (0.8 s per 1.2 s tick)")
    d.text((80, 120), "Interactive Visual Gym · coffee machine", fill=(230, 230, 230), font=f_big)
    for k, l in enumerate(lines):
        d.text((80, 220 + 48 * k), l, fill=(200, 200, 200), font=f)
    im.save(path)
    return path


def _ffmpeg(cmd):
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg exit {proc.returncode}: {proc.stderr.strip()[-1500:]}")


def _probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(out.stdout.strip() or 0)


def _drawtext(text=None, textfile=None, x="20", y="20", size=22, color="white", font=None, mono=False, enable=None, text_raw=None):
    """One drawtext filter. `text` is a plain label (quoted and escaped); `text_raw` is passed as written (an expansion such as the tick
    counter, already quoted with `\:` inside); `textfile` reads a caption page."""
    ff = _font_file(MONO_CANDIDATES if mono else FONT_CANDIDATES) or font
    parts = []
    if textfile:
        parts.append(f"textfile={textfile}")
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


def compose(ego_mp4, external_mp4, jpg_dir, tl, out_mp4):
    """Write out_mp4 (+ .timeline.json, demo_caps/, demo_card.png) from the two demo views (15 fps, played at 1.5×) or, without
    them, from the loop's per-tick JPEGs (0.8 s each). Returns out_mp4."""
    out_mp4 = Path(out_mp4); out_dir = out_mp4.parent; out_dir.mkdir(parents=True, exist_ok=True)
    pages = caption_pages(tl)
    caps = out_dir / "demo_caps"
    if caps.exists():
        shutil.rmtree(caps)
    caps.mkdir()
    (out_mp4.with_name(out_mp4.name + ".timeline.json")).write_text(json.dumps({**tl, "pages": pages}, indent=1, ensure_ascii=False))
    card = end_card(tl, out_dir / "demo_card.png")
    W, H = SIZE; pw, ph = PANE
    two_views = ego_mp4 is not None and external_mp4 is not None
    draws = ([_drawtext(text="first-person", x="16", y="12", size=20, color="#DDDDDD"), _drawtext(text="external camera", x=str(pw + 16), y="12", size=20, color="#DDDDDD")]
             if two_views else []) + [_drawtext(text_raw="'tick %{eif\\:floor(t/" + str(TICK_S) + ")\\:d}'", x="w-text_w-24", y="16", size=26, color="white", mono=True)]
    for k, p in enumerate(pages):
        f = caps / f"cap_{k:03d}.txt"; f.write_text(p["text"])
        if p["style"] == "EVENT":                             # top bar: right end of the left pane (two views) or the black top pad (per-tick cut)
            x, y, size = (f"{pw}-text_w-24", "14", 20) if two_views else ("24", "4", 18)
        else:
            x, y, size = "(w-text_w)/2", str(CAPTION_Y + (0 if p["style"] == "ASSISTANT" else 64)), 26
        draws.append(_drawtext(textfile=str(f), x=x, y=y, size=size, color=STYLE_COLOR[p["style"]], enable=f"between(t,{p['start']},{p['end']})"))
    chain = ",".join(draws)
    if two_views:
        inputs = ["-i", str(ego_mp4), "-i", str(external_mp4), "-loop", "1", "-framerate", str(FPS), "-t", "4", "-i", str(card)]
        pad_y = (ph - 540) // 2
        fg = (f"[0:v]setpts=PTS/1.5,fps={FPS},scale={pw}:540,pad={pw}:{ph}:0:{pad_y}:black[l];[1:v]setpts=PTS/1.5,fps={FPS},scale={pw}:540,pad={pw}:{ph}:0:{pad_y}:black[r];"
              f"[l][r]hstack=inputs=2[top];[top]pad={W}:{H}:0:0:black,{chain},format=yuv420p,setsar=1[main];[2:v]scale={W}:{H},fps={FPS},format=yuv420p,setsar=1[card];[main][card]concat=n=2:v=1:a=0[out]")
    else:
        pattern = str(Path(jpg_dir) / "tick_%04d.jpg")
        inputs = ["-framerate", str(round(1 / TICK_S, 4)), "-i", pattern, "-loop", "1", "-framerate", str(FPS), "-t", "4", "-i", str(card)]
        sh = int(round(W * 318 / 1042)); pad_y = (ph - sh) // 2
        fg = (f"[0:v]fps={FPS},scale={W}:{sh},pad={W}:{H}:0:{pad_y}:black,{chain},format=yuv420p,setsar=1[main];[1:v]scale={W}:{H},fps={FPS},format=yuv420p,setsar=1[card];[main][card]concat=n=2:v=1:a=0[out]")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", fg, "-map", "[out]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-r", str(FPS), "-movflags", "+faststart", str(out_mp4)]
    _ffmpeg(cmd)
    return out_mp4


def compose_clean(ego_mp4, external_mp4, out_mp4):
    """The two demo views side by side (first-person | external, 960×540 each) at 0.8 s per tick, with no captions, counter or end
    card: the page's interactive widget draws those itself from player_data.json."""
    out_mp4 = Path(out_mp4); out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fg = (f"[0:v]setpts=PTS/1.5,fps={FPS},scale=960:540[l];[1:v]setpts=PTS/1.5,fps={FPS},scale=960:540[r];"
          f"[l][r]hstack=inputs=2,format=yuv420p,setsar=1[out]")
    _ffmpeg(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(ego_mp4), "-i", str(external_mp4), "-filter_complex", fg, "-map", "[out]",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-r", str(FPS), "-movflags", "+faststart", str(out_mp4)])
    return out_mp4


def player_data(tl, rec):
    return {**tl, "pages": caption_pages(tl), "flags": rec.get("flags", []), "ticks_total": rec["ticks"], "cap": rec["cap"], "tref_ticks": rec["tref_ticks"],
            "errors_fired": rec.get("errors_fired", []), "moves": rec.get("moves", [])}


def present_episode(episode_dir, out_dir=None, footage="auto"):
    from device_video.paths import REPO_ROOT, load_project_config, outputs_dir
    episode_dir = Path(episode_dir)
    rec = json.loads((episode_dir / "record.json").read_text())
    tl = timeline(rec)
    out_dir = Path(out_dir) if out_dir else REPO_ROOT / "results" / "coffee_user_simulation" / episode_dir.name
    out_dir.mkdir(parents=True, exist_ok=True)
    vids = outputs_dir(load_project_config()) / "runs" / str(rec.get("final_run_id")) / "videos" / "demo"
    ego, ext = vids / "ego.mp4", vids / "external.mp4"
    use_demo = footage in ("auto", "demo") and ego.exists() and ext.exists()
    if footage == "demo" and not use_demo:
        raise FileNotFoundError(f"demo footage missing: {ego} / {ext}")
    out = compose(ego if use_demo else None, ext if use_demo else None, None if use_demo else episode_dir / "frames", tl, out_dir / "demo.mp4")
    if use_demo:
        compose_clean(ego, ext, out_dir / "demo_clean.mp4")
    (out_dir / "player_data.json").write_text(json.dumps(player_data(tl, rec), indent=1, ensure_ascii=False))
    shutil.copy2(episode_dir / "record.json", out_dir / "record.json")
    print(json.dumps({"episode": episode_dir.name, "footage": "demo" if use_demo else "ticks", "out": str(out), "duration_s": _probe_duration(out), "events": len(tl["events"]),
                      "injections": len(tl["injections"])}))
    return 0
