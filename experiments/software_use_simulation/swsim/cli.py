"""python -m swsim forms | smoke --program P --out DIR [--port N] [--first K] | run --program P --out DIR [--fake] [--cap N] [--first K] [--port N]
              | clips --out DIR [--port N] [--ids a b …] | demos --out DIR [--port N] [--programs p q …]"""
import argparse
import json
import sys
import time

from swsim import actions, programs
from swsim.graph import state_text


def cmd_forms(a):
    fs = actions.load_set()
    for t in actions.forms(fs):
        print(t)
    return 0


def cmd_smoke(a):
    """Launch Xvfb + Blender, reset to the program's file, run its first K sentences step by step, write frames and smoke.json."""
    sys.path.insert(0, str(__import__("swsim.paths", fromlist=["BLENDER_SCRIPTS"]).BLENDER_SCRIPTS))
    import ui
    from swsim.client import BlenderClient, ServerError
    from swsim.launch import Launcher
    fs = actions.load_set()
    prog = programs.load_program(a.program, fs)
    L = Launcher(a.out, port=a.port).start()
    rows = []
    try:
        try:
            c = BlenderClient(port=a.port, connect_wait_s=240, alive=L.alive)
        except OSError as e:
            print("could not connect:", e, "\n--- blender.log tail\n" + L.log_tail(), flush=True)
            raise
        hello = c.call("hello")
        print("hello:", hello["blender"], hello["window"], hello["workspace"], flush=True)
        r = c.call("reset", file=str(prog.initial_file), frames_dir=f"{a.out}/frames")
        graph = r["graph"]
        print("reset:", state_text(graph), flush=True)
        for k, sentence in enumerate(prog.sentences[: a.first] if a.first else prog.sentences, 1):
            row = {"k": k, "sentence": sentence, "ok": True, "ticks": 0, "steps": [], "errors": []}
            try:
                parsed = actions.parse(fs, sentence)
                steps = ui.plan(parsed, graph, prog.names)
            except (actions.Refusal, KeyError) as e:
                row.update(ok=False, errors=[f"plan: {e}"])
                rows.append(row)
                print(f"[{k}] {sentence!r} -> refused: {e}", flush=True)
                continue
            r = c.call("issue", action=k, steps=[s.as_dict() for s in steps])
            t0 = time.time()
            while True:
                r = c.call("tick")
                graph = r["graph"]
                row["ticks"] += 1
                for d in r["done"]:
                    row["steps"].append(d)
                    if not d["ok"]:
                        row["ok"] = False
                        row["errors"].append(d["error"])
                if r["running"] is None and r["queue"] == 0:
                    break
            row["frame"] = r["frame"]
            row["state"] = state_text(graph)
            row["wall_s"] = round(time.time() - t0, 2)
            rows.append(row)
            print(f"[{k}] {sentence!r} -> {'ok' if row['ok'] else 'FAILED ' + '; '.join(row['errors'])} in {row['ticks']} ticks ({row['wall_s']} s)", flush=True)
            print("     ", row["state"], flush=True)
        c.call("save", path=f"{a.out}/final.blend")
        c.call("quit")
    except ServerError as e:
        print("server error:", e, flush=True)
        rows.append({"error": str(e)})
    finally:
        L.stop()
    json.dump(rows, open(f"{a.out}/smoke.json", "w"), indent=1)
    n_ok = sum(1 for r in rows if r.get("ok"))
    print(f"smoke: {n_ok}/{len(rows)} sentences ok -> {a.out}/smoke.json", flush=True)
    return 0 if n_ok == len(rows) else 1


def _with_server(a, fn):
    from swsim import runner
    if getattr(a, "fake", False):
        from swsim.fakes import FakeBlender
        return fn(FakeBlender())
    L, c = runner.start_server(getattr(a, "out_server", a.out), a.port)
    try:
        return fn(c)
    finally:
        try:
            c.call("quit")
        except Exception:
            pass
        L.stop()


def cmd_run(a):
    from swsim import runner
    rec = _with_server(a, lambda c: runner.run_episode(a.program, a.out, c, cap=a.cap, first=a.first, encode_video=not a.fake))
    return 0 if rec["outcome"] == "done" else 1


def cmd_clips(a):
    from swsim import runner
    rows = _with_server(a, lambda c: runner.run_all_clips(a.out, c, ids=a.ids, encode_video=not a.fake))
    n_ok = sum(1 for r in rows if r["ok"])
    print(f"clips: {n_ok}/{len(rows)} ok -> {a.out}/clips.json", flush=True)
    return 0 if n_ok == len(rows) else 1


def cmd_demos(a):
    from swsim import runner
    ids = a.programs or programs.list_programs()

    def go(c):
        out = []
        for pid in ids:
            print(f"=== {pid}", flush=True)
            out.append(runner.run_episode(pid, f"{a.out}/{pid}", c, encode_video=not a.fake))
        return out
    recs = _with_server(a, go)
    n_ok = sum(1 for r in recs if r["outcome"] == "done" and r["subgoals"]["success"])
    print(f"demos: {n_ok}/{len(recs)} programs done with every sub-goal", flush=True)
    return 0 if n_ok == len(recs) else 1


def cmd_episode(a):
    """One closed-loop episode: Gemini user + Gemini assistant (or scripted stand-ins with --dry-run) on the real or fake server."""
    from swsim.loop import cases
    from swsim.loop.rollout import Episode
    from swsim import runner
    case = cases.load_case(a.case)
    out = f"{a.out}/{a.case}-{a.persona}-s{a.seed}"
    if a.dry_run:
        from swsim.loop.fakes import ScriptedAssistant, ScriptedUser
        user_client, assistant_client = ScriptedUser(), ScriptedAssistant()
    else:
        from userloop.gemini import GeminiText, GeminiVision
        user_client, assistant_client = GeminiText(), GeminiVision()

    def go(c):
        ep = Episode(case, a.persona, a.seed, out, user_client, assistant_client, c, latency=a.latency, no_events=a.no_events)
        rec = ep.run()
        print(f"{a.case} {a.persona} s{a.seed}: {rec['outcome']} in {rec['ticks']} ticks · sub-goals {rec['progress']['n_satisfied']}/{rec['progress']['n_subgoals']} · "
              f"assistant calls {len(rec['assist_latency'])} · user calls {rec['user_backend']['calls']} · injections {[i['catalogue'] for i in rec['injections']]} · {rec['wall_s']} s", flush=True)
        for r in rec["conversation"]:
            if r["text"]:
                print(f"  t{r['t']:>3} {'assistant' if r['speaker'] == 'vlm' else 'user     '}: {r['text']}" + (f"  [flag {r['flag']}]" if r.get("flag") else ""), flush=True)
        if rec["ticks"] > 0 and not a.fake:
            try:
                rec["video"] = str(runner.encode_mp4(f"{out}/frames", f"{out}/demo.mp4", start=0))
            except Exception as e:
                print("video not encoded:", e, flush=True)
        return rec
    a.out_server = out
    rec = _with_server(a, go)
    return 0 if rec["outcome"] == "won" else 1


def cmd_episodes(a):
    """SLURM array helper: task index → (case, persona) over the cases × the three personas, then cmd_episode."""
    from swsim.loop import cases
    personas = list(cases.load_personas())
    combos = [(c, p) for c in cases.list_cases() for p in personas]
    if not 0 <= a.index < len(combos):
        raise SystemExit(f"index {a.index} outside 0..{len(combos) - 1}")
    a.case, a.persona = combos[a.index]
    print(f"array task {a.index}: {a.case} × {a.persona}", flush=True)
    return cmd_episode(a)


def cmd_present(a):
    """The presentation cut of every episode (captions, tick counter, event markers, end card) → results/.../episodes/<episode>/demo.mp4."""
    from swsim.loop.present import present_all
    n = present_all(a.episodes, a.out, force=a.force, only=a.only)
    print(f"{n} episode(s) presented under {a.out}", flush=True)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="swsim")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("forms").set_defaults(fn=cmd_forms)
    s = sub.add_parser("smoke")
    s.add_argument("--program", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--port", type=int, default=5555)
    s.add_argument("--first", type=int, default=0)
    s.set_defaults(fn=cmd_smoke)
    r = sub.add_parser("run")
    r.add_argument("--program", required=True); r.add_argument("--out", required=True); r.add_argument("--port", type=int, default=5555)
    r.add_argument("--fake", action="store_true"); r.add_argument("--cap", type=int, default=None); r.add_argument("--first", type=int, default=None)
    r.set_defaults(fn=cmd_run)
    k = sub.add_parser("clips")
    k.add_argument("--out", required=True); k.add_argument("--port", type=int, default=5555); k.add_argument("--fake", action="store_true")
    k.add_argument("--ids", nargs="*", default=None)
    k.set_defaults(fn=cmd_clips)
    d = sub.add_parser("demos")
    d.add_argument("--out", required=True); d.add_argument("--port", type=int, default=5555); d.add_argument("--fake", action="store_true")
    d.add_argument("--programs", nargs="*", default=None)
    d.set_defaults(fn=cmd_demos)
    for name, fn in (("episode", cmd_episode), ("episodes", cmd_episodes)):
        e = sub.add_parser(name)
        if name == "episode":
            e.add_argument("--case", required=True); e.add_argument("--persona", default="classic_novice")
        else:
            e.add_argument("--index", type=int, required=True)
        e.add_argument("--seed", type=int, default=37); e.add_argument("--out", required=True); e.add_argument("--port", type=int, default=5555)
        e.add_argument("--fake", action="store_true", help="the fake server (no Blender)"); e.add_argument("--dry-run", action="store_true", help="scripted agents (no Gemini)")
        e.add_argument("--no-events", action="store_true"); e.add_argument("--latency", default="fixed", choices=["fixed", "measured"])
        e.set_defaults(fn=fn)
    q = sub.add_parser("present")
    q.add_argument("--episodes", default="outputs/software_use_simulation/episodes"); q.add_argument("--out", default="results/software_use_simulation/episodes")
    q.add_argument("--force", action="store_true"); q.add_argument("--only", nargs="*", default=None)
    q.set_defaults(fn=cmd_present)
    a = p.parse_args(argv)
    return a.fn(a)
