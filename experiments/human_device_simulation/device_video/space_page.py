"""The Action space page of the gallery: the model-facing command list of every device (ACTION_SPACE.md Sec. 9), generated
from the scene and the device logic: the totals, the grounding block, then one section per device: its commands with their domains, the exact text block a
user model reads (references, rules), the grounding prompt template and, per device, the grounding model's calls for that run (the exact prompt and
answer per referring expression, against the rule-based grounder), and the coverage run that issued every available family once — the command →
feedback table (what changed, as the session reported it), the three camera videos, phases, timeline and keyframes. A device with its own
family set and no coverage run (the coffee machine: its task corpus covers the families) gets its commands, the text block, a family × task
matrix from the corpus coverage (tools/coffee_coverage.py --json) and the corpus deviations instead, with no videos."""
import copy
import json
import re
from pathlib import Path

FAMILY_COLORS = {"press": "#f2784b", "turn": "#f2c14e", "set": "#f5e663", "open": "#4fc3a1", "close": "#8bd17c", "move": "#6ea8f5",
                 "pour": "#e0a458", "add": "#d98cb3", "wait": "#9aa7a2", "look_at": "#b98cf0"}
PREFIX = "space_"


def _space_of(sem):
    """The device's action-space record the program run wrote (outputs/semantic/action_space/<device>.json)."""
    p = Path(sem.get("action_space") or "")
    if not p.exists():
        raise FileNotFoundError(f"program {sem.get('program_id')}: action-space record {p} missing; re-run `semantic run`")
    space = json.loads(p.read_text())
    missing = [f for f in FAMILY_COLORS if f not in space["families"]] if "family_set" not in space else []
    if missing:                                   # a record written before a family existed (pour / add predate 2026-10-18 elsewhere)
        raise ValueError(f"action-space record {p} lacks the families {', '.join(missing)}: it predates them; "
                         f"re-run `python -m device_video semantic space --scene {space['scene']}`")
    return space


def commands_html(space):
    """One row per family: the command forms; on the right one line per <...> of the forms with what fills it on this
    device, then the meaning; the unavailable families in one muted line."""
    from device_video.catalog import _e
    from device_video.semantic.action_space import unavailable_families
    rows = []
    for fam, f in space["families"].items():
        col = FAMILY_COLORS.get(fam, "#9aa0a6")
        if not f["available"]:
            continue
        tpl = "".join(f"<span>{_e(t)}</span>" for t in f["templates"])
        dom = "".join(f'<div class="cph"><b>{_e(slot)}</b> {_e(what)}</div>' for slot, what in f["slots"])
        rows.append(f'<div class="cmd" style="--c:{col}"><div class="cfam">{_e(fam.replace("_", " "))}</div><div class="ctpl mono">{tpl}</div>'
                    f'<div class="cdom small">{dom}<div class="cmean">{_e(f["meaning"])}</div></div></div>')
    na = [f"{_e(names)} ({_e(reason)}{_e(': ' + '; '.join(blocked)) if blocked else ''})" for names, reason, blocked in unavailable_families(space)]
    na_html = f'<p class="small nalist">Not on this device: {" · ".join(na)}.</p>' if na else ""
    return f'<div class="cmds">{"".join(rows)}</div>{na_html}'


def text_html(text):
    """A model-facing text (the action-space block or a whole prompt) as one div per line with a hanging indent (a wrapped
    line continues under its own first word): section titles (no indent) bold, sub-section names (indent 2, upper-case or
    ending in a colon) bold, rule lines bold, family names bold."""
    from device_video.catalog import _e
    out, sub = [], None
    for line in text.rstrip("\n").split("\n"):
        if not line.strip():
            out.append('<div class="vl gap"></div>')
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        body, cls = _e(stripped), "vl"
        if indent == 0:
            sub, cls = None, "vl vh"
        elif indent == 2 and (stripped.isupper() or stripped.endswith(":")):
            sub, cls = stripped, "vl vh"
        elif indent == 2:
            sub = None
        elif sub == "rules:" and indent == 6:
            cls = "vl vb"
        elif sub in ("COMMANDS", "NOT AVAILABLE HERE") and indent == 6 and " — " in body:
            name, _, rest = body.partition(" — ")
            body = f"<b>{name}</b> — {rest}"
        elif sub == "COMMANDS" and indent == 10 and body.startswith("&lt;") and " — " in body:
            name, _, rest = body.partition(" — ")
            body = f"<b>{name}</b> — {rest}"
        out.append(f'<div class="{cls}" style="--i:{indent}">{body}</div>')
    return '<div class="vtext mono">' + "".join(out) + "</div>"


def vocab_html(space, goal=None):
    """The exact action-space block the model reads (with the run's task sentence), rendered by text_html."""
    from device_video.semantic.action_space import render_text
    text = render_text(space, goal)
    if "\n  rules:\n" not in text:
        raise ValueError(f"no rules in the action space text of {space['device']}")
    return text_html(text)


def prompt_turn1(sem):
    """The user-model prompt written next to the program (prompt_turn1.txt, program.write_prompts)."""
    path = Path(sem["sequence"]).parent / "prompt_turn1.txt"
    if not path.exists():
        raise FileNotFoundError(f"{path}: run `semantic run` (or program.write_prompts) for {sem['program_id']} first")
    return path.read_text()


def grounding_record(sem):
    """The grounding model's calls for the program (grounding_<model>.json next to the sequence, written by `semantic ground-eval`)."""
    d = Path(sem["sequence"]).parent
    files = sorted(d.glob("grounding_*.json"))
    if not files:
        raise FileNotFoundError(f"{d}: no grounding_<model>.json; run `semantic ground-eval --model gemini-3.8-flash` first")
    if len(files) > 1:
        raise ValueError(f"{d}: one grounding record expected, found {[f.name for f in files]}")
    return json.loads(files[0].read_text())


def plain_html(text, bold=()):
    """A verbatim text (a filled grounding prompt) as one div per line, hanging indent, no markup except lines starting with `bold`."""
    from device_video.catalog import _e
    out = []
    for line in text.rstrip("\n").split("\n"):
        if not line.strip():
            out.append('<div class="vl gap"></div>')
        else:
            out.append(f'<div class="vl{" vh" if line.startswith(tuple(bold)) else ""}">{_e(line)}</div>')
    return '<div class="vtext mono">' + "".join(out) + "</div>"


def template_html():
    """The grounding prompt template (llm_grounding.PROMPT) with its placeholders bold and the JSON braces single."""
    from device_video.catalog import _e
    from device_video.semantic.llm_grounding import PROMPT
    out = []
    for line in PROMPT.split("\n"):
        if not line.strip():
            out.append('<div class="vl gap"></div>')
            continue
        body = _e(line.replace("{{", "\x00").replace("}}", "\x01"))
        body = re.sub(r"\{(\w+)\}", r"<b>{\1}</b>", body).replace("\x00", "{").replace("\x01", "}")
        out.append(f'<div class="vl">{body}</div>')
    return '<div class="vtext mono">' + "".join(out) + "</div>"


def _res(r):
    """One resolution ({entity, name, candidates, reason}) in words: the name and id, or the candidates, or nothing."""
    from device_video.catalog import _e
    if r["entity"]:
        return f'<b>{_e(r.get("name") or r["entity"])}</b> <span class="mono small">{_e(r["entity"])}</span>'
    if r["candidates"]:
        return f'ambiguous: <span class="mono small">{_e(", ".join(r["candidates"]))}</span>'
    return "not found"


def grounding_html(grec):
    """The program's grounding calls: one line per call (phrase → the model's entity, agreement with the rules) that opens
    to the exact prompt the model read, its raw answer and the rules' resolution."""
    from device_video.catalog import _e
    head = (f'<p class="small">{_e(grec["model"])} resolved the {grec["phrases"]} referring expressions of this run: {grec["agree"]} agree with the '
            f'rule-based grounder; {grec["same_status_as_rules"]}/{grec["commands"]} commands end in the same status. Open a line for the exact prompt and answer.</p>')
    items = []
    for i, r in enumerate(grec["log"], 1):
        kinds = ", ".join(r["kinds"]) if r["kinds"] else "any"
        rules = r.get("rules")
        if rules is None:
            mark = ""
        elif r.get("agree"):
            mark = '<span class="gok">= rules</span>'
        else:
            mark = f'<span class="gno">≠ rules: {_res(rules)}</span>'
        body = (f'<div class="small gmeta">command: <b>{_e(r.get("command", "?"))}</b> · allowed kinds: {_e(kinds)}</div>'
                + plain_html(r["prompt"], bold=("Expression:", "Allowed kinds:", "Entities,", "History,", "Hands:", "Answer with"))
                + f'<div class="ganswer mono small"><b>answer</b> {_e(r["answer"].strip())}</div>'
                + (f'<div class="ganswer mono small"><b>rules</b> {_res(rules)}{(" (" + _e(rules["reason"]) + ")") if rules.get("reason") else ""}</div>' if rules else ""))
        items.append(f'<details class="gcall"><summary><span class="gn mono">{i}</span><span class="gph">“{_e(r["phrase"])}”</span>'
                     f'<span class="garr">→</span>{_res(r["llm"])}{mark}</summary>{body}</details>')
    return head + '<div class="gcalls">' + "".join(items) + "</div>"


def feedback_table(sem):
    """One row per command of the coverage run: the command, its family, what the session reported as changed, what the
    executor achieved. Rows carry the command's time span, so a click seeks the videos."""
    from device_video.catalog import _e
    from device_video.pipeline_page import achieved_short
    rows = []
    for i, (a, fb) in enumerate(zip(sem["actions"], sem["feedback"]), 1):
        ok = fb["status"] == "ok"
        t1 = fb.get("t"); t0 = (t1 - fb.get("elapsed_s", 0.0)) if t1 is not None else None
        seek = f' class="tl-bar" data-seek="{t0:.2f}" data-end="{t1:.2f}"' if ok and t0 is not None else ""
        if ok:
            ch = "".join(f'<span class="chg"><b>{_e(k)}</b> {_e(v)}</span>' for k, v in fb["changes"].items()) or '<span class="small">no state change</span>'
            msg = fb["message"]
        else:
            ch = f'<span class="chg rej"><b>{_e(fb.get("code", "refused"))}</b> {_e(fb.get("message", ""))}</span>'
            msg = fb.get("message", "")
        rows.append(f'<tr{seek} title="{_e(msg)}"><td class="mono small">{i}</td><td>{_e(fb["command"])}</td>'
                    f'<td><span class="fchip" style="--c:{FAMILY_COLORS.get(fb.get("family") or "", "#55605c")}">{_e(fb.get("family") or "?")}</span></td>'
                    f'<td class="chgs">{ch}</td><td class="small">{_e(achieved_short(a))}</td></tr>')
    return ('<div class="actwrap"><table class="acttable fbtable"><thead><tr><th>#</th><th>command</th><th>family</th><th>feedback: what changed</th><th>achieved in the bake</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def collapse_repeated_slots(space, min_count=3, min_len=120):
    """A copy of the space whose long slot texts repeated under min_count or more families (the coffee set's <ref>: a named thing of
    the scene, then every container, part, control and place) read as a pointer, and {slot: full text} to list once under
    References. Render-time only: the stored record and the model-facing text block are not changed."""
    from collections import Counter
    seen = Counter((slot, what) for f in space["families"].values() for slot, what in f.get("slots", []))
    long = [(slot, what) for (slot, what), n in seen.items() if n >= min_count and len(what) >= min_len]
    refs = dict(long)
    if len(refs) != len(long):
        raise ValueError(f"one slot name with two different repeated texts: {sorted(slot for slot, _ in long)}")
    out = copy.deepcopy(space)
    for f in out["families"].values():
        f["slots"] = [[slot, f"{what.split(':')[0]} · listed once under References" if refs.get(slot) == what else what] for slot, what in f.get("slots", [])]
    return out, refs


def matrix_html(matrix, rendered, tasks=None, sweeps=None, generic=()):
    """Family × task: one row per family (matrix = {family: [task ids]}, in set order), one column per task (tasks; default: first-use
    order); ● a rendered task uses the family, ○ a CPU-only one. A family no task uses names the sweep sets that use it
    (sweeps = {set id: [families]}) or says that nothing uses it. generic: the family ids to tag "generic"."""
    from device_video.catalog import _e
    if tasks is None:
        tasks = list(dict.fromkeys(t for ids in matrix.values() for t in ids))
    unknown = {t for ids in matrix.values() for t in ids} - set(tasks)
    if unknown:
        raise ValueError(f"matrix tasks not among the columns: {sorted(unknown)}")
    head = "".join(f'<th class="mt" title="{_e(t)}"><span>{_e(t.replace("_", " "))}</span></th>' for t in tasks)
    rows = []
    for fam, ids in matrix.items():
        used = set(ids)
        tag = ' <span class="mgen">generic</span>' if fam in generic else ""
        if used:
            cells = "".join(("<td></td>" if t not in used else f'<td class="mr" title="{_e(t)} · rendered">●</td>' if t in rendered
                             else f'<td class="mc" title="{_e(t)} · CPU only">○</td>') for t in tasks)
        else:
            sets = [sid.replace("_", " ") for sid, fams in (sweeps or {}).items() if fam in fams]
            what = f"no corpus task · sweeps only: {', '.join(sets)}" if sets else "no corpus task, no sweep"
            cells = f'<td class="mnone" colspan="{len(tasks)}">{_e(what)}</td>'
        rows.append(f'<tr><th class="mfam">{_e(fam.replace("_", " "))}{tag}</th><td class="mn">{len(used)}</td>{cells}</tr>')
    return ('<div class="actwrap"><table class="fmatrix"><thead><tr><th class="mfam">family</th><th class="mn">tasks</th>'
            f'{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            '<p class="small mkey">● a rendered task uses the family · ○ a task replayed on the CPU only uses it</p>')


def set_spaces(space_runs):
    """{device: (space record, corpus coverage)} of the devices with their own family set and no space_* coverage run, from the printed
    spaces (outputs/semantic/action_space/*.json) and the coverage json; a matrix whose families differ from the space's raises."""
    from device_video.catalog import COVERAGE_JSON, _scene_cfg
    from device_video.paths import load_project_config, outputs_dir
    sem = outputs_dir(load_project_config()) / "semantic"
    run_scenes = {seq["scene"] for _, _, seq in space_runs.values()}
    out = {}
    for p in sorted((sem / "action_space").glob("*.json")):
        space = json.loads(p.read_text())
        if "family_set" not in space or space["scene"] in run_scenes:
            continue
        dev = _scene_cfg(space["scene"])["device"]
        cov = sem / COVERAGE_JSON[dev]
        if not cov.exists():
            raise FileNotFoundError(f"{cov} missing: run `python tools/coffee_coverage.py --json`")
        doc = json.loads(cov.read_text())
        if list(doc["matrix"]) != list(space["families"]):
            raise ValueError(f"{cov}: its family rows differ from {p}; re-run `python tools/coffee_coverage.py --json` (and `semantic space --scene {space['scene']}`)")
        out[dev] = (space, doc)
    return out


def aliases_html(space):
    """The aliases under their primitive (minimal-actions design Part B): one row per primitive that has any, the alias forms and what each says."""
    from device_video.catalog import _e
    by = {}
    for a in space.get("aliases", []):
        by.setdefault(a["of"], []).append(a)
    rows = []
    for fam, al in by.items():
        items = "".join(f'<div class="alias"><span class="aforms mono">{"  |  ".join(_e(t) for t in a["templates"])}</span> <span class="small">also says {_e(fam.replace("_", " "))}: {_e(a["meaning"])}</span></div>' for a in al)
        rows.append(f'<div class="cmd" style="--c:{FAMILY_COLORS.get(fam, "#9aa0a6")}"><div class="cfam">{_e(fam.replace("_", " "))}</div><div class="calias">{items}</div></div>')
    return f'<div class="cmds">{"".join(rows)}</div>'


def procedures_html(procs, pm=None):
    """The procedure library (design Part C): one <details> per procedure — its words, the params, how many corpus tasks include it — opening
    to its primitive sentences in order. procs = {id: Procedure}; pm = {id: [task ids]}."""
    from device_video.catalog import _e
    out = []
    for pid, p in procs.items():
        n = len((pm or {}).get(pid, []))
        params = ", ".join(f"{k}: {v}" for k, v in p.params.items())
        steps = "".join(f"<li>{_e(s)}</li>" for s in p.steps)
        out.append(f'<details class="proc"><summary><b>{_e(pid)}</b> <span class="mono small">{_e(p.words)}</span>'
                   f'<span class="small pmeta">{len(p.steps)} sentences{f" · {_e(params)}" if params else ""} · {n} task{"s" if n != 1 else ""}</span></summary>'
                   f'<ol class="psteps mono">{steps}</ol></details>')
    return f'<div class="procs">{"".join(out)}</div>'


def metrics_html(d):
    """The diversity metrics table (design "Diversity metrics"): old corpus beside the new, the target in the last column."""
    from device_video.catalog import _e
    o, tp = d.get("old", {}), d["tasks_per_primitive"]
    old_tpf = o.get("tasks_per_family") or {}
    import statistics
    rows = [("primitive usage entropy H / log₂ n", "—", f"{d['entropy']:.3f}", "≥ 0.75"),
            ("tasks per family: min / median / max", f"{min(old_tpf.values())} / {statistics.median(old_tpf.values())} / {max(old_tpf.values())}" if old_tpf else "—",
             f"{tp['min']} / {tp['median']} / {tp['max']}", "min ≥ 3 (add: 2)"),
            ("families carrying ≥ 15 tasks / in ≤ 2 tasks", f"{len(o.get('carrying', []))} / {o.get('short', '—')}",
             f"{sum(1 for v in tp['per'].values() if v >= 15)} / {sum(1 for v in tp['per'].values() if v <= 2)}", "long tail empty"),
            ("distinct sentences / total", f"{o.get('distinct_sentences', '—')} / {o.get('total_sentences', '—')}",
             f"{d['distinct_sentences']} / {d['total_sentences']} ({d['distinct_ratio']:.2f})", "reported"),
            ("primitive × object pairs", f"{o.get('n_pairs', '—')} (surface)", f"{d['pairs']} (grounded)", "≥ 60"),
            ("new (family, object) pairs vs the old corpus", "—", str(len(d["new_pairs"])), "≥ 5"),
            ("tasks that interleave a running process with other work", "0", f"{len(d['interleaving'])} ({', '.join(d['interleaving'])})", "≥ 5"),
            ("slots with ≥ 3 distinct values", "—", f"{sum(1 for k, v in d['slot_spread'].items() if v['n'] >= 3)} of {len(d['slot_spread'])}", "every target slot"),
            ("run length of the 40 tasks (s)", "3327.9", str(d["run_length_s"]), "reported")]
    body = "".join(f"<tr><td>{_e(a)}</td><td>{_e(b)}</td><td>{_e(c)}</td><td class=\"small\">{_e(t)}</td></tr>" for a, b, c, t in rows)
    tail = d["long_tail"]
    lt = "; ".join(f"{k}: {', '.join(v) if v else 'none'}" for k, v in tail.items())
    return ('<div class="actwrap"><table class="metrics"><thead><tr><th>metric</th><th>old corpus (45 families)</th><th>new corpus (25 primitives)</th><th>target</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div><p class="small">Long tail — {_e(lt)}. Entropy over the primitives of all corpus sentences; pairs = (primitive, grounded object) '
            'exercised; a task interleaves when a `wait until` on a running shot, grinder or cycle comes after other work started since the process began.</p>')


def clips_html(clips, recs, run_ids, eps):
    """The "One clip per primitive" block: one figure per primitive of config/primitive_clips.yaml in table order — the clip's video (its
    configured view first; the view switch and "play all" of the sweeps page), the primitive, what its sentence(s) changed, the sentence(s),
    and the setup sentences issued before them in grey. A recorded run whose sentences no longer match the config is dropped with a
    printed message; a primitive without a run or videos gets a placeholder. recs = {program id: semantic record}, run_ids = {program id:
    run id}, eps = {run id: episode with "views"}."""
    from device_video.catalog import _e
    from device_video.primitive_clips import PREFIX
    from device_video.sweep_page import VIEWS, outcome_lines, view_words
    figs, n_vid = [], 0
    for c in clips:
        pid = f"{PREFIX}{c['id']}"
        rec = recs.get(pid)
        acts = rec["actions"] if rec else None
        wanted = c["before"] + c["sentences"] + c["after"]
        if acts is not None and [a["text"] for a in acts] != wanted:
            print(f"clips: {pid}: the recorded run's sentences differ from config/primitive_clips.yaml (changed after the bake) — not shown; "
                  f"re-run `semantic clips` and bake {pid} again")
            acts = None
        cap = [f"<b>{_e(c['id'])}</b>"]
        if acts is not None:
            own = acts[c["slot"]:c["slot"] + len(c["sentences"])]
            for a in own:
                cap += [f'<span class="oc">{_e(line)}</span>' for line in outcome_lines(a, rec.get("device"))]
            cap.append(f'<span class="sent">{_e(" · ".join(a["text"] for a in own))}</span>')
        else:
            cap.append(f'<span class="sent">{_e(" · ".join(c["sentences"]))}</span>')
        if c["before"]:
            cap.append(f'<span class="setup">{_e(" · ".join(c["before"]))}</span>')
        views = ((eps.get(run_ids.get(pid)) or {}).get("views") or {}) if acts is not None else {}
        if not views:
            ph = "not recorded yet" if acts is None else "not rendered yet"
            figs.append(f'<figure class="sclip novid"><div class="ph">{ph}</div><figcaption>{"".join(cap)}</figcaption></figure>')
            continue
        n_vid += 1
        first = views.get(c["view"]) or next(iter(views.values()))
        data = "".join(f' data-src-{_e(v)}="{_e(views[v]["src"])}"' + (f' data-poster-{_e(v)}="{_e(views[v]["poster"])}"' if views[v].get("poster") else "")
                       for v in VIEWS if v in views)
        poster = f' poster="{_e(first["poster"])}"' if first.get("poster") else ""
        figs.append(f'<figure class="sclip"><video controls preload="none" playsinline src="{_e(first["src"])}"{poster}{data}></video>'
                    f'<figcaption>{"".join(cap)}</figcaption></figure>')
    words = view_words(clips[0]["scene"])
    btns = "".join(f'<button type="button" data-view="{v}">{words[v]}</button>' for v in VIEWS)
    return (f'<section class="sweep clips" id="clips-{_e(clips[0]["scene"])}"><h4>One clip per primitive · {n_vid}/{len(clips)} rendered</h4>'
            f'<p class="small">{len(clips)} primitives, one short program each (config/primitive_clips.yaml → prim_&lt;primitive&gt;): the primitive\'s own '
            'sentence(s) after the least setup that makes them possible — a start state, or a sentence issued before (in grey). Under each clip: the '
            'primitive, what its sentence changed, the sentence. Each clip opens in the view that shows its effect best; the switch sets all of them.</p>'
            f'<div class="svw"><span class="small">view</span>{btns}<button type="button" class="play">▶ play all</button></div>'
            f'<div class="pclips">{"".join(figs)}</div></section>')


def set_section_html(dev, space, doc, clips=""):
    """The section of a device with its own family set and no coverage run: the primitives (commands, then `clips` — the "One clip per
    primitive" block of clips_html, when given) and the model's text block. The alias section, the procedure library, both matrices and
    the diversity table of the minimal-actions design (G6) were cut on 2026-10-28 (user: the page had become too complicated; procedures
    are a corpus-writing device, not part of the model-facing action space); `aliases_html` / `procedures_html` / `matrix_html` /
    `metrics_html` stay for the record. `doc` (the coverage json) still supplies the generic-primitive split and the corpus counts."""
    from device_video.catalog import _e, _label
    short, refs = collapse_repeated_slots(space)
    r = space["references"]
    gen = set(doc["generic"])
    rows = doc["rows"]
    n_r = sum(1 for x in rows if x["rendered"] == "R")
    facts = [f"{len(space['families'])} primitives ({len(space['families']) - len(gen)} coffee + {len(gen)} generic)",
             f"{sum(len(row) for row in r['keys_by_row'])} keys", f"{len(r['knobs'])} dials", f"{len(r['parts'])} parts", f"{len(r['objects'])} objects", f"{len(r['places'])} places",
             f"{len(space['rules'])} rules", f"{len(rows)} corpus tasks ({n_r} rendered, {len(rows) - n_r} CPU only)"]
    refs_html = "".join(f'<div class="cph"><b>{_e(slot)}</b> {_e(what)}</div>' for slot, what in refs.items())
    refs_html = f'<h3>References</h3><div class="cdom small refs">{refs_html}</div>' if refs else ""
    return (f'<section class="dspace" id="space-{_e(dev)}"><div class="dhead"><img src="catalog/stills/{_e(dev)}.png" alt=""><div><h2>{_e(_label(dev))} '
            f'<span class="mono small">{_e(space["device"])}</span></h2><div class="small">{" · ".join(_e(x) for x in facts)}</div></div></div>'
            f'<h3>Primitives</h3>{commands_html(short)}{clips}{refs_html}'
            f'<details class="vocab"><summary>The text block the model reads · rules, then vocabulary and grounding (the two environment fields of the IVG user prompt)</summary>{vocab_html(space, None)}</details></section>')


def tab_png(dst, spaces):
    """Tab thumbnail: the family × device matrix as coloured squares (dark where the family is unavailable)."""
    from PIL import Image, ImageDraw
    W, H = 352, 264
    im = Image.new("RGB", (W, H), (42, 49, 48)); d = ImageDraw.Draw(im)
    fams = list(FAMILY_COLORS); devs = list(spaces)
    m, gap = 22, 6
    cw = (W - 2 * m - gap * (len(devs) - 1)) / len(devs); rh = (H - 2 * m - gap * (len(fams) - 1)) / len(fams)
    for i, fam in enumerate(fams):
        col = tuple(int(FAMILY_COLORS[fam][j:j + 2], 16) for j in (1, 3, 5))
        for k, dev in enumerate(devs):
            x0 = m + k * (cw + gap); y0 = m + i * (rh + gap)
            avail = spaces[dev]["families"].get(fam, {}).get("available", False)   # a family absent from a device's own set is unavailable there (the coffee set dropped `set`)
            d.rounded_rectangle([x0, y0, x0 + cw, y0 + rh], radius=4, fill=col if avail else (30, 35, 34))
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "PNG", optimize=True)


def fold_html(head_html, inner_html):
    """A device section hidden until clicked (user, 2026-10-27: the Action space page opens on the coffee machine's section only): the
    header is the summary, with a show / hide word, and the content is closed by default."""
    return f'<details class="devfold"><summary>{head_html}<span class="fold"></span></summary>{inner_html}</details>'


def grounding_prompt_html(model):
    """The grounding-prompt template under its heading, closed by default."""
    from device_video.catalog import _e
    return f'<details class="vocab"><summary>The template every grounding call fills · placeholders in bold · model {_e(model)}</summary>{template_html()}</details>'


def head_html(model):
    """What the page opens on: the grounding-prompt heading and its closed template. The lead paragraph (2026-10-27) and the statistics
    tiles — devices, family slots open, commands issued, accepted, succeeded in the bake, presses activated, videos — (2026-10-28) were
    removed at the user's request (visual-first pages)."""
    return "<h2>The grounding prompt</h2>" + grounding_prompt_html(model)


def page(cat, space_runs, eps, legend, clip_runs=None, task_runs=None):
    """Returns (body html, tab image) of the Action space page, or ("", None) without coverage runs.
    space_runs = {program id: (run_dir, manifest, sequence)} of the space_<scene> programs, in page order; clip_runs = the same of the
    prim_<primitive> programs (config/primitive_clips.yaml), shown under the primitives of the device with its own family set."""
    if not space_runs:
        return "", None
    from device_video.catalog import _e, _label, _semantic_record, _task_block
    recs = {pid: _semantic_record(pid, run_dir) for pid, (run_dir, man, seq) in space_runs.items()}
    spaces = {seq["device"]: _space_of(recs[pid]) for pid, (run_dir, man, seq) in space_runs.items()}
    own_sets = set_spaces(space_runs)                                  # devices with their own family set and no coverage run
    labels = {d: _label(d) for d in spaces}
    grecs = {pid: grounding_record(recs[pid]) for pid in space_runs}
    models = {g["model"] for g in grecs.values()}
    if len(models) != 1:
        raise ValueError(f"the coverage runs were grounded by different models: {sorted(models)}")
    from device_video.catalog import DEVICE_ORDER
    order = lambda d: DEVICE_ORDER.index(d) if d in DEVICE_ORDER else len(DEVICE_ORDER)
    tab = cat / "stills" / "space.png"
    tab_png(tab, dict(sorted({**spaces, **{d: s for d, (s, _) in own_sets.items()}}.items(), key=lambda kv: order(kv[0]))))   # one column per device
    from device_video.primitive_clips import load_clips
    clips = load_clips()
    crecs = {pid: _semantic_record(pid, run_dir) for pid, (run_dir, man, seq) in (clip_runs or {}).items()}
    crun_ids = {pid: man["run_id"] for pid, (run_dir, man, seq) in (clip_runs or {}).items()}
    head = [head_html(next(iter(models)))]
    sections = []                                                      # (device, html), put in page order below
    clip_js = ""
    for dev, (space, doc) in own_sets.items():
        block = clips_html(clips, crecs, crun_ids, eps) if space["scene"] == clips[0]["scene"] else ""
        if block:
            from device_video.sweep_page import _JS
            clip_js = _JS                                                  # the view switch and "play all" of the sweeps page
        sections.append((dev, set_section_html(dev, space, doc, clips=block)))
    for pid, (run_dir, man, seq) in space_runs.items():
        dev = seq["device"]; space = spaces[dev]; sem = recs[pid]; ep = eps.get(man["run_id"])
        r = space["references"]
        facts = [f"{sum(len(row) for row in r['keys_by_row'])} keys", f"{len(r['knobs'])} dials", f"{len(r['parts'])} parts", f"{len(r['objects'])} objects", f"{len(r['places'])} places",
                 f"{len(space['rules'])} rules"]
        n_av = sum(1 for f in space["families"].values() if f["available"])
        dhead = (f'<div class="dhead"><img src="catalog/stills/{_e(dev)}.png" alt=""><div><h2>{_e(labels[dev])} '
                 f'<span class="mono small">{_e(space["device"])}</span></h2><div class="small">{n_av} of {len(space["families"])} families · {" · ".join(_e(x) for x in facts)}</div></div></div>')
        body = [f'<h3>Commands</h3>{commands_html(space)}'
                    f'<details class="vocab"><summary>The text block the model reads · task and rules, then vocabulary and grounding (the two environment fields of the IVG user prompt)</summary>{vocab_html(space, sem.get("goal"))}</details>'
                    f'<details class="vocab"><summary>The whole user-model prompt at turn 1 · sections 1–4 of the IVG user prompt, this run\'s sentences as the queue</summary>{text_html(prompt_turn1(sem))}</details>'
                    f'<h3>Grounding of this run\'s references · {_e(grecs[pid]["model"])}</h3>{grounding_html(grecs[pid])}']
        goal = (f"{len(sem['feedback'])} commands, every available family once", " · ".join(fb["command"] for fb in sem["feedback"]))
        block = _task_block(pid, seq, goal, run_dir, man, ep, cat, progress=sem.get("progress"))
        block = block.replace('<p class="goal small"', feedback_table(sem) + '<p class="goal small"', 1)
        body.append(f'<h3>Coverage run</h3><p class="small">Click a command row, a timeline bar or a keyframe to jump the videos there.</p>{block}')
        sections.append((dev, f'<section class="dspace" id="space-{_e(dev)}">{fold_html(dhead, "".join(body))}</section>'))
    human = ""
    if task_runs:                                                      # the human asset's own section first (user, 2026-11-03): task_runs = every published run
        from device_video import human_space as HS
        acts = HS.load_actions()
        human = HS.section_html(acts, HS.examples(acts, task_runs), eps)
    page_body = head + [human] + [h for _, h in sorted(sections, key=lambda dh: order(dh[0]))] + [clip_js]   # stable: run-backed devices keep their order
    return "".join(page_body), f"catalog/stills/{tab.name}"


_CSS = """
.clips{margin:14px 0 6px}.clips h4{margin:0 0 4px;font-size:1.05rem}
.pclips{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.sclip .setup{display:block;color:var(--muted);font-size:.72rem;margin-top:2px;opacity:.75}
.nalist{margin:6px 0 0}.nalist span{color:var(--ink)}
.dspace{margin-top:40px}.dhead{display:flex;gap:14px;align-items:center}.dhead img{width:120px;aspect-ratio:4/3;object-fit:contain;background:var(--well);border-radius:8px;flex:none}.dhead h2{margin:0 0 2px}
.cmds{display:grid;grid-template-columns:minmax(0,1fr);gap:6px}.cmd{display:grid;grid-template-columns:90px minmax(220px,1fr) 1.3fr;gap:4px 14px;background:var(--panel);border-left:4px solid var(--c);border-radius:0 8px 8px 0;padding:8px 12px;align-items:start;min-width:0}
.cfam{font-weight:500}.ctpl{display:flex;flex-direction:column;align-items:flex-start;gap:3px;font-size:.78rem;min-width:0}.ctpl span{background:var(--panel-2);border-radius:4px;padding:1px 8px;max-width:100%;overflow-wrap:anywhere}.cdom{min-width:0}
.cdom .cph{color:var(--ink)}.cdom .cph b{font-weight:500;color:var(--muted);margin-right:6px;font-family:'IBM Plex Mono',monospace;font-size:.78rem}
.cdom div{color:var(--ink)}.cdom .cmean{color:var(--muted);margin-top:3px}
.vocab{margin:10px 0 4px}.vocab summary{cursor:pointer;color:var(--muted);font-size:.85rem}
.devfold>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:14px;flex-wrap:wrap}.devfold>summary::-webkit-details-marker{display:none}
.devfold>summary .fold::before{content:"show ▸";color:var(--muted);font-size:.85rem;white-space:nowrap}.devfold[open]>summary .fold::before{content:"hide ▾"}
.devfold>summary .dhead{flex:1 1 auto}
.vtext{background:var(--panel);border-radius:8px;padding:12px 16px;margin:8px 0 0;font-size:.76rem;line-height:1.5;color:var(--ink)}
.vl{white-space:pre-wrap;overflow-wrap:anywhere;padding-left:calc(var(--i,0)*1ch + 3ch);text-indent:-3ch}.vl.gap{height:.75em}
.vl.vh{font-weight:600;color:#fff}.vl.vb{font-weight:600;color:#fff}.vl b{font-weight:600;color:#fff}
.gcalls{display:flex;flex-direction:column;gap:3px;margin:6px 0 4px}.gcall{background:var(--panel);border-radius:6px;padding:4px 10px}
.gcall summary{cursor:pointer;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:baseline;font-size:.84rem;color:var(--ink)}.gcall summary b{font-weight:500}
.gn{color:var(--muted);font-size:.74rem;min-width:1.6em}.gph{font-style:italic}.garr{color:var(--muted)}
.gok{color:var(--muted);font-size:.76rem}.gno{color:#f2c14e;font-size:.8rem}.gno b{color:#f2c14e}
.gmeta{margin:6px 0 2px}.ganswer{margin-top:6px;overflow-wrap:anywhere}.ganswer b{color:var(--muted);font-weight:500;margin-right:6px}
table.fbtable tr.tl-bar{cursor:pointer}table.fbtable tr.tl-bar.on td{background:var(--panel-2)}table.fbtable tr.tl-bar.on td:first-child{color:#fff}
.fchip{display:inline-block;padding:0 8px;border-radius:4px;font-size:.74rem;border-left:3px solid var(--c);background:var(--panel-2);white-space:nowrap}
.chgs{max-width:420px}.chg{display:inline-block;background:var(--panel-2);border-radius:4px;padding:1px 7px;margin:1px 3px 1px 0;font-size:.76rem;white-space:nowrap}.chg b{font-weight:500;color:var(--muted);margin-right:4px}.chg.rej{white-space:normal}
.refs{background:var(--panel);border-radius:8px;padding:8px 12px}.cnote{margin:8px 0 0}.mkey{margin:4px 0 0}
.cmd .calias{grid-column:2/4;min-width:0}.alias{margin:2px 0}.aforms{background:var(--panel-2);border-radius:4px;padding:1px 8px;font-size:.78rem;overflow-wrap:anywhere}
.procs{display:flex;flex-direction:column;gap:4px}.proc{background:var(--panel);border-radius:6px;padding:4px 10px}.proc summary{cursor:pointer;display:flex;flex-wrap:wrap;gap:6px 12px;align-items:baseline;font-size:.86rem}
.proc summary b{font-weight:500}.pmeta{color:var(--muted)}.psteps{margin:6px 0 4px;padding-left:28px;font-size:.78rem;line-height:1.6}
table.metrics{border-collapse:collapse;margin:0}table.metrics td,table.metrics th{border-bottom:1px solid var(--line);padding:4px 10px;font-size:.8rem;text-align:left;vertical-align:top}table.metrics th{color:var(--muted);font-weight:500}
table.fmatrix{border-collapse:collapse;width:auto;margin:0}table.fmatrix td,table.fmatrix th{border-bottom:1px solid var(--line);padding:2px 3px;font-size:.76rem;text-align:center;vertical-align:bottom}
table.fmatrix th.mfam{text-align:left;font-weight:500;color:var(--ink);white-space:nowrap;padding-right:10px}table.fmatrix td.mn{color:var(--muted);padding-right:8px}
table.fmatrix th.mt{color:var(--muted);font-weight:400;height:118px;min-width:18px}table.fmatrix th.mt span{writing-mode:vertical-rl;transform:rotate(180deg);white-space:nowrap;display:inline-block}
table.fmatrix td.mr{color:var(--ink)}table.fmatrix td.mc{color:var(--muted)}table.fmatrix td.mnone{color:var(--muted);text-align:left;font-size:.74rem}.mgen{color:var(--muted);font-size:.7rem;font-weight:400}
@media(max-width:860px){.cmd{grid-template-columns:1fr}}
"""
