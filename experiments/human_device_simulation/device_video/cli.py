import argparse
import sys
from pathlib import Path

NOT_YET = {"validate": "M3", "package": "M6", "serve": "M6", "all": "M3"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="device_video",
                                description="Human–device simulation video pipeline")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="inspect the execution environment and write a JSON report")
    d.add_argument("--out", required=True)

    sub.add_parser("env", help="print `export K=V` lines for config tools.blender_env (eval in shell before Blender)")

    pf = sub.add_parser("preflight", help="Stage A toolchain tests")
    pfs = pf.add_subparsers(dest="stage", required=True)
    pp = pfs.add_parser("physics")
    pp.add_argument("--out-dir", required=True)
    pv = pfs.add_parser("video")
    pv.add_argument("--frames-dir", required=True)
    pv.add_argument("--out", required=True)
    pv.add_argument("--fps", type=int, default=30)
    pr = pfs.add_parser("report")
    pr.add_argument("--preflight-dir", required=True)
    pr.add_argument("--out", required=True)

    a = sub.add_parser("assets", help="asset registry audit and device descriptions")
    asub = a.add_subparsers(dest="action", required=True)
    aa = asub.add_parser("audit")
    aa.add_argument("--out", default=None)
    ad = asub.add_parser("describe", help="MJCF → JSON description with world poses (for blender/build_device.py)")
    ad.add_argument("--mjcf", required=True)
    ad.add_argument("--out", required=True)

    b = sub.add_parser("build", help="assemble the production scene for a device (Blender subprocess)")
    b.add_argument("--scene", required=True, help="scene name under config/scenes (microwave|printer) or a YAML path")
    b.add_argument("--out-dir", default=None)
    b.add_argument("--still", action="store_true", help="also render one small still per camera (Cycles CPU)")

    r = sub.add_parser("run", help="produce one authoritative run: compile → bake targets → proxies → physics → bake → records")
    r.add_argument("--sequence", required=True, help="a sequence YAML path, or a name under config/sequences_legacy (hand-authored step lists; published tasks are programs: see `semantic run`)")
    r.add_argument("--seed", type=int, default=None)
    r.add_argument("--force", action="store_true", help="rebuild even if the run dir came from different inputs")
    r.add_argument("--until", choices=["compile", "bake_targets", "proxies", "physics"], default=None)

    sm = sub.add_parser("semantic", help="semantic action layer: run a program of action sentences, or ground a phrase")
    sms = sm.add_subparsers(dest="action", required=True)
    smr = sms.add_parser("run", help="ground + expand a program (config/programs/<id>.yaml or a path) and run it through the pipeline")
    smr.add_argument("--program", required=True)
    smr.add_argument("--seed", type=int, default=None)
    smr.add_argument("--force", action="store_true")
    smr.add_argument("--until", choices=["compile", "bake_targets", "proxies", "physics"], default=None)
    smr.add_argument("--grounding", choices=["rules", "llm", "both"], default="rules", help="who resolves references: the rules, a Gemini model, or both (model decides, rules logged)")
    smr.add_argument("--model", default=None, help="Gemini model id for --grounding llm/both")
    smge = sms.add_parser("ground-eval", help="replay programs with --grounding both (CPU only, no bake): grounding_<model>.json per program, "
                                               "the totals under outputs/semantic/grounding_eval/, a results table")
    smge.add_argument("--model", required=True, help="Gemini model id")
    smge.add_argument("--programs", nargs="*", default=None, help="program ids or paths (default: every config/programs/*.yaml)")
    smge.add_argument("--date", default=None, help="date in the results file name (default: today)")
    smpg = sms.add_parser("progress", help="replay programs on the CPU and rewrite semantic.json with the scene graph and the sub-goal progress "
                                          "record (no bake, no render); a run whose steps changed is refused by name")
    smpg.add_argument("--program", action="append", default=None, help="program id or path (repeatable)")
    smpg.add_argument("--all", action="store_true", help="every config/programs/*.yaml; writes results/human_device_simulation/tables/task_progress.md")
    smg = sms.add_parser("ground", help="resolve a referring expression on a scene")
    smg.add_argument("--scene", required=True)
    smg.add_argument("--phrase", required=True, action="append")
    smsp = sms.add_parser("space", help="print the model-facing action space of a scene; writes outputs/semantic/action_space/<device>.{md,json}")
    smsp.add_argument("--scene", required=True)
    smsp.add_argument("--json", action="store_true", help="print the JSON record instead of the text block")
    smsp.add_argument("--goal", default=None, help="the task sentence to print under TASK REQUIREMENTS")
    smsp.add_argument("--prompt", action="store_true", help="print the whole user-model prompt (IVG App. J.5 sections 1–4) instead of the block")
    sms.add_parser("sweeps", help="write config/programs/sweep_<set>_<k>.yaml from config/sweeps.yaml (parameter sweeps) and print the program ids")
    sms.add_parser("clips", help="write config/programs/prim_<primitive>.yaml from config/primitive_clips.yaml (one clip per primitive) and print the program ids")
    smsh = sms.add_parser("shell", help="issue commands one per line (stdin, or --commands FILE): feedback + state line after each; "
                                        "writes outputs/semantic/<program-id>/{program.yaml,sequence.yaml,semantic.json}")
    smsh.add_argument("--scene", required=True)
    smsh.add_argument("--program-id", default=None, help="default shell_<scene>")
    smsh.add_argument("--seed", type=int, default=37)
    smsh.add_argument("--commands", default=None, help="a file with one command per line (default: stdin)")
    smsh.add_argument("--run", action="store_true", help="after the last command, run the pipeline on the program (compile → bake → records)")
    smsh.add_argument("--force", action="store_true")
    smsh.add_argument("--grounding", choices=["rules", "llm", "both"], default="rules")
    smsh.add_argument("--model", default=None, help="Gemini model id for --grounding llm/both")

    rd = sub.add_parser("render", help="render a baked run's cameras (local Blender or print the sbatch command) and encode MP4s")
    rd.add_argument("--run", required=True, help="run id, e.g. microwave_press_seed37")
    rd.add_argument("--profile", default="preview", help="preview|final or a profile YAML path")
    rd.add_argument("--views", default="all", help="all or a comma list of external,ego,detail")
    rd.add_argument("--local", action="store_true", help="render in this process (needs a GPU node for GPU device)")
    rd.add_argument("--device", default="GPU", choices=["GPU", "CPU"])
    rd.add_argument("--resume", action="store_true", help="skip frames whose PNG already exists")
    rd.add_argument("--max-frames", type=int, default=None, help="render only the first K frames (preview check)")
    rd.add_argument("--encode-only", action="store_true", help="encode and verify MP4s from existing frames")
    rd.add_argument("--no-encode", action="store_true", help="render frames only (used by the SLURM array job)")
    rd.add_argument("--allow-software-gl", action="store_true")

    s = sub.add_parser("site", help="static gallery build/check")
    ss = s.add_subparsers(dest="action", required=True)
    sc = ss.add_parser("check")
    sc.add_argument("--site-dir", required=True)
    sb = ss.add_parser("build", help="build the static gallery from rendered runs")
    sb.add_argument("--runs", required=True, help="comma list of run ids under outputs/.../runs")
    sb.add_argument("--profile", default="preview")
    sb.add_argument("--out", default=None, help="site directory (default outputs/.../site)")
    sb.add_argument("--force-stills", action="store_true", help="re-render the catalogue stills (Blender) instead of using the cache")

    for name, milestone in NOT_YET.items():
        sub.add_parser(name, help=f"not implemented yet (scheduled for {milestone})")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in NOT_YET:
        print(f"{args.command}: not implemented yet (scheduled for {NOT_YET[args.command]})", file=sys.stderr)
        return 2
    if args.command == "site" and args.action == "build":
        from device_video.site import build_main
        return build_main(args.runs, args.out, args.profile, force_stills=args.force_stills)
    if args.command == "doctor":
        from device_video.doctor import main as doctor_main
        return doctor_main(args.out)
    if args.command == "env":
        from device_video.paths import blender_env, load_project_config
        for k, v in blender_env(load_project_config()).items():
            print(f"export {k}={v}")
        return 0
    if args.command == "preflight":
        from device_video import preflight
        if args.stage == "physics":
            return preflight.physics_main(args.out_dir)
        if args.stage == "video":
            return preflight.video_main(args.frames_dir, args.out, args.fps)
        if args.stage == "report":
            return preflight.report_main(args.preflight_dir, args.out)
    if args.command == "build":
        from device_video.build import build_main
        return build_main(args.scene, args.out_dir, args.still)
    if args.command == "run":
        from device_video.run import run_main
        return run_main(args.sequence, args.seed, args.force, args.until)
    if args.command == "semantic":
        if args.action == "run":
            from device_video.semantic.program import run_program
            from device_video.paths import CONFIG_DIR
            path = args.program if Path(args.program).exists() else CONFIG_DIR / "programs" / f"{args.program}.yaml"
            return run_program(path, force=args.force, until=args.until, seed=args.seed, grounding=args.grounding, model=args.model)
        if args.action == "progress":
            from device_video.semantic.program import progress_all
            if not args.all and not args.program:
                parser.error("semantic progress: give --program ID (repeatable) or --all")
            return progress_all(args.program)
        if args.action == "ground-eval":
            from device_video.semantic.program import ground_eval
            ground_eval(args.model, programs=args.programs, date=args.date)
            return 0
        if args.action == "space":
            from device_video.semantic.session import Session
            from device_video.semantic.action_space import write_space
            from device_video.paths import load_project_config, outputs_dir
            s = Session(args.scene)
            md, js = write_space(s.space, outputs_dir(load_project_config()) / "semantic" / "action_space")
            print(js.read_text() if args.json else (s.prompt(args.goal) if args.prompt else s.vocabulary(args.goal)), end="")
            print(f"[semantic] action space → {md} and {js}", file=sys.stderr)
            return 0
        if args.action == "sweeps":
            from device_video.sweeps import load_sweeps, write_programs
            paths = write_programs(load_sweeps())
            print(" ".join(p.stem for p in paths))
            return 0
        if args.action == "clips":
            from device_video.primitive_clips import load_clips, write_programs
            paths = write_programs(load_clips())
            print(" ".join(p.stem for p in paths))
            return 0
        if args.action == "shell":
            import json
            from device_video.semantic.session import Session
            from device_video.semantic.program import run_commands
            from device_video.semantic.program import grounding_cache_dir
            s = Session(args.scene, args.seed, grounding=args.grounding, model=args.model, cache_dir=grounding_cache_dir())
            interactive = args.commands is None and sys.stdin.isatty()
            if interactive:
                print(s.vocabulary())
                print("STATE", s.state_text())
                print("one command per line; 'done' to finish")
            src = open(args.commands) if args.commands else sys.stdin
            for line in src:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.lower() in ("done", "quit", "exit"):
                    break
                print(json.dumps(s.step(line), ensure_ascii=False))
                print("STATE", s.state_text())
            if args.commands:
                src.close()
            return run_commands(args.scene, args.program_id or f"shell_{args.scene}", s.commands, seed=args.seed, run=args.run, force=args.force,
                                grounding=args.grounding, model=args.model)
        from device_video.semantic.vocab import SceneGraph
        from device_video.semantic.grounding import Grounder
        from device_video.semantic.state import State
        from device_video.semantic.device_logic import make_logic
        g = SceneGraph(args.scene); st = State.initial(g, make_logic(g.dev)); G = Grounder(g)
        for ph in args.phrase:
            r = G.ground(ph, st)
            print(f"{ph!r} -> " + (f"OK {r.entity.id}" if r.ok else f"{r.reason} {[c.id for c in r.candidates]}"))
        return 0
    if args.command == "render":
        from device_video.render import render_main
        return render_main(args.run, args.profile, args.views, local=args.local, resume=args.resume, max_frames=args.max_frames,
                           encode_only=args.encode_only, device=args.device, allow_software_gl=args.allow_software_gl,
                           no_encode=args.no_encode)
    if args.command == "assets":
        if args.action == "audit":
            from device_video.assets import audit_main
            return audit_main(args.out)
        if args.action == "describe":
            from device_video.devices import describe_main
            return describe_main(args.mjcf, args.out)
    if args.command == "site" and args.action == "check":
        from device_video.site import check_main
        return check_main(args.site_dir)
    raise AssertionError(f"unhandled command {args!r}")
