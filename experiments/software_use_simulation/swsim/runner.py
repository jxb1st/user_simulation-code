"""Runs on a MIG node against the real server (or anywhere against FakeBlender): one episode of a program with the fake agents, one
clip per primitive family, the demo videos. Everything a job needs beyond the engine: the launcher, the frame folders, ffmpeg."""
import json
import shutil
import subprocess
import time
from pathlib import Path

from swsim import clips as clips_mod
from swsim import programs
from swsim.agents import FakeAssistant, FakeUser
from swsim.engine import SoftwareEngine
from swsim.graph import state_text
from swsim.rollout import Episode


def encode_mp4(frames_dir, out_mp4, start=1, fps=None):
    cmd = clips_mod.ffmpeg_cmd(frames_dir, out_mp4, fps=fps, start=start)
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    return Path(out_mp4)


def start_server(out_dir, port):
    """Launcher + client; the caller stops the launcher. Prints the server's hello."""
    from swsim.client import BlenderClient
    from swsim.launch import Launcher
    L = Launcher(out_dir, port=port).start()
    try:
        c = BlenderClient(port=port, connect_wait_s=240, alive=L.alive)
    except OSError as e:
        L.stop()
        raise RuntimeError(f"could not connect: {e}\n--- blender.log tail\n{L.log_tail()}") from None
    h = c.call("hello")
    print("hello:", h["blender"], h["window"], h["workspace"], flush=True)
    return L, c


def run_episode(program_id, out_dir, client, cap=None, first=None, encode_video=True, encode=None, verbose=True):
    """A program with FakeUser / FakeAssistant on `client`; record.json, states.jsonl, frames/, demo.mp4 under out_dir."""
    if encode is not None:                                  # keyword alias used by the tests
        encode_video = encode
    out = Path(out_dir)
    prog = programs.load_program(program_id)
    if first:
        prog.sentences, prog.provenance = prog.sentences[:first], prog.provenance[:first]
    eng = SoftwareEngine(prog, client, frames_dir=out / "frames")
    user = FakeUser(prog)
    ep = Episode(eng, user, FakeAssistant(), out, **({"cap_ticks": cap} if cap else {}))
    t0 = time.time()
    rec = ep.run()
    rec["wall_s"] = round(time.time() - t0, 1)
    if verbose:
        for a in rec["actions"]:
            print(f"  [{a['i']}] t{a['t_issue']}→{a['t_done']} {a['status']:9s} {a['cmd']!r}" + ("" if a["status"] == "finished" else f"  — {a['feedback']['message']}"), flush=True)
        print("  final:", rec["state_final"], flush=True)
        print(f"  sub-goals {rec['subgoals']['n_satisfied']}/{rec['subgoals']['n_subgoals']} · {rec['outcome']} in {rec['ticks']} ticks ({rec['wall_s']} s)", flush=True)
    try:
        eng.save(out / "final.blend")
    except Exception as e:                                  # the fake has nothing to save
        rec["save_error"] = str(e)
    if encode_video and rec["ticks"] > 0:
        rec["video"] = str(encode_mp4(out / "frames", out / "demo.mp4"))
    (out / "record.json").write_text(json.dumps(rec, indent=1))
    return rec


def run_clip(spec, out_dir, client, encode_video=True, encode=None):
    """One clip: reset to the file, run `before` unseen, then the sentence and the tail ticks; frames renumbered from 1, poster, mp4."""
    if encode is not None:
        encode_video = encode
    d = Path(out_dir) / spec.id
    if d.exists():
        shutil.rmtree(d)
    (d / "frames").mkdir(parents=True)
    prog = programs.Program(id=f"clip:{spec.id}", software="blender", goal=spec.sentence, initial_file=spec.file, task_source={}, names=dict(spec.names),
                            sentences=spec.before + [spec.sentence], provenance=[None] * (len(spec.before) + 1), subgoals_raw=[])
    eng = SoftwareEngine(prog, client, frames_dir=d / "all")
    info = {"id": spec.id, "family": spec.family, "sentence": spec.sentence, "before": list(spec.before), "ok": True, "error": None, "ticks": 0}
    for s in spec.before:
        r = eng.issue(s)
        if r.status == "rejected":
            info.update(ok=False, error=f"before {s!r}: {r.feedback['message']}")
            return _clip_done(info, d)
        while eng.running is not None:
            eng.idle_tick()
        a = eng.actions[-1]
        if a["status"] != "finished":
            info.update(ok=False, error=f"before {s!r}: {a['feedback']['message']}")
            return _clip_done(info, d)
    t0 = eng.tick
    r = eng.issue(spec.sentence)
    if r.status == "rejected":
        info.update(ok=False, error=r.feedback["message"])
        return _clip_done(info, d)
    while eng.running is not None:
        eng.idle_tick()
    a = eng.actions[-1]
    if a["status"] != "finished":
        info.update(ok=False, error=a["feedback"]["message"])
    for _ in range(spec.tail):
        eng.idle_tick()
    k = 0
    for t in range(t0 + 1, eng.tick + 1):
        p = eng.frame_path(t)
        if p and p.exists():
            k += 1
            shutil.copy2(p, d / "frames" / f"frame_{k:05d}.png")
    info["ticks"] = k
    info["feedback"] = a["feedback"]["message"]
    info["state"] = state_text(eng.graph())
    if k:
        shutil.copy2(d / "frames" / f"frame_{k:05d}.png", d / "poster.png")
        if encode_video:
            info["video"] = str(encode_mp4(d / "frames", d / f"{spec.id}.mp4"))
    shutil.rmtree(d / "all", ignore_errors=True)
    return _clip_done(info, d)


def _clip_done(info, d):
    (d / "clip.json").write_text(json.dumps(info, indent=1))
    return info


def run_all_clips(out_dir, client, ids=None, encode_video=True):
    """Every clip, or the `ids` given; with ids the existing clips.json keeps the other clips' rows (a partial re-run)."""
    prev = {}
    done_path = Path(out_dir) / "clips.json"
    if ids and done_path.exists():
        prev = {r["id"]: r for r in json.loads(done_path.read_text())}
    rows = []
    for spec in clips_mod.clip_specs():
        if ids and spec.id not in ids:
            continue
        t0 = time.time()
        try:
            info = run_clip(spec, out_dir, client, encode_video=encode_video)
        except Exception as e:                              # a server error must not end the run: report it with the clip
            info = {"id": spec.id, "family": spec.family, "sentence": spec.sentence, "ok": False, "error": f"{type(e).__name__}: {e}", "ticks": 0}
        info["wall_s"] = round(time.time() - t0, 1)
        rows.append(info)
        print(f"clip {spec.id:18s} {'ok ' if info['ok'] else 'FAIL'} {info['ticks']:2d} ticks {info['wall_s']:5.1f} s" + ("" if info["ok"] else f"  — {info['error']}"), flush=True)
    if prev:
        new = {r["id"]: r for r in rows}
        rows = [new.get(spec.id, prev.get(spec.id)) for spec in clips_mod.clip_specs() if spec.id in new or spec.id in prev]
    done_path.write_text(json.dumps(rows, indent=1))
    return rows
