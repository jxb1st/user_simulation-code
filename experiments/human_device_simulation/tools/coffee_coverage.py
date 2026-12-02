"""coffee_coverage.py — the coffee task corpus' coverage and diversity (minimal-actions plan Task 7; corpus: claude_tasks/human_device_simulation/
plans/2026-10-21-coffee-corpus-v2.md). Runs the 40 corpus programs (config/programs/coffee_*.yaml, each with a `corpus: {row, tier, rendered}`
block; their `proc:` steps expanded to primitive sentences at load) through a session on the CPU and writes
  results/human_device_simulation/tables/coffee_task_coverage.md    per task: tier, R/C, sentences, procedures, primitives, accepted, sub-goals, run length
  results/human_device_simulation/tables/coffee_family_matrix.md    primitive × task (the 17 families of config/families/coffee_machine.yaml)
  results/human_device_simulation/tables/coffee_procedure_matrix.md procedure × task (config/procedures/coffee_machine.yaml)
  results/human_device_simulation/tables/coffee_diversity.md        the diversity metrics (design 2026-10-21, "Diversity metrics"), old corpus beside the new
and with --json also
  outputs/human_device_simulation/semantic/coffee_coverage.json     the same rows, matrices and metrics for the gallery (device_video/catalog.py: the
                                                                     coffee page's corpus table; space_page.py: the matrices and the metrics)
Usage (login node, ≈ 20 s): PYTHONPATH=<experiment dir> python tools/coffee_coverage.py [--json]
Importable (the tests put tools/ on sys.path): coverage_rows(), family_matrix(), procedure_matrix(), pair_matrix(), diversity_metrics(),
write_tables(), write_json(), TARGET_SLOTS."""
import argparse
import datetime
import functools
import json
import math
import re
import statistics
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP))
from device_video.paths import CONFIG_DIR, REPO_ROOT, load_project_config, outputs_dir  # noqa: E402
from device_video.semantic import subgoals as SGL  # noqa: E402
from device_video.semantic.device_logic import parse_condition  # noqa: E402
from device_video.semantic.families import _PATTERNS  # noqa: E402
from device_video.semantic.family_set import load_set, match  # noqa: E402
from device_video.semantic.procedures import load_procedures  # noqa: E402
from device_video.semantic.program import load_program, session_for  # noqa: E402

DEVICE = "coffee_machine"
TIERS = ("drink", "preparation", "maintenance")
TABLES = REPO_ROOT / "results" / "human_device_simulation" / "tables"
OLD_JSON = TABLES / "coffee_diversity_old.json"                 # the 45-family corpus' numbers, frozen before the re-cut (plan setup S2)
DESIGN_SLOTS = ("qty_g", "qty_mL", "dur", "kPa", "angle", "size", "texture", "key", "place")    # the design's slot list: ≥ 3 distinct values each
TARGET_SLOTS = DESIGN_SLOTS
OBSERVING = ("look_at", "read", "wait")                                   # not "other work" for the interleaving count
REF_SLOTS = ("ref", "obj", "place", "src", "dst", "container", "target")
STARTERS = {"shot_done": lambda t: re.search(r"\b(1|2) CUP key\b", t) is not None and not t.startswith("wait"),
            "grinder_done": lambda t: t.startswith(("grind", "run the grinder")),
            "cycle_done": lambda t: t.startswith("hold the")}


def corpus_programs():
    """The corpus programs in corpus row order (proc: steps expanded); a coffee_*.yaml without a valid `corpus` block raises."""
    progs = []
    for path in sorted((CONFIG_DIR / "programs").glob("coffee_*.yaml")):
        prog = load_program(path)
        c = prog.get("corpus")
        if not isinstance(c, dict) or set(c) != {"row", "tier", "rendered"} or c["tier"] not in TIERS or not isinstance(c["rendered"], bool):
            raise ValueError(f"{path.name}: needs corpus: {{row: <1–40>, tier: {' | '.join(TIERS)}, rendered: true | false}}, got {c!r}")
        if prog["scene"] != DEVICE:
            raise ValueError(f"{path.name}: a coffee corpus program runs on scene {DEVICE}, not {prog['scene']}")
        progs.append(prog)
    rows = [p["corpus"]["row"] for p in progs]
    if sorted(rows) != list(range(1, len(progs) + 1)):
        raise ValueError(f"corpus rows must be 1..{len(progs)} once each, got {sorted(rows)}")
    return sorted(progs, key=lambda p: p["corpus"]["row"])


def _form(fs, text):
    """Which form a sentence was said in: the table template (primitive or alias) that matched; for a generic family (one regex covers
    several verbs) the sentence's first word."""
    hit = match(fs, text)
    if hit is not None:
        family, i, _, alias = hit
        return fs.by_alias[alias].templates[0] if alias else f"template {i}"
    return " ".join(text.strip().split()).split()[0].lower()


def _interleaves(sentences, results):
    """A `wait until` on a running process preceded, since the sentence that started the process, by at least one sentence that is not a wait."""
    for i, (text, r) in enumerate(zip(sentences, results)):
        if r.family != "wait" or "cond" not in r.args:
            continue
        try:
            kind = parse_condition(r.args["cond"]).kind
        except ValueError:
            continue
        start = STARTERS.get(kind)
        if start is None:
            continue
        j = next((k for k in range(i - 1, -1, -1) if start(sentences[k])), None)
        if j is not None and any(results[k].family not in OBSERVING for k in range(j + 1, i)):
            return True
    return False


@functools.lru_cache(maxsize=1)
def _rows():
    fs = load_set(DEVICE)
    out = []
    for prog in corpus_programs():
        s = session_for(prog)
        rec = SGL.evaluate(SGL.load(prog, s.graphs[0]), s.graphs)
        prims, aliases, procs, forms, pairs, args, objs = [], [], [], {}, set(), [], {}
        for text, r, pv, res_steps in zip(prog["actions"], s.results, prog["provenance"], (set(r.steps) for r in s.results)):
            if r.family and r.family not in fs.by_id:
                raise KeyError(f"{prog['program_id']}: family {r.family!r} is not in config/families/{DEVICE}.yaml")
            if r.status != "planned":
                continue
            if r.family not in prims:
                prims.append(r.family)
            if r.alias and r.alias not in aliases:
                aliases.append(r.alias)
            if pv and pv["proc"] not in procs:
                procs.append(pv["proc"])
            forms.setdefault(r.family, set()).add(_form(fs, text))
            ents = {g["entity"] for g in (r.grounded or {}).values() if isinstance(g, dict) and g.get("ok") and g.get("entity")
                    and g["entity"] in s.graph.by_id and s.graph.by_id[g["entity"]].kind in ("object", "part", "control")}   # things, not places
            ents |= {st["prop"] for st in s.ex.steps if st["id"] in res_steps and st.get("prop")}
            for e in ents:
                pairs.add((r.family, e))
                objs[e] = objs.get(e, 0) + 1
            args.append((r.family, dict(r.args)))
        n_procs = len({(pv["proc"], pv["repeat"], pv["args"].__repr__()) for pv in prog["provenance"] if pv}) if any(prog["provenance"]) else 0
        out.append({"row": prog["corpus"]["row"], "id": prog["program_id"].removeprefix("coffee_"), "program_id": prog["program_id"],
                    "tier": prog["corpus"]["tier"], "rendered": "R" if prog["corpus"]["rendered"] else "C", "n_actions": len(s.results),
                    "n_procs": n_procs, "procedures": tuple(procs), "primitives": tuple(prims), "aliases": tuple(aliases),
                    "forms": {k: tuple(sorted(v)) for k, v in forms.items()}, "accepted": sum(1 for r in s.results if r.status == "planned"),
                    "n_subgoals": rec["n_subgoals"], "subgoals_ok": rec["n_satisfied"], "run_s": round(float(s.ex.t), 1),
                    "interleaves": _interleaves(prog["actions"], s.results), "_pairs": frozenset(pairs), "_objs": objs, "_args": tuple(args),
                    "_sentences": tuple(prog["actions"])})
    return tuple(out)


def coverage_rows():
    """One dict per corpus task, in corpus order (the json's rows): row, id, program_id, tier, rendered (R | C), n_actions (expanded sentences),
    n_procs, procedures, primitives (first-use order), aliases, forms, accepted, n_subgoals, subgoals_ok, run_s, interleaves."""
    return [{k: (list(v) if isinstance(v, tuple) else v) for k, v in r.items() if not k.startswith("_")} for r in _rows()]


def family_matrix():
    """{primitive id: [task ids that use it]} for every family of the set, in set order (empty list: unused)."""
    m = {f.id: [] for f in load_set(DEVICE).families}
    for r in _rows():
        for fam in r["primitives"]:
            m[fam].append(r["id"])
    return m


def procedure_matrix():
    """{procedure id: [program ids that include it]} for every procedure of config/procedures/coffee_machine.yaml, in file order."""
    m = {pid: [] for pid in load_procedures(DEVICE)}
    for r in _rows():
        for pid in r["procedures"]:
            if pid not in m:
                raise KeyError(f"{r['program_id']}: procedure {pid!r} is not in config/procedures/{DEVICE}.yaml")
            m[pid].append(r["program_id"])
    return m


def pair_matrix():
    """{primitive: sorted objects it acted on across the corpus} (the grounded entities of each accepted sentence and the props its steps carried)."""
    out = {f.id: set() for f in load_set(DEVICE).families}
    for r in _rows():
        for fam, obj in r["_pairs"]:
            out[fam].add(obj)
    return {k: sorted(v) for k, v in out.items()}


def _old():
    return json.loads(OLD_JSON.read_text()) if OLD_JSON.exists() else {}


def design_slot_spread(rows):
    """The design's slots over every accepted sentence's arguments: qty_g / qty_mL (an amount with its unit, the dose dial), dur, kPa (the tamp
    pressure), angle (a part opened to an angle or fraction), size (the grind size dial), texture / celsius (the milk conditions), key (a pressed
    key), place (where a move ends): {slot: sorted distinct values}."""
    out = {k: set() for k in DESIGN_SLOTS + ("celsius",)}
    for r in rows:
        for fam, a in r["_args"]:
            for k in ("qty", "pourqty"):
                v = a.get(k)
                if v and re.search(r"\d", v):
                    v = re.sub(r"^up to ", "", v.strip().lower())
                    (out["qty_g"] if re.search(r"\d\s*(?:g|kg)$", v) else out["qty_mL"] if re.search(r"\d\s*ml$", v) else set()).add(v)
            if a.get("dur"):
                out["dur"].add(a["dur"].strip().lower())
            if a.get("pressure"):
                out["kPa"].add(a["pressure"].strip().lower())
            if fam == "open" and a.get("frac"):
                out["angle"].add(a["frac"].strip().lower())
            if fam == "turn":
                ref, to = (a.get("ref") or "").lower(), (a.get("to") or "").strip().lower()
                if "size" in ref:
                    out["size"].add(to)
                elif "amount" in ref and to:
                    out["qty_g"].add(to)
            if fam == "press" and a.get("ref"):
                out["key"].add(a["ref"].strip().lower())
            if fam == "move" and (a.get("place") or a.get("back")):
                out["place"].add(((a.get("rel") or "") + " " + (a.get("place") or a.get("back") or "")).strip().lower())
            if fam == "wait" and a.get("cond"):
                try:
                    c = parse_condition(a["cond"])
                except ValueError:
                    continue
                if c.kind == "milk_texture":
                    out["texture"].add(c.texture)
                if c.kind == "milk_temp":
                    out["celsius"].add(f"{c.celsius:g} °C")
    return {k: sorted(v) for k, v in out.items()}


def _surface_pairs(rows):
    """(family, phrase) pairs the way the old baseline counted them (the reference-like arguments, "the" stripped)."""
    out = set()
    for r in rows:
        for fam, a in r["_args"]:
            for k, v in a.items():
                if k in REF_SLOTS and isinstance(v, str):
                    out.add((fam, re.sub(r"^(?:the|a|an)\s+", "", v.strip().lower())))
    return out


def diversity_metrics():
    """The design's diversity metrics over the corpus (CPU sessions): entropy of primitive use, tasks per primitive, distinct sentences,
    slot value spread, primitive × object pairs (and the pairs the old corpus lacked), the long tail, the interleaving tasks, the run length,
    and the old corpus' numbers beside them."""
    rows = _rows()
    fs = load_set(DEVICE)
    counts = {f.id: 0 for f in fs.families}
    for r in rows:
        for fam, _ in r["_args"]:
            counts[fam] += 1
    n = sum(counts.values())
    ent = -sum(c / n * math.log2(c / n) for c in counts.values() if c) / math.log2(len(counts))
    m, pm = family_matrix(), procedure_matrix()
    per = {f: len(ids) for f, ids in m.items()}
    sentences = [t for r in rows for t in r["_sentences"]]
    slots = {}
    for r in rows:
        for fam, a in r["_args"]:
            for k, v in a.items():
                slots.setdefault(k, set()).add(str(v).strip().lower())
    forms = {}
    for r in rows:
        for fam, fm in r["forms"].items():
            forms.setdefault(fam, set()).update(fm)
    pairs = pair_matrix()
    n_pairs = sum(len(v) for v in pairs.values())
    old = _old()
    old_grounded = {tuple(p) for p in old.get("pairs_grounded", [])}
    grounded_now = {(fam, obj) for r in rows for fam, obj in r["_pairs"]}
    new_pairs = sorted(grounded_now - old_grounded) if old_grounded else sorted(_surface_pairs(rows) - {tuple(p) for p in old.get("pairs", [])})
    objs = {}
    for r in rows:
        for e, c in r["_objs"].items():
            objs[e] = objs.get(e, 0) + c
    prop_ids = _prop_ids()
    used_aliases = {a for r in rows for a in r["aliases"]}
    return {"entropy": round(ent, 4), "tasks_per_primitive": {"min": min(per.values()), "median": statistics.median(per.values()), "max": max(per.values()), "per": per},
            "distinct_ratio": round(len(set(sentences)) / len(sentences), 4), "distinct_sentences": len(set(sentences)), "total_sentences": len(sentences),
            "slot_spread": {k: {"n": len(v), "values": v} for k, v in design_slot_spread(rows).items()},
            "parser_slots": {k: {"n": len(v), "values": sorted(v)} for k, v in sorted(slots.items())},
            "forms": {k: sorted(v) for k, v in forms.items()}, "pairs": n_pairs, "pair_matrix": pairs, "new_pairs": new_pairs,
            "prop_sentences": {p: objs.get(p, 0) for p in prop_ids},
            "long_tail": {"primitives": [f for f, k in per.items() if k <= 2], "props": [p for p in prop_ids if objs.get(p, 0) < 2],
                          "aliases": sorted({a.id for a in fs.aliases} - used_aliases), "procedures": [p for p, ids in pm.items() if not ids]},
            "interleaving": [r["id"] for r in rows if r["interleaves"]], "run_length_s": round(sum(r["run_s"] for r in rows), 1),
            "old": {"distinct_sentences": old.get("distinct_sentences"), "total_sentences": old.get("total_sentences"), "n_pairs": old.get("n_pairs"),
                    "n_pairs_grounded": old.get("n_pairs_grounded"),
                    "tasks_per_family": old.get("tasks_per_family", {}), "carrying": sorted((k for k, v in old.get("tasks_per_family", {}).items() if v >= 15)),
                    "short": sum(1 for v in old.get("tasks_per_family", {}).values() if v <= 2)}}


@functools.lru_cache(maxsize=1)
def _prop_ids():
    import yaml
    scene = yaml.safe_load((CONFIG_DIR / "scenes" / f"{DEVICE}.yaml").read_text())
    return tuple(p["id"] if isinstance(p, dict) else p for p in scene["props"])


def totals_text(rows, m):
    """The one-line totals both tables and the json carry."""
    n_act, n_acc = sum(r["n_actions"] for r in rows), sum(r["accepted"] for r in rows)
    n_sg, n_ok = sum(r["n_subgoals"] for r in rows), sum(r["subgoals_ok"] for r in rows)
    tiers = {t: sum(r["tier"] == t for r in rows) for t in TIERS}
    return (f"{len(rows)} tasks ({', '.join(f'{n} {t}' for t, n in tiers.items())}), {sum(r['rendered'] == 'R' for r in rows)} rendered; "
            f"{n_acc}/{n_act} sentences accepted (procedures expanded); {n_ok}/{n_sg} sub-goals satisfied; "
            f"{sum(r['accepted'] == r['n_actions'] and r['subgoals_ok'] == r['n_subgoals'] for r in rows)}/{len(rows)} tasks succeed; "
            f"{sum(1 for ids in m.values() if ids)}/{len(m)} primitives used; run length {sum(r['run_s'] for r in rows):.1f} s in all")


def sweep_families():
    """{sweep set id: [primitives of its sentences, first-use order]} for the coffee machine's sets in config/sweeps.yaml."""
    from device_video.sweeps import load_sweeps
    fs = load_set(DEVICE)
    out = {}
    for sw in load_sweeps():
        if sw["scene"] != DEVICE:
            continue
        sents = sw["before"] + [sw["command"].format(v=sw["items"][0][1])] + sw["after"]
        fams = []
        for t in sents:
            hit = match(fs, t)
            f = hit[0] if hit else next(fam for fam, rx in _PATTERNS if rx.match(" ".join(t.split()).rstrip(".")))
            if f not in fams:
                fams.append(f)
        out[sw["id"]] = fams
    return out


def write_json(path=None):
    """outputs/<…>/semantic/coffee_coverage.json: rows, the primitive × task and procedure × task matrices, the pair matrix, the metrics, the
    generic family ids, the sweep sets' primitives."""
    path = Path(path) if path else outputs_dir(load_project_config()) / "semantic" / "coffee_coverage.json"
    rows, m = coverage_rows(), family_matrix()
    fs = load_set(DEVICE)
    doc = {"generated": datetime.date.today().isoformat(), "generator": "tools/coffee_coverage.py --json", "device": DEVICE, "family_set": DEVICE,
           "totals": totals_text(rows, m), "rows": rows, "matrix": m, "procedures": procedure_matrix(), "pairs": pair_matrix(), "metrics": diversity_metrics(),
           "generic": [f.id for f in fs.families if f.generic], "aliases": [a.id for a in fs.aliases], "sweeps": sweep_families()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    return path


def _matrix_md(title, m, rows, kind):
    num = {r["id"] if kind == "primitive" else r["program_id"]: r["row"] for r in rows}
    head = f"| {kind} | tasks | " + " | ".join(str(r["row"]) for r in rows) + " |"
    lines = [title, "", head, "|" + "---|" * (2 + len(rows))]
    for name, ids in m.items():
        used = {num[i] for i in ids}
        lines.append(f"| {name} | {len(ids)} | " + " | ".join("●" if r["row"] in used else "" for r in rows) + " |")
    lines += ["", "Columns: " + ", ".join(f"{r['row']} {r['id']}" for r in rows)]
    return lines


def write_tables(out_dir=TABLES):
    rows, m, pm, d = coverage_rows(), family_matrix(), procedure_matrix(), diversity_metrics()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.date.today().isoformat()
    totals = totals_text(rows, m)
    lines = [f"# Coffee task corpus v2 — coverage ({today}, tools/coffee_coverage.py)", "",
             "Every task is a program of primitive / alias sentences and procedure steps (config/programs/coffee_<id>.yaml) replayed on the CPU with the",
             "procedures expanded; `accepted` counts the sentences the session planned, `sub-goals` the scene-graph conditions satisfied, `run` the expansion's end time.", "",
             f"**Totals:** {totals}.", "",
             "| # | task | tier | R/C | sentences | procedures | primitives used | accepted | sub-goals | run (s) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['row']} | {r['id']} | {r['tier']} | {r['rendered']} | {r['n_actions']} | {', '.join(r['procedures']) or '—'} | {', '.join(r['primitives'])} | "
                     f"{r['accepted']}/{r['n_actions']} | {r['subgoals_ok']}/{r['n_subgoals']} | {r['run_s']:.1f} |")
    (out_dir / "coffee_task_coverage.md").write_text("\n".join(lines) + "\n")
    (out_dir / "coffee_family_matrix.md").write_text("\n".join(_matrix_md(f"# Coffee machine — primitive × task matrix ({today}, tools/coffee_coverage.py)", m, rows, "primitive")) + "\n")
    (out_dir / "coffee_procedure_matrix.md").write_text("\n".join(_matrix_md(f"# Coffee machine — procedure × task matrix ({today}, tools/coffee_coverage.py)", pm, rows, "procedure")) + "\n")
    o = d["old"]
    tp = d["tasks_per_primitive"]
    lines = [f"# Coffee task corpus — diversity ({today}, tools/coffee_coverage.py; design 2026-10-21-minimal-actions-design.md)", "",
             "| metric | old corpus (45 families) | new corpus (17 primitives) | target |", "|---|---|---|---|",
             f"| primitive usage entropy H / log₂ n | — | {d['entropy']:.3f} | ≥ 0.75 |",
             f"| tasks per family: min / median / max | {min(o['tasks_per_family'].values()) if o.get('tasks_per_family') else '—'} / "
             f"{statistics.median(o['tasks_per_family'].values()) if o.get('tasks_per_family') else '—'} / {max(o['tasks_per_family'].values()) if o.get('tasks_per_family') else '—'} "
             f"| {tp['min']} / {tp['median']} / {tp['max']} | min ≥ 3 |",
             f"| families carrying ≥ 15 tasks / in ≤ 2 tasks | {len(o.get('carrying', []))} / {o.get('short', '—')} | "
             f"{sum(1 for v in tp['per'].values() if v >= 15)} / {sum(1 for v in tp['per'].values() if v <= 2)} | long tail empty |",
             f"| distinct sentences / total | {o.get('distinct_sentences', '—')} / {o.get('total_sentences', '—')} | {d['distinct_sentences']} / {d['total_sentences']} ({d['distinct_ratio']:.2f}) | reported |",
             f"| primitive × object pairs (grounded things, not places) | {o.get('n_pairs_grounded', '—')} | {d['pairs']} | ≥ 60 |",
             f"| new (family, object) pairs vs the old corpus | — | {len(d['new_pairs'])} | ≥ 5 |",
             f"| tasks that interleave | 0 | {len(d['interleaving'])} ({', '.join(d['interleaving'])}) | ≥ 5 |",
             f"| run length (s, all tasks) | 3327.9 | {d['run_length_s']} | reported |", "",
             "## Slot value spread", "", "| slot | distinct values | values |", "|---|---|---|"]
    for k, v in d["slot_spread"].items():
        lines.append(f"| {k}{' *' if k in TARGET_SLOTS else ''} | {v['n']}{'' if v['n'] >= 3 or k not in TARGET_SLOTS else ' (below target)'} | {', '.join(v['values'][:12])}{' …' if v['n'] > 12 else ''} |")
    lines += ["", "\\* a design slot: ≥ 3 distinct values.", "", "### Parser slots (the raw argument slots, reported)", "", "| slot | distinct values |", "|---|---|"]
    lines += [f"| {k} | {v['n']} |" for k, v in d["parser_slots"].items()]
    lines += ["", "## Tasks per primitive", "", "| primitive | tasks | forms used |", "|---|---|---|"]
    for f, k in tp["per"].items():
        lines.append(f"| {f} | {k} | {len(d['forms'].get(f, []))} |")
    lines += ["", "## Primitive × object", "", "| primitive | objects |", "|---|---|"] + [f"| {f} | {', '.join(v) or '—'} |" for f, v in d["pair_matrix"].items()]
    lines += ["", "## Long tail", "", f"primitives in ≤ 2 tasks: {', '.join(d['long_tail']['primitives']) or 'none'}; props never referenced: "
              f"{', '.join(d['long_tail']['props']) or 'none'}; aliases unused: {', '.join(d['long_tail']['aliases']) or 'none'}; procedures unused: "
              f"{', '.join(d['long_tail']['procedures']) or 'none'}.", "", "## Prop references", "",
              ", ".join(f"{p} {n}" for p, n in d["prop_sentences"].items())]
    (out_dir / "coffee_diversity.md").write_text("\n".join(lines) + "\n")
    return out_dir


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json", action="store_true", help="also write outputs/<…>/semantic/coffee_coverage.json")
    a = ap.parse_args()
    out = write_tables()
    print(f"tables → {out}")
    print(totals_text(coverage_rows(), family_matrix()))
    d = diversity_metrics()
    print(f"entropy {d['entropy']}, tasks/primitive {d['tasks_per_primitive']['min']}–{d['tasks_per_primitive']['max']}, pairs {d['pairs']}, interleaving {d['interleaving']}, long tail {d['long_tail']}")
    if a.json:
        print(f"json → {write_json()}")
