"""The vision-model judge: for every real step of the six videos, Gemini sees the real video around the step's timestamp (a ±5 s
window of the YouTube video) and one simulated first-person frame at the step's time, and answers whether it is the same action on
the same kind of object and how real the frame looks (1–5). Two conditions: `before` (the coverage re-enactment's ego render,
outputs/coffee_sim_realism/before/) and `after` (the realism run's). Cached per (condition, slug, step).

    cd experiments/coffee_sim_realism
    python -m judge.judge frames --condition before|after          # one PNG per real step from the ego video at the step's time
    python -m judge.judge score  --condition before|after [--limit N]   # Gemini (key: ~/.config/gemini/api_key, never printed)
    python -m judge.judge table                                    # results/coffee_sim_realism/tables/judge.md + judge.json
"""
import argparse
import collections
import json
import pathlib
import subprocess
import time

import yaml

EXP = pathlib.Path(__file__).resolve().parents[1]
ROOT = EXP.parents[1]
COVERAGE_STEPS = ROOT / "outputs" / "coffee_manual_coverage" / "steps"
RUNS = ROOT / "outputs" / "human_device_simulation" / "runs"
BEFORE = ROOT / "outputs" / "coffee_sim_realism" / "before"
OUT = ROOT / "outputs" / "coffee_sim_realism" / "judge"
TABLES = ROOT / "results" / "coffee_sim_realism" / "tables"
KEY_FILE = pathlib.Path.home() / ".config" / "gemini" / "api_key"          # never printed, never stored elsewhere
MODEL = "gemini-3.8-flash"
WINDOW_S = 5.0

PROMPT = """You are comparing a real how-to video with a 3D simulation that re-enacts it.
The real video (attached, a short window around {t}) shows this step: "{action} — {obj}{change}".
The attached image is one frame of the simulation at the moment it performs this step, seen from the person's own eyes (first-person camera).
Answer as JSON with exactly these keys:
 "same_action": true if the simulated frame shows the same physical action being done (the same kind of manipulation of the same part of the machine or the same kind of object), else false;
 "same_object": true if the object being handled in the simulation is the same kind of thing as in the video (a cup for a cup, a milk jug for a milk jug), else false;
 "realism": an integer 1-5 for how close the simulated frame looks to real footage of this step (materials, liquids, steam, foam, hands, lighting; 1 = cartoon-like, 5 = could pass for a photo);
 "note": at most 20 words on the most visible difference.
If the frame shows nothing related to the step (for instance the hand hides everything), set same_action false and say so in the note."""


def videos():
    return yaml.safe_load((EXP / "config" / "videos.yaml").read_text())["videos"]


def real_steps(vid):
    return json.loads((COVERAGE_STEPS / f"{vid}.json").read_text())["steps"]


def secs(t):
    p = [int(x) for x in t.split(":")]
    return p[0] * 60 + p[1] if len(p) == 2 else p[0] * 3600 + p[1] * 60 + p[2]


def mmss(s):
    """A protobuf Duration for the video window: whole seconds with an 's' ("1584s")."""
    return f"{int(round(s))}s"


def sim_times(condition, slug):
    """{real step: time in the simulated video} — the middle of the step's first sentence that ran."""
    if condition == "before":
        sem = json.loads((BEFORE / f"{slug}_semantic.json").read_text())
        rec = json.loads((ROOT / "outputs" / "coffee_manual_coverage" / "reenact" / f"real_{slug}.json").read_text())
    else:
        sem = json.loads((RUNS / f"realism_{slug}_seed37" / "semantic.json").read_text())
        rec = json.loads((ROOT / "outputs" / "coffee_sim_realism" / "programs" / f"realism_{slug}.json").read_text())
    ran = [a for a in sem["actions"]]
    if len(ran) != len(rec["actions"]) or any(a["text"] != b["action"] for a, b in zip(ran, rec["actions"])):
        raise ValueError(f"{condition} {slug}: the run's sentences differ from the program record")
    out = {}
    for a, b in zip(ran, rec["actions"]):
        if b["step"] is None or b["step"] in out or a.get("t_start") is None:
            continue
        out[b["step"]] = 0.5 * (float(a["t_start"]) + float(a["t_end"]))
    return out


def video_path(condition, slug):
    return BEFORE / f"{slug}_ego.mp4" if condition == "before" else RUNS / f"realism_{slug}_seed37" / "videos" / "demo" / "ego.mp4"


def frames(condition, slugs=None):
    for v in videos():
        if slugs and v["slug"] not in slugs:
            continue
        out = OUT / condition / "frames" / v["slug"]
        out.mkdir(parents=True, exist_ok=True)
        times = sim_times(condition, v["slug"])
        mp4 = video_path(condition, v["slug"])
        n = 0
        for step, t in times.items():
            png = out / f"step_{step:03d}.png"
            if png.exists():
                continue
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-threads", "1", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", str(png)], check=True)
            n += 1
        print(f"{condition} {v['slug']}: {len(times)} steps with a frame ({n} new)")


def prompt_for(step):
    change = f" · {step['state_change']}" if step.get("state_change") else ""
    return PROMPT.format(t=step["t"], action=step["action"], obj=step["object"], change=change)


def cache_key(condition, slug, step):
    return OUT / condition / "scores" / f"{slug}_{step:03d}.json"


def score(condition, limit=None, slugs=None):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=KEY_FILE.read_text().strip(), http_options=types.HttpOptions(timeout=300_000))
    done = 0
    for v in videos():
        if slugs and v["slug"] not in slugs:
            continue
        steps = real_steps(v["id"])
        times = sim_times(condition, v["slug"])
        url = f"https://www.youtube.com/watch?v={v['id']}"
        for step_n, t_sim in sorted(times.items()):
            key = cache_key(condition, v["slug"], step_n)
            png = OUT / condition / "frames" / v["slug"] / f"step_{step_n:03d}.png"
            if key.exists() or not png.exists():
                continue
            if limit is not None and done >= limit:
                return
            step = steps[step_n - 1]
            t0 = max(0, secs(step["t"]) - WINDOW_S); t1 = secs(step["t"]) + WINDOW_S
            parts = [types.Part(file_data=types.FileData(file_uri=url), video_metadata=types.VideoMetadata(start_offset=mmss(t0), end_offset=mmss(t1))),
                     types.Part.from_bytes(data=png.read_bytes(), mime_type="image/png"), types.Part(text=prompt_for(step))]
            t_call = time.time()
            r = client.models.generate_content(model=MODEL, contents=types.Content(parts=parts),
                                               config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1))
            ans = json.loads(r.text)
            rec = {"condition": condition, "slug": v["slug"], "video": v["id"], "step": step_n, "real": {"t": step["t"], "action": step["action"], "object": step["object"]},
                   "sim_t": round(t_sim, 2), "answer": ans, "model": MODEL, "seconds": round(time.time() - t_call, 1),
                   "usage": getattr(getattr(r, "usage_metadata", None), "total_token_count", None)}
            key.parent.mkdir(parents=True, exist_ok=True)
            key.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
            done += 1
            print(f"{condition} {v['slug']} step {step_n}: action {ans.get('same_action')} object {ans.get('same_object')} realism {ans.get('realism')} ({rec['seconds']} s, {rec['usage']} tok)", flush=True)


def table():
    rows = collections.defaultdict(lambda: {"n": 0, "same_action": 0, "same_object": 0, "realism": 0.0})
    per_step = collections.defaultdict(dict)
    for cond in ("before", "after"):
        for f in sorted((OUT / cond / "scores").glob("*.json")) if (OUT / cond / "scores").exists() else []:
            r = json.loads(f.read_text()); a = r["answer"]
            k = (cond, r["slug"]); rows[k]["n"] += 1; rows[k]["same_action"] += bool(a.get("same_action")); rows[k]["same_object"] += bool(a.get("same_object"))
            rows[k]["realism"] += float(a.get("realism") or 0)
            per_step[(r["slug"], r["step"])][cond] = a
    md = ["# The judge: before / after per video (Gemini, one frame per real step)", "", "| video | condition | steps | same action | same object | realism (1–5) |", "|---|---|---|---|---|---|"]
    doc = {"rows": [], "per_step": {}}
    for v in videos():
        for cond in ("before", "after"):
            r = rows.get((cond, v["slug"]))
            if not r or not r["n"]:
                continue
            md.append(f"| {v['slug']} | {cond} | {r['n']} | {r['same_action']}/{r['n']} ({100 * r['same_action'] / r['n']:.0f} %) | {r['same_object']}/{r['n']} ({100 * r['same_object'] / r['n']:.0f} %) | {r['realism'] / r['n']:.2f} |")
            doc["rows"].append({"slug": v["slug"], "condition": cond, "n": r["n"], "same_action": r["same_action"], "same_object": r["same_object"], "realism_mean": round(r["realism"] / r["n"], 3)})
    for cond in ("before", "after"):
        tot = [rows[k] for k in rows if k[0] == cond]
        if tot:
            n = sum(x["n"] for x in tot)
            md.append(f"| **all** | {cond} | {n} | {sum(x['same_action'] for x in tot)}/{n} | {sum(x['same_object'] for x in tot)}/{n} | {sum(x['realism'] for x in tot) / n:.2f} |")
    doc["per_step"] = {f"{k[0]}:{k[1]}": v for k, v in per_step.items()}
    TABLES.mkdir(parents=True, exist_ok=True)
    (TABLES / "judge.md").write_text("\n".join(md) + "\n")
    (TABLES / "judge.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    print("\n".join(md))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["frames", "score", "table"])
    ap.add_argument("--condition", choices=["before", "after"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--slugs", nargs="*", default=None)
    a = ap.parse_args()
    if a.command == "frames":
        frames(a.condition, a.slugs)
    elif a.command == "score":
        score(a.condition, a.limit, a.slugs)
    else:
        table()


if __name__ == "__main__":
    main()
