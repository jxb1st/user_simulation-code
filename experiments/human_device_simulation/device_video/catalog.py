"""Catalogue section of the gallery: what the simulation contains (assets, movable parts, action primitives, grips,
sequences) shown as pictures, diagrams and timelines generated from the configs and the recorded runs.

Stills are rendered with blender/catalog_stills.py (cached under <site>/catalog/stills; --force re-renders); action
examples and keyframes are frames of the recorded runs; timelines come from events.jsonl (recorded runs) or from the
sequence schedule (sequences without a run)."""
import html
import json
import math
from pathlib import Path

import yaml

from device_video.paths import EXPERIMENT_DIR, load_project_config, resolve
from device_video.subproc import run_logged

CONFIG = EXPERIMENT_DIR / "config"

PART_COLORS = ["#4fc3a1", "#f2784b", "#f2c14e", "#6ea8f5", "#b98cf0", "#f08cc8", "#8bd17c", "#f5e663"]
ACTION_COLORS = {"idle": "#55605c", "look_at": "#9aa7a2", "reach": "#6ea8f5", "pregrasp": "#4d7fd1", "press": "#f2784b",
                 "release": "#89c4ff", "retreat": "#3f5a8a", "pull": "#4fc3a1", "push": "#2fa184", "rotate": "#b98cf0",
                 "pick_place": "#f2c14e", "attach": "#777"}
MECH_COLORS = {"kinematic": "#9aa7a2", "assisted_grasp": "#6ea8f5", "contact_dynamics": "#f2784b", "device_motor": "#b98cf0",
               "illustrative_effect": "#f5e663"}
ACTION_WORDS = {"idle": "stand still / wait", "look_at": "look at", "reach": "reach", "pregrasp": "align on", "press": "press", "release": "release",
                "retreat": "hand back", "pull": "open (pull)", "push": "close (push)", "rotate": "turn", "pick_place": "move", "attach": "attach"}
LABEL_VERBS = {**ACTION_WORDS, "idle": "stand still", "pull": "open", "push": "close"}          # the verb a bar or phase label starts with
MECH_WORDS = {"kinematic": "kinematic", "assisted_grasp": "assisted grasp", "contact_dynamics": "contact-tested press", "device_motor": "device motor",
              "illustrative_effect": "effect", "effect": "effect"}
EFFECT_WORDS = {"interior_light": "light"}
MEASURED_WORDS = {"contact_start": "finger touches the key", "contact_end": "finger leaves the key", "button_activated": "key activated",
                  "button_released": "key released"}
_GRAPHS = {}


def _graph_for(seq):
    """The scene graph of a sequence's scene, for naming things on the page; built once per scene."""
    scene = seq["scene"]
    if scene not in _GRAPHS:
        from device_video.semantic.vocab import SceneGraph
        _GRAPHS[scene] = SceneGraph(scene)
    return _GRAPHS[scene]


def _say(graph, ident):
    """An entity id or anchor in words: "the bowl", "Microwave", "the microwave door"; a place as a move names it."""
    from device_video.semantic.action_space import name_map, place_phrase
    if not hasattr(graph, "_page_names"):
        graph._page_names = name_map(graph)
    ident = str(ident)
    e = graph.by_id.get(ident)
    if ident.startswith("prop_home.") or (e is not None and e.kind == "region"):
        return place_phrase(graph, ident)
    return graph._page_names.get(ident, ident.replace("_", " "))


def step_words(step, seq_step, graph):
    """A step in words: "open the microwave door", "move the bowl → inside the microwave", "press Microwave", "wait · display, light, turntable"."""
    act = step["action"]
    if act == "idle":
        fx = seq_step.get("effects")
        return "wait · " + ", ".join(EFFECT_WORDS.get(f, f.replace("_", " ")) for f in fx) if fx else "stand still"
    if act == "pick_place":
        return f"move {_say(graph, seq_step.get('prop', ''))} → {_say(graph, seq_step.get('place', ''))}"
    obj = _object_of(step)
    return f"{LABEL_VERBS.get(act, act)} {_say(graph, obj) if obj else ''}".strip()


def _legend_html():
    """The timeline key: the step colours in words, the two outlines, the device-lane marks."""
    keys = "".join(f'<span class="key"><i style="background:{c}"></i>{_e(ACTION_WORDS[a])}</span>' for a, c in ACTION_COLORS.items() if a != "attach")
    keys += ('<span class="key"><i style="background:#161c1a;border:2px solid #f2784b"></i>contact-tested press</span>'
             '<span class="key"><i style="background:#161c1a;border:1px dashed #dfe7e3"></i>assisted grasp</span>'
             '<span class="key"><i style="background:#b98cf0"></i>device motor (turntable)</span><span class="key"><i style="background:#f5e663"></i>effect (light, display)</span>'
             '<span class="key">◆ key activated · ▲ ▼ finger contact starts / ends (measured in MuJoCo)</span>')
    return (f'<div class="tlkey">{keys}</div><p class="small tllanes">lanes · gaze: where the head looks · left / right hand: that hand\'s steps · '
            'body: standing still · device: its own motion and the measured key contacts</p>')
STILL_SIZE = (900, 675)                      # device stills; the marker overlay uses a viewBox of 100 x VB_H
VB_H = 100 * STILL_SIZE[1] / STILL_SIZE[0]
JOINT_GLYPH = {"hinge": "↻ hinge", "slide": "↔ slide", None: "· fixed"}
# action primitive → (one-line meaning, example (run id prefix, step id, camera))
ACTIONS = {   # primitive → (gloss, (task program, generated step id, camera) of the example frame)
    "idle": ("stand still; device effects may play", ("microwave_use", "a25_wait", "external")),
    "look_at": ("turn head and gaze to a target (runs alongside hand steps)", ("microwave_use", "a16_look_timer_knob", "ego")),
    "reach": ("move the hand to a stand-off in front of the anchor", ("microwave_use", "a03_reach_door", "external")),
    "pregrasp": ("close in and align the grip on the anchor", ("printer_use", "a04_align_paper_tray", "detail")),
    "press": ("push the fingertip along the normal; the key answers in MuJoCo", ("printer_use", "a20_press_ok_button", "detail")),
    "release": ("back off from the anchor", ("printer_use", "a21_release_ok_button", "detail")),
    "retreat": ("return the hand to the side", ("microwave_use", "a24_left_back", "external")),
    "pull": ("hand attached to a part: drive its joint (open / out)", ("microwave_use", "a05_pull_door", "external")),
    "push": ("hand attached to a part: drive its joint (close / in)", ("printer_use", "a14_push_paper_tray", "external")),
    "rotate": ("hand attached to a part: turn its hinge", ("microwave_use", "a18_turn_timer_knob", "ego")),
    "pick_place": ("grasp a prop, lift, carry, set down on an anchor", ("microwave_use", "a09_move_bowl", "external")),
}
ASSET_ORIGIN = {  # asset id → (label, badge class)
    "human": ("MakeHuman CC0 meshes, assembled with MPFB 2", "dl"),
    "microwave": ("NVIDIA PhysicalAI MJCF via RoboCasa · CC BY 4.0", "dl"),
    "printer": ("procedural, this project (no manufacturer model)", "proc"),
    "bowl": ("procedural, this project", "proc"), "mug": ("procedural, this project", "proc"),
    "paper_stack_desk": ("procedural, this project", "proc"),
}


DEVICE_ORDER = ("microwave_v2", "coffee_machine", "induction_range", "microwave", "printer")   # page order: the procedural devices first
VIEW_LABELS = {"external": "external camera", "ego": "first-person camera", "detail": "hand close-up camera", "front": "front close-up camera"}   # a scene's labels: view_labels()
COVERAGE_JSON = {"coffee_machine": "coffee_coverage.json"}     # device with a task corpus → its coverage under outputs/semantic (tools/coffee_coverage.py --json)
_SCENE_CFGS = {}
DEVICE_LABELS = {"microwave_v2": "Microwave v2", "coffee_machine": "Coffee machine", "induction_range": "Induction range",
                 "microwave": "Microwave (RoboCasa)", "printer": "Printer"}


def _label(dev_id):
    return DEVICE_LABELS.get(dev_id, dev_id.replace("_", " "))


def view_labels(scene_cfg):
    """Caption words per camera of a scene: the detail camera is the effect close-up when it frames the subject of the step
    (plan 1: `cameras.detail.mode: subject`), the hand close-up otherwise."""
    detail = scene_cfg["cameras"].get("detail")
    labels = {v: VIEW_LABELS[v] for v in ("external", "ego", "detail")}
    if isinstance(detail, dict) and detail.get("mode") == "subject":
        labels["detail"] = "effect close-up camera"
    for v in scene_cfg["cameras"]:                                        # a scene's extra fixed cameras (the coffee scene's `front`, 2026-12-02)
        if v not in labels:
            labels[v] = VIEW_LABELS.get(v, f"{v} camera")
    return labels


def _scene_cfg(scene):
    """config/scenes/<scene>.yaml, read once per scene."""
    if scene not in _SCENE_CFGS:
        _SCENE_CFGS[scene] = _yaml(CONFIG / "scenes" / f"{scene}.yaml")
    return _SCENE_CFGS[scene]


def _coverage_doc(dev_id, corpus):
    """The device's corpus coverage (rows and family matrix, written by `tools/coffee_coverage.py --json` from the CPU replays), checked
    against the corpus programs of config/programs: every task once, the same R / C mark, the same sentence count. corpus = {program id: program}."""
    from device_video.paths import outputs_dir
    if dev_id not in COVERAGE_JSON:
        raise NotImplementedError(f"{dev_id}: its programs carry a `corpus:` block but no coverage json is known for it (catalog.COVERAGE_JSON)")
    p = outputs_dir(load_project_config()) / "semantic" / COVERAGE_JSON[dev_id]
    if not p.exists():
        raise FileNotFoundError(f"{p} missing: run `python tools/coffee_coverage.py --json`")
    doc = json.loads(p.read_text())
    want = {pid: ("R" if prog["corpus"]["rendered"] else "C", len(prog["actions"])) for pid, prog in corpus.items()}
    got = {r["program_id"]: (r["rendered"], r["n_actions"]) for r in doc["rows"]}
    if doc["device"] != dev_id or got != want:
        raise ValueError(f"{p} does not match the corpus programs of {dev_id} (differ: {sorted(set(want.items()) ^ set(got.items()))}); "
                         f"re-run `python tools/coffee_coverage.py --json`")
    return doc


def _row_ok(r):
    return r["accepted"] == r["n_actions"] and r["subgoals_ok"] == r["n_subgoals"]


def _is_sweep(pid):
    """A generalization sweep (action-families page), an action-space coverage program (action-space page) or a check-frame program
    (check_*, plan 2 Task 4: baked only to render single check frames, never published): not a device task."""
    from device_video.primitive_clips import PREFIX as CLIP_PREFIX
    from device_video.sweeps import PREFIX as SWEEP_PREFIX
    return any(pid.startswith(prefix) for prefix, _, _ in SEMANTIC_GROUPS) or pid.startswith(("space_", "check_")) or pid.startswith((SWEEP_PREFIX, CLIP_PREFIX))


def _program_sequence(pid, prog, run_dir):
    """The executed sequence of a task program: the run's own copy, else the last expansion, else a fresh expansion (schedule only)."""
    from device_video.paths import outputs_dir
    for cand in ([Path(run_dir) / "sequence.yaml"] if run_dir else []) + [outputs_dir(load_project_config()) / "semantic" / pid / "sequence.yaml"]:
        if cand.exists():
            return _yaml(cand)
    from device_video.semantic.program import expand_program
    return expand_program(prog)[0]


def _semantic_record(pid, run_dir):
    from device_video.paths import outputs_dir
    for cand in ([Path(run_dir) / "semantic.json"] if run_dir else []) + [outputs_dir(load_project_config()) / "semantic" / pid / "semantic.json"]:
        if cand.exists():
            return json.loads(cand.read_text())
    return {"actions": []}


def _grounded_target(a):
    return next((v.get("entity") for k, v in a.get("grounded", {}).items() if v.get("entity")), None)


def _normalized_text(a):
    return ", ".join(f"{k} {v}" for k, v in a.get("normalized", {}).items() if k != "presses" and not isinstance(v, dict))


def _achieved_text(a):
    ach = a.get("achieved", {})
    txt = ", ".join(f"{k} {v}" for k, v in ach.items() if k not in ("t_end_s", "presses", "object_pos"))
    if ach.get("presses"):
        n_ok = sum(1 for p in ach["presses"].values() if p.get("activated"))
        txt = (txt + "; " if txt else "") + f"{n_ok}/{len(ach['presses'])} presses activated"
    return txt


def _subgoal_marks(progress):
    """command index → the words of the sub-goals that command satisfied (the page's ◆): a milestone's first true, a terminal
    condition's holds-from; nothing for index 0 (held before the first command)."""
    marks = {}
    for sg in (progress or {}).get("subgoals", []):
        m = sg["first_true"] if sg["when"] == "once" else sg["holds_from"]
        if sg["satisfied"] and m and m["command"] >= 1:
            marks.setdefault(m["command"], []).append(sg["words"])
    return marks


def _marks_html(words):
    return "".join(f'<span class="sgmark" title="sub-goal: {_e(w)}">◆</span>' for w in words)


def _action_table(sem):
    """One row per action sentence of a program: the sentence (◆ = it satisfied a sub-goal); a refused sentence is muted and carries the
    reason. A sentence with its run times is a `.tl-bar` (data-seek / data-end): the page script highlights it while the videos play
    through it and seeks the videos when it is clicked. The status / family / grounded target / normalized / achieved columns were dropped
    on 2026-10-28 (user: leaner task blocks)."""
    marks = _subgoal_marks(sem.get("progress"))
    rows = []
    for i, a in enumerate(sem["actions"], 1):
        cls = {"succeeded": "ok", "planned": "ok", "rejected": "rej", "failed": "rej"}.get(a.get("status"), "")
        fb = a.get("feedback", "")
        why = f' <span class="small fb">— {_e(fb)}</span>' if cls == "rej" and fb else ""
        timed = a.get("t_start") is not None and a.get("t_end") is not None
        attrs = f' class="{cls} tl-bar" data-seek="{a["t_start"]:.2f}" data-end="{a["t_end"]:.2f}"' if timed else f' class="{cls}"'
        rows.append(f'<tr{attrs}><td>{_e(a["text"])}{_marks_html(marks.get(i, []))}{why}</td></tr>')
    if not rows:
        return ""
    return f'<div class="actwrap"><table class="acttable"><tbody>{"".join(rows)}</tbody></table></div>'


def _seq_goal(path):
    """(short, full) description of a task from the sequence file's leading comment block: the full paragraph, and its
    goal clause (text before the first colon, without a "Task A —" prefix) for the page."""
    import re
    lines = []
    for l in Path(path).read_text().splitlines():
        if not l.startswith("#"):
            break
        lines.append(l.lstrip("#").strip())
    full = " ".join(lines)
    short = re.sub(r"^(Task|Demonstration)\s+\S+\s+[—-]\s+", "", full).split(":")[0].strip()
    return short, full


def _origin(dev_id, dev):
    """(label, badge class) of a device asset: the registry entry, else 'procedural' / the source asset id."""
    return ASSET_ORIGIN.get(dev_id) or (("procedural, this project", "proc") if str(dev["source_asset"]).startswith("procedural")
                                        else (str(dev["source_asset"]), "dl"))


def _yaml(p):
    with open(p) as f:
        return yaml.safe_load(f)


def _e(x):
    return html.escape(str(x))


# ---------------------------------------------------------------- stills (Blender)

def _device_jobs(dev_id, dev, stills_dir):
    """Two stills per device: textured, and a schematic with every movable part coloured and labelled."""
    pose, colors, label_objects, legend = {}, {}, {}, []
    cat = dev.get("catalog", {})                           # optional per-device block: open_pose {part: value}, view_dir
    open_pose = cat.get("open_pose", {"door": -1.05, "paper_tray": 0.2})        # show the device open so the moving parts are visible
    view = cat.get("view_dir", {"microwave": [1.0, -1.3, 0.7], "printer": [0.9, -1.3, 0.8]}.get(dev_id, [-1.0, -1.4, 0.75]))
    k = 0
    for name, part in dev["parts"].items():
        if part.get("joint_name") is None and name not in ("paper_stack", "output_sheet"):
            continue
        color = PART_COLORS[k % len(PART_COLORS)]; k += 1
        hidden_effect = part.get("mechanism_default") == "illustrative_effect"      # e.g. the printed sheet: not shown at rest
        rgb = tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        if not hidden_effect:
            for o in part["blender_objects"]:
                colors[o] = [*rgb, 0.55 if "Clear" in o else 1.0]
            label_objects[name] = part["blender_objects"][0]
        if part.get("joint_name") and name in open_pose:
            pose[part["pivot_object"]] = {"joint_type": part["joint_type"], "value": open_pose[name]}
        rng = part.get("joint_range_rad") or part.get("joint_range_m")
        unit = "rad" if "joint_range_rad" in part else "m"
        mechs = [part["mechanism_default"]] if part.get("mechanism_default") else \
            [f"{k[len('mechanism_'):].replace('_', ' ')}: {v}" for k, v in part.items() if k.startswith("mechanism_")]
        legend.append({"part": name, "color": None if hidden_effect else color, "joint": part.get("joint_type"), "range": rng, "unit": unit,
                       "mechanisms": mechs, "physics": bool(part.get("physics")),
                       "note": "rides with the tray" if part.get("parent_part") else ("free spin" if part.get("joint_type") == "hinge" and not rng
                                                                                      else ("appears during the print effect" if hidden_effect else ""))})
    for name, fx in dev.get("illustrative_effects", {}).items():
        objs = fx.get("blender_objects") or []
        color = PART_COLORS[k % len(PART_COLORS)]; k += 1
        if objs:
            rgb = tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
            for o in objs:
                colors[o] = [*rgb, 1.0]
            label_objects[name] = objs[0]
        legend.append({"part": name, "color": color if objs else None, "joint": None, "range": None, "unit": "",
                       "mechanisms": ["illustrative_effect"], "physics": False, "effect": True, "note": ""})
    jobs = [{"id": f"{dev_id}_parts", "out_png": str(stills_dir / f"{dev_id}_parts.png"), "size": list(STILL_SIZE), "color_type": "OBJECT",
             "pose": pose, "colors": colors, "label_objects": label_objects, "view_dir": cat.get("parts_view_dir", view)},
            {"id": dev_id, "out_png": str(stills_dir / f"{dev_id}.png"), "size": list(STILL_SIZE), "color_type": "TEXTURE", "pose": pose, "view_dir": view}]
    for v in cat.get("views", []):                          # extra close-ups: {id, view_dir, open: bool, include: [prefixes], size, pad, caption}
        job = {"id": f"{dev_id}_{v['id']}", "out_png": str(stills_dir / f"{dev_id}_{v['id']}.png"), "size": v.get("size", list(STILL_SIZE)),
               "color_type": "TEXTURE", "view_dir": v["view_dir"], "pad": v.get("pad", 1.15), "samples": 96}
        if v.get("open"):
            job["pose"] = pose
        if v.get("include"):
            job["include"] = v["include"]
        jobs.append(job)
    return jobs, legend


def render_stills(cfg, stills_dir, devices, props, force=False):
    stills_dir = Path(stills_dir); stills_dir.mkdir(parents=True, exist_ok=True)
    groups, legends = [], {}
    for dev_id, dev in devices.items():
        jobs, legend = _device_jobs(dev_id, dev, stills_dir)
        legends[dev_id] = legend
        groups.append((dev_id, Path(dev["scene_blend"]), jobs))
    prop_jobs = [{"id": pid, "out_png": str(stills_dir / f"{pid}.png"), "include": [p["object"]], "view_dir": [-1.0, -1.4, 0.9]}
                 for pid, p in props["props"].items()]
    groups.append(("props", Path(props["props_blend"]), prop_jobs))
    groups.append(("human", resolve(cfg["assets"]["human_rig_ik_blend"]),
                   [{"id": "human", "out_png": str(stills_dir / "human.png"), "size": [600, 900], "view_dir": [-0.8, -1.4, 0.35], "pad": 1.08}]))
    reports = {}
    for gid, blend, jobs in groups:
        report = stills_dir / f"report_{gid}.json"
        if report.exists() and not force and all(Path(j["out_png"]).exists() for j in jobs):
            reports[gid] = json.loads(report.read_text()); continue
        jobs_file = stills_dir / f"jobs_{gid}.json"; jobs_file.write_text(json.dumps(jobs, indent=1))
        cmd = [cfg["tools"]["blender"], "--background", "--disable-autoexec", "--python-exit-code", "1", str(blend),
               "--python", str(EXPERIMENT_DIR / "blender" / "catalog_stills.py"), "--", "--jobs", str(jobs_file), "--report", str(report)]
        print(f"[catalog] rendering {gid} stills ({len(jobs)} jobs) …", flush=True)
        run_logged(cmd, stills_dir / f"render_{gid}.log")
        reports[gid] = json.loads(report.read_text())
    labels = {r["id"]: r["labels"] for rep in reports.values() for r in rep}
    return labels, legends


# ---------------------------------------------------------------- frames of the recorded runs

def _frame(run_dir, view, t, fps):
    idx = int(round(t * fps))
    return Path(run_dir) / "frames" / "preview" / view / f"frame_{idx:06d}.png"


def _thumb(src, dst, width):
    from PIL import Image
    im = Image.open(src).convert("RGB")
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "JPEG", quality=84, optimize=True)


def _shrink_png(src, dst, width):
    from PIL import Image
    im = Image.open(src).convert("RGBA")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "PNG", optimize=True)


# ---------------------------------------------------------------- sequences → phases / timelines / keyframes

def _run_steps(run):
    ev = [json.loads(l) for l in (Path(run) / "events.jsonl").read_text().splitlines() if l.strip()]
    steps = [e for e in ev if e["type"] == "step"]
    effects = [e for e in ev if e["type"] == "effect"]
    measured = [e for e in ev if e.get("source") == "measured" and "t" in e]
    return steps, effects, measured


def _seq_steps(seq):
    from device_video.motion import _schedule
    steps, total = _schedule(seq)
    out, effects = [], []
    for s in steps:
        out.append({**s, "mechanism": s.get("mechanism", "kinematic")})
        if s["action"] == "idle" and s.get("effects"):
            for fx in s["effects"]:
                effects.append({"id": fx, "t_start": s["t_start"], "t_end": s["t_end"], "mechanism": "effect"})
    return out, effects, []


def _object_of(step):
    for k in ("part", "prop", "target"):
        v = step.get(k)
        if v:
            return str(v).replace("prop_home.", "").replace("_face", "").replace("_grip", "").replace("_pick", "")
    return ""


def phases(steps, seq_yaml, graph=None):
    """A phase starts at every look_at (the gaze precedes each manipulation) and is named after its main step: in words
    when the scene graph is given (the pages), by step id and action otherwise (schedule-only tests)."""
    by_id = {s["id"]: s for s in seq_yaml["steps"]}
    starts = sorted({s["t_start"] for s in steps if s["action"] == "look_at"} | {0.0}
                    | {s["t_start"] for s in steps if s["action"] == "idle" and by_id.get(s["id"], {}).get("effects")})
    total = max(s["t_end"] for s in steps)
    out = []
    for t0, t1 in zip(starts, starts[1:] + [total]):
        inside = [s for s in steps if t0 <= s["t_start"] < t1 and s["action"] != "look_at"]
        main = next((s for s in inside if s["action"] in ("pull", "push", "rotate", "press", "pick_place")), None)
        if main is None:
            main = next((s for s in inside if s["action"] == "idle" and by_id.get(s["id"], {}).get("effects")), None)
        if main is None:
            main = inside[0] if inside else None
        if main is None:
            continue
        y = by_id.get(main["id"], {})
        if graph is not None:
            label = step_words(main, y, graph)
        elif main["action"] == "idle":
            label = "wait · " + ", ".join(y.get("effects", [])) if y.get("effects") else main["id"]
        elif main["action"] == "pick_place":
            label = f"move {y.get('prop', '')} → {str(y.get('place', '')).replace('prop_home.', 'home: ')}"
        else:
            label = f"{main['action']} {_object_of(main)}"
        out.append({"t0": t0, "t1": t1, "label": label, "mechanism": main["mechanism"], "hand": main.get("hand")})
    return out


def timeline_svg(steps, effects, measured, total, run_id=None, seq_yaml=None, graph=None):
    """Lanes gaze / left hand / right hand / body / device. With a run_id every bar carries data-seek / data-end (app.js jumps
    the task's videos there and highlights the bar under the playhead); the .ph line is the playhead app.js moves. With a
    scene graph (and the sequence) bars and tooltips are in words; otherwise they carry the step ids."""
    lanes = ["gaze", "left hand", "right hand", "body", "device"]
    by_id = {s["id"]: s for s in seq_yaml["steps"]} if seq_yaml else {}
    L, T, LH, W = 72, 16, 20, 1000
    H = T + LH * len(lanes) + 6
    x = lambda t: L + (W - L - 8) * t / total
    y = {name: T + i * LH for i, name in enumerate(lanes)}
    o = [f'<svg class="tl" viewBox="0 0 {W} {H}" data-l="{L}" data-w="{W - L - 8}" data-total="{total:.3f}" '
         f'xmlns="http://www.w3.org/2000/svg" font-family="system-ui,sans-serif" font-size="9">']
    for name in lanes:
        o.append(f'<rect x="{L}" y="{y[name]}" width="{W - L - 8}" height="{LH}" fill="#161c1a"/>'
                 f'<text x="{L - 6}" y="{y[name] + 13}" text-anchor="end" fill="#9fb0a8">{name}</text>')
    tick = 5 if total <= 60 else 10
    for k in range(0, int(total) + 1, tick):
        o.append(f'<line x1="{x(k):.1f}" y1="{T - 3}" x2="{x(k):.1f}" y2="{H - 6}" stroke="#2b3531"/>'
                 f'<text x="{x(k):.1f}" y="{T - 5}" text-anchor="middle" fill="#9fb0a8">{k}s</text>')

    def attrs(t0, t1):
        return f' class="tl-bar" data-seek="{t0:.2f}" data-end="{t1:.2f}"' if run_id else ' class="tl-bar"'

    for s in steps:
        lane = "gaze" if s["action"] == "look_at" else {"left": "left hand", "right": "right hand"}.get(s.get("hand"), "body")
        x0, x1 = x(s["t_start"]), x(s["t_end"]); w = max(x1 - x0, 1.5)
        mech = s.get("mechanism", "kinematic")
        stroke = ' stroke="#f2784b" stroke-width="2.5"' if mech == "contact_dynamics" else (' stroke="#dfe7e3" stroke-width="1" stroke-dasharray="3 2"' if mech == "assisted_grasp" else "")
        if graph is not None:
            words = step_words(s, by_id.get(s["id"], {}), graph)
            title = f'{words}{" · " + s["hand"] + " hand" if s.get("hand") else ""} · {s["t_start"]:.1f}–{s["t_end"]:.1f} s · {MECH_WORDS.get(mech, mech)}'
        else:
            words = s["id"]
            title = f'{s["id"]} · {s["action"]}{" " + s["hand"] if s.get("hand") else ""} · {s["t_start"]:.1f}–{s["t_end"]:.1f} s · {mech}'
        label = f'<text x="{x0 + 3:.1f}" y="{y[lane] + 13}" fill="#0f1412" font-weight="600">{html.escape(words)}</text>' if w > 58 else ""
        o.append(f'<g{attrs(s["t_start"], s["t_end"])}><title>{html.escape(title)}</title><rect x="{x0:.1f}" y="{y[lane] + 2}" width="{w:.1f}" height="{LH - 4}" rx="3" fill="{ACTION_COLORS.get(s["action"], "#888")}"{stroke}/>{label}</g>')
    for fx in effects:
        x0, x1 = x(fx["t_start"]), x(fx["t_end"])
        col = MECH_COLORS.get(fx.get("mechanism"), "#f5e663")
        fx_name = EFFECT_WORDS.get(fx["id"], fx["id"].replace("_", " ")) if graph is not None else fx["id"]
        fx_mech = MECH_WORDS.get(fx.get("mechanism"), str(fx.get("mechanism"))) if graph is not None else str(fx.get("mechanism"))
        o.append(f'<g{attrs(fx["t_start"], fx["t_end"])}><title>{html.escape(fx_name)} · {html.escape(fx_mech)}</title>'
                 f'<rect x="{x0:.1f}" y="{y["device"] + 2}" width="{max(x1 - x0, 1.5):.1f}" height="{LH - 4}" rx="3" fill="{col}" opacity="0.85"/>'
                 f'<text x="{x0 + 3:.1f}" y="{y["device"] + 13}" fill="#0f1412" font-weight="600">{html.escape(fx_name)}</text></g>')
    for m in measured:
        xm = x(m["t"]); yc = y["device"] + LH / 2
        glyph = {"contact_start": f'<polygon points="{xm - 4:.1f},{yc + 5} {xm + 4:.1f},{yc + 5} {xm:.1f},{yc - 5}"',
                 "contact_end": f'<polygon points="{xm - 4:.1f},{yc - 5} {xm + 4:.1f},{yc - 5} {xm:.1f},{yc + 5}"',
                 "button_activated": f'<polygon points="{xm:.1f},{yc - 6} {xm + 6:.1f},{yc} {xm:.1f},{yc + 6} {xm - 6:.1f},{yc}"',
                 "button_released": f'<circle cx="{xm:.1f}" cy="{yc}" r="4"'}.get(m["type"])
        if glyph:
            what, part = m["type"], m.get("part", "")
            if graph is not None:
                what = MEASURED_WORDS.get(what, what.replace("_", " ")); part = _say(graph, part) if part else ""
            o.append(f'<g><title>{html.escape(what)} @ {m["t"]:.2f} s{(" · " + html.escape(part)) if part else ""} · measured in MuJoCo</title>{glyph} fill="#f2784b" stroke="#0f1412"/></g>')
    o.append(f'<line class="ph" x1="{L}" x2="{L}" y1="{T - 3}" y2="{H - 6}" stroke="#ffffff" stroke-width="1.2" opacity="0"/>')
    o.append("</svg>")
    return "".join(o)


def grip_svg(grip):
    fingers = ["thumb", "index", "middle", "ring", "pinky"]
    o = ['<svg viewBox="0 0 64 40" class="grip" xmlns="http://www.w3.org/2000/svg">']
    for i, f in enumerate(fingers):
        h = 30 * float(grip["curl"][f])
        o.append(f'<rect x="{4 + i * 12}" y="{34 - h:.1f}" width="9" height="{h:.1f}" rx="1.5" fill="#c9d0cc"><title>{f} curl {grip["curl"][f]}</title></rect>')
    o.append('<line x1="2" y1="34.5" x2="62" y2="34.5" stroke="#2b3531"/></svg>')
    return "".join(o)


# ---------------------------------------------------------------- build

def _subgoal_strip(progress, seek_id):
    """The sub-goal checklist of a task (design 2026-10-18-scene-graph-subgoals-design.md Sec. 8): one chip per sub-goal, a check or a
    cross, the words, and the command (and run time) that satisfied it — the first false → true transition for a milestone, the start
    of the final true streak for a terminal condition; with a run id the chip seeks the videos there. Under the chips, a collapsed
    table spells out each sub-goal's atoms — the exact conditions over the scene graph. None = a coverage program."""
    from device_video.semantic.subgoals import atom_text
    if progress is None:
        return '<p class="small nosg">no sub-goals (coverage program)</p>'
    chips, defs = [], []
    for sg in progress["subgoals"]:
        mark = sg["first_true"] if sg["when"] == "once" else sg["holds_from"]
        when = "milestone" if sg["when"] == "once" else "holds at the end"
        atoms = " ∧ ".join(atom_text(a) for a in sg["all"])
        title = f'{sg["id"]} · {when} · {atoms}'
        defs.append(f'<tr><td>{"✓" if sg["satisfied"] else "✗"} {_e(sg["words"])}</td><td class="small">{when}</td><td class="mono small">{_e(atoms)}</td></tr>')
        if sg["satisfied"] and mark and mark["command"] == 0:                  # held before the first command and never flipped
            chips.append(f'<span class="sg ok" title="{_e(title)}">✓ {_e(sg["words"])} <i>from the start</i></span>')
        elif sg["satisfied"] and mark:
            seek = f' data-seek="{mark["t_s"]:.2f}" data-end="{mark["t_s"]:.2f}"' if seek_id else ""
            chips.append(f'<span class="sg ok{" tl-bar" if seek_id else ""}"{seek} title="{_e(title)}">✓ {_e(sg["words"])} <i>#{mark["command"]} · {mark["t_s"]:.1f} s</i></span>')
        else:
            chips.append(f'<span class="sg no" title="{_e(title)}">✗ {_e(sg["words"])}</span>')
    return (f'<div class="subgoals">{"".join(chips)}</div><details class="sgdef"><summary>conditions over the scene graph</summary>'
            f'<div class="actwrap"><table class="sgtable">{"".join(defs)}</table></div></details>')


def _task_block(seq_id, seq, goal, run_dir, man, ep, cat, progress=None):
    """One task, lean (user, 2026-10-28): title · duration · sub-goal verdict, the goal and the recorded run's three videos (if rendered).
    The contact chips, the "starts with" line, the sub-goal strip, the phase chips, the timeline with its legend and the keyframe strip were
    dropped (`_subgoal_strip`, `timeline_svg`, `_legend_html`, `phases` stay for the record); the sentence list is inserted by the caller."""
    if man is not None:
        steps, effects, measured = _run_steps(run_dir); fps = man["timing"]["fps"]; rid = man["run_id"]
    else:
        steps, effects, measured = _seq_steps(seq); fps = None; rid = None
    total = max(s["t_end"] for s in steps)
    labels = view_labels(_scene_cfg(seq["scene"]))
    views = (ep or {}).get("views") or {}
    if views:
        figs = []
        for view, v in views.items():
            poster = f' poster="{_e(v["poster"])}"' if v.get("poster") else ""
            figs.append(f'<figure class="vid"><video controls preload="none" playsinline src="{_e(v["src"])}"{poster}></video>'
                        f'<figcaption><b>{_e(seq_id)}</b> · {_e(labels.get(view, view))} · {v["duration_s"]:.1f} s</figcaption></figure>')
        media = (f'<div class="vids">{"".join(figs)}</div><div class="vbtns"><button data-act="play">▶ play all three</button>'
                 f'<button data-act="pause">pause</button><button data-act="restart">↺ restart</button><span class="vtime mono"></span></div>')
    elif man is not None:
        media = f'<div class="novid small">recorded run <span class="mono">{_e(rid)}</span>: physics and bake done, not rendered — no video yet</div>'
    else:
        media = '<div class="novid small">planned schedule only — no recorded run, no video</div>'
    short, full = goal
    verdict = (f'<span class="small verdict">{"done" if progress["success"] else "not done"} · {progress["n_satisfied"]}/{progress["n_subgoals"]} sub-goals</span>'
               if progress is not None else "")
    return (f'<article class="task" id="task-{_e(seq_id)}"><div class="taskhead"><h3>{_e(seq_id)}</h3><span class="small">{total:.1f} s</span>{verdict}</div>'
            f'<p class="goal small" title="{_e(full)}">{_e(short)}</p>{media}</article>')


SEMANTIC_GROUPS = [   # program-id prefix → (heading, what the group varies)
    ("fam_open_", "One family, one continuous argument: open(the microwave door, to: Frac)",
     "the same open / close family with a different opening fraction per run; the door is driven to closed + Frac · (open − closed)"),
    ("fam_set_", "One family, different referring expressions: set(Ref[control], level)",
     "the knob is named by its zone, by its position in the row, by the zone it controls or by the interaction history; the grounder resolves it on the scene graph"),
    ("fam_turn_", "turn(Ref[control], by: Extent)", "a relative turn instead of a target level"),
    ("fam_move_", "One family, different destinations: move(Ref[object], onto, Ref[place])",
     "the same pick-and-place expansion sent to different places, named by zone, by position, or in the actor frame"),
    ("fam_press_", "Keypad references and a count argument: press(Ref[control], times)", "five ways to name a key of the same panel, plus a repeated press"),
    ("fam_rejections", "Requests the environment refuses, with the reason", "ambiguous or impossible requests change nothing; one executable action in the same program still runs"),
]


def build_catalog(out_dir, run_dirs, force=False, cache_dir=None, episodes=None):
    """Returns {"tabs": [(file, label)], "pages": {file: {"title", "body"}}}: the overview (index.html), one page per device
    (its stills, task blocks with videos, movable-parts diagram), the pipeline page, the action-space page, the action-families page and the execution-layer page. `episodes` (site._episode of each
    run_dir) gives the published video paths; run_dirs without an episode entry are shown without videos."""
    from device_video.paths import outputs_dir
    cfg = load_project_config()
    out = Path(out_dir); cat = out / "catalog"
    devices = {p.stem: _yaml(p) for p in sorted((CONFIG / "devices").glob("*.yaml"))}
    scenes = {p.stem: _yaml(p) for p in sorted((CONFIG / "scenes").glob("*.yaml"))}
    from device_video.semantic.program import load_program
    programs = {p.stem: load_program(p) for p in sorted((CONFIG / "programs").glob("*.yaml"))}   # every task is a program of action sentences (proc: steps expanded)
    tasks = {pid: prog for pid, prog in programs.items() if not _is_sweep(pid)}
    props = _yaml(CONFIG / "props.yaml"); grips = _yaml(CONFIG / "grips.yaml")["grips"]
    runs, records, semantic_runs, space_runs, sweep_runs, clip_runs = {}, {}, {}, {}, {}, {}
    for r in run_dirs:
        m = json.loads((Path(r) / "manifest.json").read_text())
        own = Path(r) / "sequence.yaml"
        if m["sequence_id"] in tasks:
            runs[m["sequence_id"]] = (Path(r), m)
        elif own.exists() and _yaml(own).get("semantic"):
            if m["sequence_id"].startswith("space_"):
                space_runs[m["sequence_id"]] = (Path(r), m, _yaml(own))        # an action-space coverage run: shown on the action-space page
            elif m["sequence_id"].startswith("sweep_"):
                sweep_runs[m["sequence_id"]] = (Path(r), m, _yaml(own))        # a parameter sweep: shown on the parameter-sweeps page
            elif m["sequence_id"].startswith("prim_"):
                clip_runs[m["sequence_id"]] = (Path(r), m, _yaml(own))         # one clip per primitive: shown on the action-space page beside the primitive
            else:
                semantic_runs[m["sequence_id"]] = (Path(r), m, _yaml(own))     # a generalization sweep: shown on the action-families page
        else:
            raise FileNotFoundError(f"run {m['run_id']} refers to sequence {m['sequence_id']}, but config/programs/{m['sequence_id']}.yaml does not exist")
    cpu_only = {pid for pid, prog in tasks.items() if "corpus" in prog and not prog["corpus"]["rendered"] and pid not in runs}   # corpus tasks replayed on the CPU only
    for r in sorted((outputs_dir(cfg) / "runs").glob("*")):     # recorded runs without videos: timelines + measured events only
        mf = r / "manifest.json"
        if mf.exists():
            m = json.loads(mf.read_text())
            if m["sequence_id"] not in runs and m["sequence_id"] in tasks and m["sequence_id"] not in cpu_only and (r / "events.jsonl").exists():
                records[m["sequence_id"]] = (r, m)
    sequences = {pid: _program_sequence(pid, prog, (runs.get(pid) or records.get(pid) or (None,))[0]) for pid, prog in tasks.items()}
    goals = {pid: (prog.get("goal") or pid, " · ".join(a if isinstance(a, str) else a["action"] for a in prog["actions"])) for pid, prog in tasks.items()}
    eps = {e["id"]: e for e in (episodes or [])}
    dev_order = [d for d in DEVICE_ORDER if d in devices] + sorted(d for d in devices if d not in DEVICE_ORDER)
    space_runs = dict(sorted(space_runs.items(), key=lambda kv: dev_order.index(kv[1][2]["device"])))   # page order of the devices
    stills_src = Path(cache_dir) if cache_dir else outputs_dir(cfg) / "catalog_stills"   # outside the site: not published
    labels, legends = render_stills(cfg, stills_src, devices, props, force=force)
    for png in stills_src.glob("*.png"):
        _shrink_png(png, cat / "stills" / png.name, 720)

    # --- task blocks per device
    legend = _legend_html()
    by_dev = {}
    for seq_id, seq in sequences.items():
        by_dev.setdefault(seq["device"], []).append(seq_id)
    coverage, cpu_rows = {}, {}                                       # device with a task corpus -> its coverage json, its CPU-only rows
    for dev_id, ids in by_dev.items():
        corpus = {pid: tasks[pid] for pid in ids if "corpus" in tasks[pid]}
        if corpus:
            coverage[dev_id] = _coverage_doc(dev_id, corpus)
            cpu_rows[dev_id] = [r for r in coverage[dev_id]["rows"] if r["program_id"] in cpu_only]
            by_dev[dev_id] = sorted(ids, key=lambda pid: tasks[pid]["corpus"]["row"] if pid in corpus else 0)   # corpus order
    dev_blocks = {}                                                   # dev_id -> (task blocks html, n videos, n tasks done)
    for dev_id in dev_order:
        blocks, n_vid, n_done = [], 0, sum(_row_ok(r) for r in cpu_rows.get(dev_id, []))
        for seq_id in by_dev.get(dev_id, []):
            if seq_id in cpu_only:                                    # no block: its row in the corpus table
                continue
            run_dir, man = runs.get(seq_id) or records.get(seq_id) or (None, None)
            ep = eps.get(man["run_id"]) if man else None
            n_vid += len(ep["views"]) if ep else 0
            sem = _semantic_record(seq_id, run_dir)
            progress = sem.get("progress")
            if progress is None:                                      # a task program always has sub-goals: a missing record is stale, never "coverage"
                raise ValueError(f"{seq_id}: its semantic.json carries no progress record; run `python -m device_video semantic progress --program {seq_id}`")
            n_done += int(bool(progress["success"]))
            block = _task_block(seq_id, sequences[seq_id], goals[seq_id], run_dir, man, ep, cat, progress=progress)
            table = _action_table(sem)
            blocks.append(block.replace('<p class="goal small"', table + '<p class="goal small"', 1) if table else block)
        dev_blocks[dev_id] = ("".join(blocks), n_vid, n_done)

    # --- movable-parts diagram per device
    part_figs = {}
    for dev_id in dev_order:
        dev = devices[dev_id]
        pos = labels.get(f"{dev_id}_parts", {})
        mr = float(dev.get("catalog", {}).get("marker_r", 2.6))        # marker radius in viewBox units (smaller for keypads)
        markers, legend_rows = [], []
        for i, row in enumerate(legends[dev_id], start=1):
            p = pos.get(row["part"])
            if p and row["color"]:
                cx, cy = p[0] * 100, p[1] * VB_H
                markers.append(f'<g><title>{_e(row["part"])}</title><circle cx="{cx:.2f}" cy="{cy:.2f}" r="{mr:.2f}" fill="{row["color"]}" stroke="#0f1412" stroke-width="0.4"/>'
                               f'<text x="{cx:.2f}" y="{cy + mr * 0.54:.2f}" text-anchor="middle" font-size="{mr * 1.4:.2f}" font-weight="700" fill="#0f1412">{i}</text></g>')
            rng = row["note"]
            if row["range"]:
                a, b = row["range"]
                rng = f'{abs(math.degrees(b - a)):.0f}°' if row["unit"] == "rad" else f'{(b - a) * 1000:g} mm'
            mech_html = " ".join(f'<span class="mech" style="--c:{MECH_COLORS[m.split(": ")[-1]]}">{_e(m)}</span>' for m in row["mechanisms"])
            sw = f'<span class="sw" style="background:{row["color"]}"></span>' if row["color"] else '<span class="sw" style="background:transparent;border:1px dashed #9fb0a8"></span>'
            legend_rows.append(f'<tr><td>{i}</td><td>{sw}{_e(row["part"])}</td><td>{_e(JOINT_GLYPH[row["joint"]] if not row.get("effect") else "✦ effect")}</td>'
                               f'<td>{_e(rng)}</td><td>{mech_html}</td></tr>')
        part_figs[dev_id] = (f'<div class="partfig"><div class="img"><img src="catalog/stills/{dev_id}_parts.png" alt="{_e(dev_id)} parts">'
                             f'<svg viewBox="0 0 100 {VB_H:.1f}" preserveAspectRatio="none">{"".join(markers)}</svg></div>'
                             f'<div class="legend-wrap"><table class="legend"><thead><tr><th></th><th>{_e(dev["device_id"])}</th><th>joint</th><th>travel</th><th>mechanism</th></tr></thead><tbody>{"".join(legend_rows)}</tbody></table></div></div>')

    # --- pages: overview (index), one per device, pipeline, action space, sweeps
    press_jpg = "catalog/actions/press.jpg" if (cat / "actions" / "press.jpg").exists() else None
    from device_video import pipeline_page, space_page, sweep_page
    pipe_html, pipe_img = pipeline_page.page(cat, runs, eps, sequences, goals, legend)
    all_runs = {**runs, **{pid: (rd, m) for group in (space_runs, sweep_runs, clip_runs, semantic_runs) for pid, (rd, m, _s) in group.items()}}
    space_html, space_img = space_page.page(cat, space_runs, eps, legend, clip_runs=clip_runs, task_runs=all_runs)
    sweeps_html, sweeps_img = sweep_page.page(cat, {**semantic_runs, **sweep_runs}, eps, legend)   # reused fam_* sets and the sweep_* runs
    tabs = ([("index.html", "Overview", "catalog/stills/human.png"), ("pipeline.html", "Pipeline", pipe_img)] + [(f"{d}.html", _label(d), f"catalog/stills/{d}.png") for d in dev_order]
            + ([("space.html", "Action space", space_img)] if space_html else [])
            + ([("sweeps.html", "Parameter sweeps", sweeps_img or press_jpg)] if sweeps_html else []))   # the Action families and Execution layer pages were removed on 2026-10-28 (user)
    pages = {}
    n_parts = sum(1 for d in devices.values() for p in d["parts"].values() if p.get("joint_name"))
    n_anch = sum(len(d["anchors"]) for d in devices.values())
    n_videos = sum(len(e["views"]) for e in eps.values())
    n_done_all = sum(d[2] for d in dev_blocks.values())
    n_cpu = sum(_row_ok(r) for rows in cpu_rows.values() for r in rows)
    tiles = ([(len(devices), "devices"), (len(sequences), "tasks"), (f"{n_done_all}/{len(sequences)}", "tasks done")] + ([(n_cpu, "CPU-verified tasks")] if cpu_rows else [])
             + [(len(runs), "recorded runs"), (n_videos, "videos"), (len(scenes), "scenes"),
                (len(props["props"]), "props"), (n_parts, "movable parts"), (n_anch, "hand anchors"), (len(ACTIONS), "action primitives"), (len(grips), "grip templates")])
    tiles_html = '<div class="tiles">' + "".join(f'<div class="tile"><b>{n}</b><span>{_e(lab)}</span></div>' for n, lab in tiles) + "</div>"
    dev_cards = []
    for dev_id in dev_order:
        dev = devices[dev_id]
        origin, cls = _origin(dev_id, dev)
        n_mov = sum(1 for p in dev["parts"].values() if p.get("joint_name"))
        task_names = [s[len(dev_id) + 1:] if s.startswith(dev_id + "_") else s for s in by_dev.get(dev_id, [])]
        dev_cards.append(f'<a class="devcard" href="{_e(dev_id)}.html"><img src="catalog/stills/{_e(dev_id)}.png" alt="{_e(dev_id)}"><div class="body"><div class="name">{_e(_label(dev_id))} <span class="mono small">{_e(dev_id)}</span></div>'
                         f'<span class="origin {cls}">{_e(origin)}</span><div class="small">{len(by_dev.get(dev_id, []))} tasks · {dev_blocks[dev_id][2]} done · {dev_blocks[dev_id][1]} videos · {n_mov} movable parts</div>'
                         f'<div class="small tasks">{" · ".join(_e(t) for t in task_names)}</div></div></a>')
    human_card = ('<div class="asset"><div class="img"><img src="catalog/stills/human.png" alt="Human"></div><div class="body"><div class="name">Human</div>'
                  f'<span class="origin {ASSET_ORIGIN["human"][1]}">{_e(ASSET_ORIGIN["human"][0])}</span><div class="small">1.77 m adult · 163 bones · articulated fingers · IK arms, locked feet</div></div></div>')
    prop_cards = "".join(f'<div class="asset"><div class="img"><img src="catalog/stills/{_e(pid)}.png" alt="{_e(pid)}"></div><div class="body"><div class="name">{_e(pid.replace("_", " "))}</div>'
                         f'<span class="origin {ASSET_ORIGIN.get(pid, ("", "proc"))[1]}">{_e(ASSET_ORIGIN.get(pid, ("procedural, this project", "proc"))[0])}</span>'
                         f'<div class="small">{p["mass_kg"]} kg · {str(len(p["grasps"])) + " grasp points" if "grasps" in p else "a place, not graspable"}</div></div></div>' for pid, p in props["props"].items())
    scene_cards = "".join(f'<div class="scard"><div class="name">{_e(sc["scene_id"])}</div><div class="small">{_e(sc["support"]["kind"])} {sc["support"]["top_z_m"]:g} m · device {_e(sc["device"])} · props {", ".join(_e(p["id"]) for p in sc.get("props", []))} · cameras {", ".join(sc["cameras"])}</div></div>' for sc in scenes.values())
    pages["index.html"] = {"title": "Overview", "body": f'''<p class="lead">Rendered 3D simulation of a human operating household devices. One recorded run per task, filmed by three synchronized cameras; the pressed keys move by simulated contact (MuJoCo), the rest of the motion is authored and solved by IK. Each device has its own page with the task videos.</p>
{tiles_html}
<h2>Devices</h2><div class="devcards">{"".join(dev_cards)}</div>
<h2>Human and props</h2><div class="assets">{human_card}{prop_cards}</div>
<h2>Scenes</h2><div class="scenes">{scene_cards}</div>'''}
    for dev_id in dev_order:
        dev = devices[dev_id]
        origin, cls = _origin(dev_id, dev)
        n_mov = sum(1 for p in dev["parts"].values() if p.get("joint_name"))
        n_cd = sum(1 for p in dev["parts"].values() if p.get("physics"))
        views = dev.get("catalog", {}).get("views", [])
        views_html = ('<div class="views">' + "".join(
            f'<figure><img src="catalog/stills/{_e(dev_id)}_{_e(v["id"])}.png" alt="{_e(v["id"])}"><figcaption>{_e(v.get("caption", v["id"]))}</figcaption></figure>' for v in views) + "</div>") if views else ""
        blocks, n_vid, n_done = dev_blocks[dev_id]
        dev_scene = next((sc for sc in scenes.values() if sc["device"] == dev_id), None)
        cpu_txt = f" · {sum(_row_ok(r) for r in cpu_rows[dev_id])} CPU-verified" if dev_id in coverage else ""
        pages[f"{dev_id}.html"] = {"title": dev_id, "body": f'''<div class="devhero"><img class="main" src="catalog/stills/{_e(dev_id)}.png" alt="{_e(dev_id)}"><div><h2>{_e(_label(dev_id))} <span class="mono small">{_e(dev_id)}</span></h2><span class="origin {cls}">{_e(origin)}</span>
<div class="small">{len(by_dev.get(dev_id, []))} tasks · {n_done} done{cpu_txt} · {n_vid} videos · {n_mov} movable parts · {n_cd} contact-tested keys · {len(dev["anchors"])} hand anchors</div>{views_html}</div></div>
<h2 id="tasks">Tasks and videos</h2>
{blocks}
<h2 id="parts">Movable parts</h2><p class="small">Device shown open. Numbered markers sit on the coloured parts; the table gives joint type, travel and the mechanism label used in the runs.</p>
{part_figs[dev_id]}'''}
    pages["pipeline.html"] = {"title": "Pipeline", "body": pipe_html}
    if space_html:
        pages["space.html"] = {"title": "Action space", "body": space_html}
    if sweeps_html:
        pages["sweeps.html"] = {"title": "Parameter sweeps", "body": sweeps_html}
    return {"tabs": tabs, "pages": pages, "cpu_only": cpu_rows}


_CSS = """
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:8px}.tile{background:var(--panel);border-radius:10px;padding:12px 6px 10px;text-align:center}
.tile b{display:block;font-size:1.7rem;font-weight:600;color:var(--ink);line-height:1.1;letter-spacing:-.02em}.tile span{font-size:.76rem;color:var(--muted)}
.devcards{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px}.devcard{display:block;background:var(--panel);border-radius:10px;overflow:hidden;color:inherit;text-decoration:none}
.devcard:hover{background:var(--panel-2)}.devcard img{width:100%;aspect-ratio:4/3;object-fit:contain;background:var(--well);display:block}.devcard .body{padding:10px 12px 12px}.devcard .name{font-size:1.05rem}.devcard .tasks{color:var(--ink);margin-top:4px}
.devhero{display:grid;grid-template-columns:minmax(240px,360px) 1fr;gap:16px;align-items:start;margin:8px 0 4px}.devhero img.main{width:100%;aspect-ratio:4/3;object-fit:contain;background:var(--well);border-radius:10px;display:block}
.devhero h2{margin:0 0 4px;font-size:1.6rem}.devhero .views{margin-top:10px}
.task{background:var(--panel);border-radius:12px;padding:14px 16px;margin:12px 0}
.taskhead{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline}.taskhead h3{margin:0;font-size:1.1rem;color:var(--ink)}
.goal{margin:4px 0 10px}
.subgoals{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 4px}.sg{display:inline-flex;gap:6px;align-items:baseline;border:1px solid var(--line);border-left:4px solid #f2784b;border-radius:6px;padding:3px 8px;font-size:.84rem;color:var(--ink);background:var(--panel-2)}
.sg.ok{border-left-color:#4fc3a1}.sg i{font-style:normal;color:var(--muted);font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:.76rem}.sg.tl-bar{cursor:pointer}.sg.tl-bar:hover{background:var(--line)}
.taskhead .verdict{color:var(--ink)}.sgmark{color:var(--muted);margin-left:6px;cursor:help}.nosg{margin:4px 0 10px}
.sgdef{margin:0 0 10px}.sgdef summary{font-size:.76rem;color:var(--muted);cursor:pointer}.sgdef .actwrap{margin:2px 0 0}.sgtable{border-collapse:collapse;margin:2px 0 0}.sgtable td:first-child{min-width:220px}.sgtable td:nth-child(2),.sgtable td.mono{white-space:nowrap}.sgtable td{padding:2px 12px 2px 0;vertical-align:top;font-size:.8rem;color:var(--ink)}
.vids{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.vid{margin:0}.vid video{width:100%;aspect-ratio:16/9;background:#000;border-radius:6px;display:block}
.vid figcaption{font-size:.78rem;color:var(--muted);padding:4px 2px 0}.vid figcaption b{color:var(--ink);font-weight:500}
.vbtns{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 4px}.novid{padding:8px 10px;border:1px dashed var(--line);border-radius:8px}
.scenes{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}.scard{background:var(--panel);border-radius:10px;padding:10px 12px}
.name{font-weight:600}.assets{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
.asset{background:var(--panel);border-radius:10px;overflow:hidden}.asset .img{background:var(--well);aspect-ratio:4/3;display:flex;align-items:center;justify-content:center}
.asset .img img{max-width:100%;max-height:100%;object-fit:contain}.asset .body{padding:8px 10px 10px}
.origin{display:inline-block;font-size:.72rem;padding:1px 8px;border-radius:999px;margin:4px 0;background:var(--panel-2);color:var(--muted)}
.partfig{background:var(--panel);border-radius:10px;padding:10px;display:grid;grid-template-columns:1.3fr 1fr;gap:10px;align-items:start}
.partfig .img{position:relative;background:var(--well);border-radius:6px}.partfig .img img{width:100%;display:block}.partfig .img svg{position:absolute;inset:0;width:100%;height:100%}
.legend td,.legend th{font-size:.76rem;padding:2px 6px}
.views{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:6px}
.views figure{margin:0;background:var(--well);border-radius:6px;overflow:hidden}.views img{width:100%;display:block;aspect-ratio:4/3;object-fit:contain}.views figcaption{font-size:.72rem;color:var(--muted);padding:2px 6px 4px}.sw{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.mech{display:inline-block;padding:0 7px;border-radius:4px;font-size:.72rem;border-left:3px solid var(--c);background:var(--panel-2);color:var(--ink)}
.actions{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px}.acard{background:var(--panel);border-left:5px solid var(--c);border-radius:10px;overflow:hidden}
.acard img{width:100%;display:block;aspect-ratio:16/9;object-fit:cover;background:#000}.acard .cap{font-size:.68rem;color:var(--muted);padding:2px 8px 0}.acard .body{padding:6px 10px 10px}
.grips{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}.gcard{background:var(--panel);border-radius:10px;padding:8px 10px}.grip{width:100%;height:64px;display:block}
table.families,table.acttable{width:100%;border-collapse:collapse;margin:6px 0 10px;table-layout:auto}
table.families td,table.families th,table.acttable td,table.acttable th{font-size:.78rem;padding:4px 8px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);line-height:1.35}
table.families th,table.acttable th{color:var(--muted);font-weight:500}table.acttable tr.rej td{color:var(--muted)}table.acttable tr.ok td:first-child{color:var(--ink)}
table.cov{border-collapse:collapse;margin:0;min-width:640px}table.cov td,table.cov th{font-size:.78rem;padding:3px 8px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
table.cov th{color:var(--muted);font-weight:500}table.cov a{color:var(--ink)}table.cov tr.no td{color:var(--muted)}.rc.r{color:var(--ink);font-weight:600}.rc.c{color:var(--muted)}
table.acttable tr.tl-bar td{cursor:pointer}table.acttable tr.tl-bar:hover td{background:var(--panel-2)}table.acttable tr.tl-bar.on td{background:var(--panel-2);color:#fff;font-weight:600;box-shadow:inset 3px 0 0 #fff}
table.acttable td:nth-child(2){min-width:180px}table.acttable td.fb{max-width:300px}.actwrap{overflow-x:auto;max-width:100%;margin:6px 0 10px}.actwrap table.acttable{margin:0;min-width:640px}
.tlkey{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:.78rem;color:var(--muted);margin:6px 0 2px}.tllanes{margin:0 0 10px}.key i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:4px;vertical-align:-2px}
.phases{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0}.chev{background:var(--panel-2);border-left:4px solid var(--c);padding:2px 10px;border-radius:0 999px 999px 0;font-size:.8rem;white-space:nowrap}
.tl{width:100%;height:auto;display:block;margin:4px 0}.tl-bar[data-seek]{cursor:pointer}.tl-bar:hover rect{filter:brightness(1.25)}.tl-bar.on rect{stroke:#fff;stroke-width:1.5}
.keyframes{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px;margin-top:8px}.kf{margin:0}.kf[data-seek]{cursor:pointer}.kf img{width:100%;display:block;border-radius:6px;aspect-ratio:16/9;object-fit:cover;background:#000}
.kf figcaption{font-size:.7rem;color:var(--muted);padding-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@media(max-width:860px){.partfig{grid-template-columns:1fr}.vids{grid-template-columns:1fr}.devhero{grid-template-columns:1fr}}
"""
