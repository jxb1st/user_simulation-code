"""A program = a scene + a list of action sentences. `run_program` grounds and expands every action through a Session
(one command at a time, feedback per command), writes the sequence YAML the executor understands, runs the existing
pipeline on it (compile → bake → proxies → physics → bake_run → records) and writes semantic.json next to the run: per
action the request, grounding, normalized values, the primitive steps, the status, the model-facing feedback, and the
achieved values read back from the baked targets (ACTION_SPACE.md Sec. 6 and 9)."""
import json
import math
from pathlib import Path

import numpy as np
import yaml

from device_video import run as run_mod
from device_video.paths import load_project_config, outputs_dir
from device_video.semantic.action_space import write_space
from device_video.semantic.families import FAMILIES
from device_video.semantic.session import Session


START_BLOCKS = ("device", "ledger", "at", "variants")


def load_program(path):
    """The program with its `proc:` steps expanded to sentences (semantic/procedures.py): `actions` is then a list of strings and
    `provenance` a parallel list ({proc, args, k, n, repeat} or None)."""
    prog = yaml.safe_load(Path(path).read_text())
    for key in ("program_id", "scene", "actions"):
        if key not in prog:
            raise KeyError(f"program {path}: missing {key!r}")
    initial_state_of(prog)                                                  # a malformed start state fails at load
    from device_video.semantic.procedures import expand_actions, load_procedures
    if any(isinstance(a, dict) and "proc" in a for a in prog["actions"]):
        from device_video import scene as scene_mod
        procs = load_procedures(scene_mod.load(prog["scene"])[1]["device_id"])   # the procedures are the device's (a scene may be named otherwise)
    else:
        procs = {}
    prog["actions"], prog["provenance"] = expand_actions(prog["actions"], procs)
    return prog


def initial_state_of(prog):
    """A program's starting state for Session(initial_state=…): its `start_state: {device, ledger, at}` (plan 2 Task 5) passed through
    whole, or the older flat `initial_state` (ledger rows + at); None when it has neither. Both at once, or an unknown block, raise."""
    if "start_state" in prog:
        if "initial_state" in prog:
            raise ValueError(f"program {prog.get('program_id')}: give start_state or initial_state, not both")
        st = prog["start_state"] or {}
        unknown = sorted(set(st) - set(START_BLOCKS))
        if unknown:
            raise KeyError(f"program {prog.get('program_id')}: start_state blocks are {', '.join(START_BLOCKS)}; unknown: {', '.join(unknown)}")
        return st
    return prog.get("initial_state")


def session_for(prog, grounding="rules", model=None, client=None, cache_dir=None):
    """Run every action of a program through a fresh session (the sentences are the queue; feedback is kept per command)."""
    s = Session(prog["scene"], prog.get("seed", 37), grounding=grounding, model=model, client=client,
                cache_dir=grounding_cache_dir() if cache_dir is None else cache_dir, initial_state=initial_state_of(prog))
    for line in prog["actions"]:
        s.step(line if isinstance(line, str) else line["action"])
    s.finish()
    return s


def grounding_cache_dir():
    return outputs_dir(load_project_config()) / "semantic" / "grounding_cache"


def expand_program(prog, grounding="rules", model=None):
    """Ground and expand the actions; returns (sequence dict, results, graph, state, header)."""
    s = session_for(prog, grounding, model)
    seq, header = s.sequence(prog["program_id"], prog.get("goal"))
    return seq, s.results, s.graph, s.state, header


def write_sequence(seq, header, path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump({k: v for k, v in seq.items() if k != "steps"}, sort_keys=False)
    steps = "steps:\n" + "".join("  - " + yaml.safe_dump(s, default_flow_style=True, sort_keys=False, width=10000).strip() + "\n" for s in seq["steps"])
    path.write_text("\n".join(header) + "\n" + body + steps)
    return path


def expand_and_write(prog, grounding="rules", model=None):
    """Expand a program and write outputs/semantic/<id>/{sequence.yaml, semantic.json} and the device's action-space files."""
    cfg = load_project_config()
    s = session_for(prog, grounding, model)
    from device_video.semantic import subgoals as subgoals_mod
    subgoals = subgoals_mod.load(prog, s.graphs[0])                          # validated before anything is written (SubgoalError names the fault)
    seq, header = s.sequence(prog["program_id"], prog.get("goal"))
    prog_dir = outputs_dir(cfg) / "semantic" / prog["program_id"]
    seq_path = write_sequence(seq, header, prog_dir / "sequence.yaml")
    md, js = write_space(s.space, outputs_dir(cfg) / "semantic" / "action_space")
    write_prompts(prog, s, prog_dir)
    record = {"program_id": prog["program_id"], "scene": prog["scene"], "device": s.graph.device_id, "goal": prog.get("goal"),
              "actions": [{**r.as_record(), "graph_changes": ch, "proc": pv} for r, ch, pv in zip(s.results, s.changes, prog.get("provenance") or [None] * len(s.results))],
              "feedback": s.feedback,
              "families": {k: {"signature": v[0], "meaning": v[1]} for k, v in FAMILIES.items()},
              "action_space": str(js), "grounding": s.grounding_record(), "state_final": s.state.snapshot(), "sequence": str(seq_path),
              "initial_state": initial_state_of(prog) or {}, "initial_state_words": seq.get("initial_state_words", ""),
              "scene_graph": {"initial": s.graphs[0], "final": s.graphs[-1]}}
    record["progress"] = s.progress(subgoals)                                   # None for a program without sub-goals
    (prog_dir / "semantic.json").write_text(json.dumps(record, indent=1, default=_json_default))
    return s, seq, seq_path, record, prog_dir


def finalize_record(s, record, run_dir, seq):
    """A recorded run's record: the achieved values read back from the run directory's targets (and physics verdicts), every action
    keeping its graph_changes, and the run_dir. Returns the record unchanged when the run has no targets yet."""
    run_dir = Path(run_dir)
    if not (run_dir / "targets.npz").exists():
        return record
    achieved_values(s.results, run_dir, seq, s.graph)
    prov = [a.get("proc") for a in record["actions"]]
    record["actions"] = [{**r.as_record(), "graph_changes": ch, "proc": pv} for r, ch, pv in zip(s.results, s.changes, prov)]
    record["run_dir"] = str(run_dir)
    return record


def write_record(record, prog_dir, run_dir):
    """semantic.json next to the program's outputs and, when the run has a manifest, in the run directory."""
    (Path(prog_dir) / "semantic.json").write_text(json.dumps(record, indent=1, default=_json_default))
    if (Path(run_dir) / "manifest.json").exists():
        (Path(run_dir) / "semantic.json").write_text(json.dumps(record, indent=1, default=_json_default))


class ProgressRefused(RuntimeError):
    """A recorded run whose steps differ from today's expansion: rewriting its record would describe a run that was never baked."""


def progress_program(path):
    """Replay a program on the CPU and rewrite its semantic.json (outputs/semantic/<id>/ and, for a recorded run with identical
    steps, the run directory's copy with the achieved values) carrying the scene graph and the sub-goal progress record."""
    cfg = load_project_config()
    prog = load_program(path)
    s0 = session_for(prog)
    seq0, _ = s0.sequence(prog["program_id"], prog.get("goal"))
    run_dir = outputs_dir(cfg) / "runs" / f"{prog['program_id']}_seed{seq0['seed']}"
    own = run_dir / "sequence.yaml"
    if own.exists() and seq0["steps"] != yaml.safe_load(own.read_text())["steps"]:
        raise ProgressRefused(f"{run_dir.name}: the run's steps differ from today's expansion (re-bake needed); nothing written")
    s, seq, seq_path, record, prog_dir = expand_and_write(prog)
    if (run_dir / "targets.npz").exists():
        write_record(finalize_record(s, record, run_dir, seq), prog_dir, run_dir)
    return record


def progress_all(programs=None):
    """`semantic progress`: every config/programs/*.yaml (or the given ids / paths); prints one line per program, writes the task
    table results/human_device_simulation/tables/task_progress.md; returns 1 when any run was refused."""
    from device_video.paths import CONFIG_DIR, REPO_ROOT
    from device_video.semantic.subgoals import SubgoalError, write_table
    if programs:
        paths = [Path(x) if Path(x).exists() else CONFIG_DIR / "programs" / f"{x}.yaml" for x in programs]
    else:
        paths = sorted((CONFIG_DIR / "programs").glob("*.yaml"))
    rows, refused = [], 0
    for path in paths:
        try:
            rec = progress_program(path)
        except ProgressRefused as e:
            print(f"refused {path.stem}: {e}")
            refused += 1
            continue
        except SubgoalError as e:
            print(f"error   {path.stem}: {e}")
            refused += 1
            continue
        pr = rec.get("progress")
        if pr is None:
            print(f"none    {rec['program_id']} (no sub-goals)")
            continue
        print(f"ok      {rec['program_id']} success={pr['success']} {pr['n_satisfied']}/{pr['n_subgoals']} t_ref={pr['t_ref_s']:.2f} s")
        rows.append({"program": rec["program_id"], "device": rec["device"], "n_subgoals": pr["n_subgoals"], "n_satisfied": pr["n_satisfied"],
                     "success": pr["success"], "t_ref_s": pr["t_ref_s"]})
    if rows:
        md = write_table(rows, REPO_ROOT / "results" / "human_device_simulation" / "tables" / "task_progress.md")
        print(f"[semantic] progress table ({len(rows)} tasks) → {md}")
    return 1 if refused else 0


def write_prompts(prog, s, prog_dir):
    """prompt_turn1.txt: what a user model would read before its first command (the program's sentences as its queue);
    prompt_final.txt: the same after the last command, with every feedback record and an empty queue."""
    actions = [a if isinstance(a, str) else a["action"] for a in prog["actions"]]
    fresh = Session(prog["scene"], prog.get("seed", 37), initial_state=initial_state_of(prog))
    (prog_dir / "prompt_turn1.txt").write_text(fresh.prompt(prog.get("goal"), queue=actions))
    (prog_dir / "prompt_final.txt").write_text(s.prompt(prog.get("goal")))


def achieved_values(results, run_dir, seq, graph):
    """Read what the executor realized: joint values / prop positions at each action's end from the compiled targets
    (or the baked trajectory when present), and the physics verdict of its presses."""
    run_dir = Path(run_dir)
    tg = np.load(run_dir / "targets.npz", allow_pickle=True)
    meta = json.loads((run_dir / "targets.json").read_text())
    hz = meta["meta"]["control_hz"]
    traj = np.load(run_dir / "trajectory.npz") if (run_dir / "trajectory.npz").exists() else None
    manifest = json.loads((run_dir / "manifest.json").read_text()) if (run_dir / "manifest.json").exists() else {}
    phys = manifest.get("physics", {})
    step_events = {e["id"]: e for e in meta["events"] if e.get("type") == "step"}
    for r in results:
        if r.status != "planned":
            continue
        t_end = max((step_events[s]["t_end"] for s in r.steps if s in step_events), default=None)
        if t_end is None:
            r.status = "succeeded"                      # an action that needed no motion (e.g. go_to a target already in reach)
            continue
        k = min(int(round(t_end * hz)), len(tg["t"]) - 1)
        ach = {"t_end_s": round(t_end, 2)}
        tgt = r.grounded.get("target", {}).get("entity")
        if r.family in ("open", "close") and tgt:
            e = graph.by_id[tgt]
            key = f"dev.{e.part}" if f"dev.{e.part}" in tg.files else None
            q = None
            if traj is not None and f"joint.{e.part}" in traj.files:
                q = float(traj[f"joint.{e.part}"][min(int(round(t_end * manifest["timing"]["fps"])), len(traj["t"]) - 1)])
            elif key:
                q = float(tg[key][k])
            if q is not None and not math.isnan(q):
                c = e.control
                ach.update({"joint": round(q, 4), "opening": round((q - c["closed"]) / (c["open"] - c["closed"]), 3)})
        if r.family in ("turn", "set") and tgt:
            e = graph.by_id[tgt]
            if e.kind == "region":
                e = next(c for c in graph.of_kind("control") if c.control.get("zone") == e.id)
            key = f"dev.{e.part}"
            if key in tg.files:
                q = float(tg[key][k])
                if not math.isnan(q):
                    ach["joint_rad"] = round(q, 4)
                    if e.control.get("level_deg"):
                        ach["level"] = int(round(q / math.radians(e.control["level_deg"])))
        if r.family in ("press", "set"):
            press_steps = [s for s in r.steps if s in step_events and step_events[s]["action"] == "press"]
            ach["presses"] = {s: {"activated": bool(phys.get(s, {}).get("pass"))} if s in phys else {"activated": None} for s in press_steps}
        if r.family == "move":
            obj = r.grounded.get("object", {}).get("entity")
            key = f"prop.{obj}"
            if key in tg.files:
                p = tg[key][k][:3]
                ach["object_pos"] = [round(float(v), 3) for v in p]
                place = r.normalized.get("place")
                if place and place in graph.anchors:
                    ach["distance_to_place_m"] = round(float(np.linalg.norm(p[:2] - np.asarray(graph.anchors[place]["position"])[:2])), 3)
        r.achieved = ach
        r.status = "succeeded" if (r.family != "press" or all(v["activated"] for v in ach.get("presses", {}).values())) else "failed"
    return results


def run_program(path, force=False, until=None, seed=None, grounding="rules", model=None):
    cfg = load_project_config()
    prog = load_program(path)
    if seed is not None:
        prog["seed"] = int(seed)
    s, seq, seq_path, record, prog_dir = expand_and_write(prog, grounding, model)
    if s.grounder is not None:
        g = s.grounder.summary()
        print(f"[semantic] grounding by {g['model']}: {g['phrases']} phrases, {g['api_calls']} API calls"
              + (f", {g['agree_with_rules']}/{g['phrases']} agree with the rules" if g["agree_with_rules"] is not None else ""))
        for d in g["disagreements"]:
            print(f"   disagree {d['phrase']!r}: model {d['llm']['entity'] or d['llm']['candidates']} vs rules {d['rules']['entity'] or d['rules']['candidates']}")
    results, graph = s.results, s.graph
    n_planned = sum(1 for r in results if r.status == "planned" and r.steps)
    print(f"[semantic] {prog['program_id']}: {len(results)} actions, {n_planned} planned, {len(results) - n_planned} rejected, {len(seq['steps'])} steps → {seq_path}")
    for r, fb in zip(results, s.feedback):
        print(f"   {r.status:9s} {r.text}" + ("" if r.status == "planned" else f"  [{fb.get('code')}: {fb.get('message')}]"))
    if n_planned == 0:
        print("[semantic] nothing executable; no run")
        return 1
    code = run_mod.run_main(str(seq_path), seed=seq["seed"], force=force, until=until)
    run_dir = outputs_dir(cfg) / "runs" / f"{seq['sequence_id']}_seed{seq['seed']}"
    if (run_dir / "targets.npz").exists():
        write_record(finalize_record(s, record, run_dir, seq), prog_dir, run_dir)
        for r in results:
            if r.achieved:
                print(f"   achieved {r.family:8s} {r.achieved}")
    return code


def run_commands(scene, program_id, commands, seed=37, goal=None, run=False, force=False, until=None, grounding="rules", model=None):
    """Commands a shell or a user model produced become a program under outputs/semantic/<id>/program.yaml; expand it, or run it."""
    cfg = load_project_config()
    prog = {"program_id": program_id, "scene": scene, "seed": int(seed), "actions": list(commands)}
    if goal:
        prog["goal"] = goal
    prog_dir = outputs_dir(cfg) / "semantic" / program_id
    prog_dir.mkdir(parents=True, exist_ok=True)
    path = prog_dir / "program.yaml"
    path.write_text(f"# Program {program_id}: commands issued through `semantic shell` on scene {scene} (ACTION_SPACE.md Sec. 9).\n"
                    + yaml.safe_dump(prog, sort_keys=False, allow_unicode=True))
    if run:
        return run_program(path, force=force, until=until, grounding=grounding, model=model)
    s, seq, seq_path, record, _ = expand_and_write(prog, grounding, model)
    print(f"[semantic] {program_id}: {len(s.results)} commands, {len(seq['steps'])} steps → {seq_path} (not run)")
    return 0


def ground_eval(model=None, programs=None, client=None, out_dir=None, results_dir=None, date=None, cache_dir=None):
    """Replay programs with grounding="both" (the model resolves every reference, the rules run alongside; CPU only, no
    bake) and write, per program, outputs/semantic/<id>/grounding_<model>.json (every call: command, phrase, the exact
    prompt, the raw answer, both resolutions, agree), outputs/semantic/grounding_eval/<model>.json (the totals) and the
    table results/human_device_simulation/grounding_<model>_<date>.md. `programs`: ids or paths (default: all of
    config/programs). `client`: a ready client instead of GeminiClient(model) (tests)."""
    import datetime
    import time
    from device_video.paths import CONFIG_DIR, REPO_ROOT
    cfg = load_project_config()
    out_dir = Path(out_dir) if out_dir else outputs_dir(cfg) / "semantic"
    results_dir = Path(results_dir) if results_dir else REPO_ROOT / "results" / "human_device_simulation"
    date = date or datetime.date.today().isoformat()
    paths = ([Path(p) if Path(p).exists() else CONFIG_DIR / "programs" / f"{p}.yaml" for p in programs] if programs
             else sorted((CONFIG_DIR / "programs").glob("*.yaml")))
    if not paths:
        raise FileNotFoundError(f"no programs under {CONFIG_DIR / 'programs'}")
    rows, name, t0 = [], None, time.time()
    tot = {"programs": 0, "phrases": 0, "agree": 0, "api_calls": 0, "commands": 0, "same_status_as_rules": 0}
    for path in paths:
        prog = load_program(path)
        ref = session_for(prog, "rules")                                   # the deterministic reference, same program
        s = session_for(prog, "both", model, client=client, cache_dir=cache_dir)
        name = s.grounder.model
        g = s.grounder.summary()
        pairs = list(zip(ref.results, s.results))
        row = {"program": prog["program_id"], "scene": prog["scene"], "device": s.graph.device_id, "goal": prog.get("goal"),
               "phrases": g["phrases"], "agree": g["agree_with_rules"], "api_calls": g["api_calls"], "commands": len(s.results),
               "same_status_as_rules": sum(1 for a, b in pairs if a.status == b.status),
               "disagreements": [{k: d[k] for k in ("command", "phrase", "kinds", "llm", "rules")} for d in g["disagreements"]],
               "status_diffs": [{"command": a.text, "rules": a.status, "llm": b.status, "llm_feedback": s.feedback[i].get("message")}
                                for i, (a, b) in enumerate(pairs) if a.status != b.status]}
        pdir = out_dir / prog["program_id"]
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / f"grounding_{name}.json").write_text(json.dumps({"model": name, **row, "log": s.grounder.log}, indent=1))
        rows.append(row)
        tot["programs"] += 1
        for k in ("phrases", "agree", "api_calls", "commands", "same_status_as_rules"):
            tot[k] += row[k]
        print(f"[ground-eval] {row['program']:28s} phrases {row['phrases']:3d} agree {row['agree']:3d} calls {row['api_calls']:3d} | "
              f"commands {row['commands']:2d} same status {row['same_status_as_rules']:2d} | {time.time() - t0:5.0f} s", flush=True)
        for d in row["disagreements"]:
            print(f"    ≠ {d['phrase']!r} in {d['command']!r}: {name} {d['llm']['entity'] or d['llm']['candidates']} [{d['llm']['reason']}]"
                  f"  rules {d['rules']['entity'] or d['rules']['candidates']} [{d['rules']['reason']}]", flush=True)
        for d in row["status_diffs"]:
            print(f"    status {d['command']!r}: rules {d['rules']} vs {name} {d['llm']} ({d['llm_feedback']})", flush=True)
    report = {"model": name, "date": date, "programs": rows, "totals": tot, "seconds": round(time.time() - t0, 1)}
    rep = out_dir / "grounding_eval" / f"{name}.json"
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text(json.dumps(report, indent=1))
    results_dir.mkdir(parents=True, exist_ok=True)
    md = results_dir / f"grounding_{name}_{date}.md"
    md.write_text(ground_eval_markdown(report))
    print(f"[ground-eval] {tot} in {report['seconds']} s → {rep} and {md}")
    return report


def ground_eval_markdown(report):
    """The results table of a ground_eval report (one row per program, totals, the disagreements)."""
    t = report["totals"]
    lines = [f"# LLM grounding vs the rule-based grounder ({report['date']})", "",
             f"Model: `{report['model']}` (JSON mode, temperature 0), prompt = `device_video/semantic/llm_grounding.PROMPT`. Every program listed",
             "below replayed with `grounding=\"both\"`: the model resolves each referring expression; the deterministic `grounding.Grounder` runs",
             "alongside on the same state. No bake, no render: this measures reference resolution only. Per program, every call (command,",
             "phrase, exact prompt, raw answer, both resolutions) is in `outputs/human_device_simulation/semantic/<program>/grounding_<model>.json`.", "",
             "| Program | Scene | Phrases | Agree with rules | API calls | Commands | Same status as rules |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in report["programs"]:
        lines.append(f"| {r['program']} | {r['scene']} | {r['phrases']} | {r['agree']} | {r['api_calls']} | {r['commands']} | {r['same_status_as_rules']} |")
    lines += [f"| **Total ({t['programs']} programs)** | | **{t['phrases']}** | **{t['agree']}** | **{t['api_calls']}** | **{t['commands']}** | **{t['same_status_as_rules']}** |", ""]
    pct = 100.0 * t["agree"] / t["phrases"] if t["phrases"] else 0.0
    lines.append(f"Agreement {t['agree']}/{t['phrases']} = {pct:.1f} %; commands ending in the same status (planned / rejected) under both grounders: "
                 f"{t['same_status_as_rules']}/{t['commands']}. {t['api_calls']} API calls for {t['phrases']} phrases (identical prompts are served from the cache), "
                 f"{report['seconds']} s wall clock." + (" Every answer came from the cache written by an earlier run of this command." if t["api_calls"] == 0 else ""))
    dis = [(r["program"], d) for r in report["programs"] for d in r["disagreements"]]
    lines += ["", "Disagreements:" if dis else "No disagreements."]
    for prog, d in dis:
        kinds = ", ".join(d["kinds"]) if d["kinds"] else "any"
        lines.append(f"- `{d['phrase']}` in `{d['command']}` ({prog}; kinds {kinds}): {report['model']} → `{d['llm']['entity'] or d['llm']['candidates']}` "
                     f"({d['llm']['reason']}); rules → `{d['rules']['entity'] or d['rules']['candidates']}` ({d['rules']['reason'] or 'ok'})")
    diffs = [(r["program"], d) for r in report["programs"] for d in r["status_diffs"]]
    if diffs:
        lines += ["", "Commands whose status differs:"]
        for prog, d in diffs:
            lines.append(f"- `{d['command']}` ({prog}): rules {d['rules']}, {report['model']} {d['llm']} ({d['llm_feedback']})")
    return "\n".join(lines) + "\n"


def _json_default(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    raise TypeError(f"not JSON serializable: {type(o)}")
