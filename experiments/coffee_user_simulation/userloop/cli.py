"""`python -m userloop …`: run an episode (GPU job, or --dry-run on the CPU with real Gemini and fake bake / render), print a case's
reference time, smoke-test the loop-profile render on a node, cut the presentation video."""
import argparse
import json
import sys
import time
from pathlib import Path

from userloop import cases, constants as C


def episode_id(case, persona, seed):
    return f"{case}-{persona}-s{int(seed)}"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="userloop")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run one episode (resumes from its checkpoint with --resume)")
    r.add_argument("--case", required=True); r.add_argument("--persona", required=True); r.add_argument("--seed", type=int, default=37)
    r.add_argument("--device", default="GPU", choices=["GPU", "CPU"]); r.add_argument("--latency", default="fixed", choices=["fixed", "measured"])
    r.add_argument("--resume", action="store_true"); r.add_argument("--no-events", action="store_true")
    r.add_argument("--dry-run", type=int, default=None, metavar="TICKS", help="real Gemini, fake bake and render, stop after TICKS (login-node check of the prompts)")
    r.add_argument("--out", default=None, help="episode directory (default outputs/coffee_user_simulation/<episode id>)")
    t = sub.add_parser("tref", help="the case's reference time"); t.add_argument("--case", required=True)
    s = sub.add_parser("smoke-render", help="render a few loop-profile frames of an existing run on this node")
    s.add_argument("--run", required=True); s.add_argument("--view", default="ego", choices=["external", "ego", "detail"]); s.add_argument("--frames", type=int, default=10)
    s.add_argument("--device", default="GPU", choices=["GPU", "CPU"]); s.add_argument("--out", default=None)
    p = sub.add_parser("present", help="the presentation cut of a recorded episode"); p.add_argument("--episode", required=True); p.add_argument("--out", default=None)
    p.add_argument("--footage", default="auto", choices=["auto", "demo", "ticks"])
    return ap.parse_args(argv)


def _outputs_root():
    from device_video.paths import REPO_ROOT
    return REPO_ROOT / "outputs" / "coffee_user_simulation"


def cmd_run(a):
    from userloop.events import EventSpec, Scheduler
    from userloop.gemini import GeminiText, GeminiVision
    from userloop.rollout import Episode
    case = cases.load_case(a.case)
    eid = episode_id(a.case, a.persona, a.seed)
    out = Path(a.out) if a.out else _outputs_root() / eid
    runner = renderer = runs_root = None
    if a.dry_run:
        from userloop.dryrun import FakeRenderer, FakeRunner
        out = Path(a.out) if a.out else _outputs_root() / f"dryrun-{eid}"
        runs_root = out / "runs"
        runner, renderer = FakeRunner(runs_root), FakeRenderer()
        case = {**case, "cap_ticks": int(a.dry_run)}
    user_client, assistant_client = GeminiText(), GeminiVision()
    sched = None if a.no_events else Scheduler([EventSpec.from_dict(e) for e in case["events"]])
    if a.resume and (out / "record.json").exists() and json.loads((out / "record.json").read_text()).get("outcome") not in (None, "running") and \
            not str(json.loads((out / "record.json").read_text()).get("outcome", "")).startswith("aborted"):
        print(f"[userloop] {eid} already finished ({json.loads((out / 'record.json').read_text()).get('outcome')}); nothing to do")
        return 0
    if a.resume and (out / "checkpoint.json").exists():
        ep = Episode.resume(out, user_client, assistant_client, runner=runner, renderer=renderer, runs_root=runs_root, device=a.device, scheduler=sched)
        print(f"[userloop] resuming {eid} from tick {ep.resumed_from_tick}")
    else:
        ep = Episode(case, a.persona, a.seed, out, user_client, assistant_client, runner=runner, renderer=renderer, device=a.device,
                     latency=a.latency, scheduler=sched, runs_root=runs_root, no_events=a.no_events)
    print(f"[userloop] {eid}: cap {case['cap_ticks']} ticks (Tref {case['tref_ticks']} + {case['allowance_ticks']}), events {[e['err'] for e in case['events']] if sched else 'off'}, "
          f"device {a.device}, latency {a.latency}{' (dry run)' if a.dry_run else ''} → {out}", flush=True)
    t0 = time.time()
    rec = ep.run()
    print(f"[userloop] done: outcome {rec['outcome']} after {rec['ticks']} ticks, {len(rec['actions'])} commands, {rec['assistant_backend']['calls']} assistant calls, "
          f"{rec['user_backend']['calls']} user calls, {len(rec['injections'])} events, {rec['bakes']} bakes, {time.time() - t0:.0f} s wall", flush=True)
    for r in rec["conversation"]:
        if r["text"]:
            print(f"   t{r['t']:3d} {'assistant' if r['speaker'] == 'vlm' else 'user     '}: {r['text']}")
    return 0 if rec["outcome"] in ("won", "timeout") else 1


def cmd_tref(a):
    c = cases.load_case(a.case)
    print(json.dumps({"case": a.case, "program_id": c["program_id"], "actions": len(c["actions"]), "tref_s": round(c["tref_s"], 2), "tref_ticks": c["tref_ticks"],
                      "allowance_ticks": c["allowance_ticks"], "cap_ticks": c["cap_ticks"]}))
    return 0


def cmd_smoke(a):
    from device_video.render import render_frames
    out = Path(a.out) if a.out else _outputs_root() / "smoke" / f"{a.run}-{a.view}-{a.device}"
    f1 = C.FRAMES_PER_TICK * (int(a.frames) - 1)
    t0 = time.time()
    rep = render_frames(a.run, "loop", a.view, 0, f1, C.FRAMES_PER_TICK, out, a.device)
    print(json.dumps({"run": a.run, "view": a.view, "device": a.device, "frames": rep.get("frames_rendered"), "seconds_per_frame": rep.get("seconds_per_frame_mean"),
                      "engine": rep.get("engine"), "wall_s": round(time.time() - t0, 1), "out": str(out)}))
    return 0


def cmd_present(a):
    from userloop.present import present_episode
    return present_episode(Path(a.episode), Path(a.out) if a.out else None, footage=a.footage)


def main(argv=None):
    a = parse_args(argv)
    return {"run": cmd_run, "tref": cmd_tref, "smoke-render": cmd_smoke, "present": cmd_present}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
