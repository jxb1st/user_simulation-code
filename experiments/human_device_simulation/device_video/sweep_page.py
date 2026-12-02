"""The Parameter sweeps page of the gallery: one action family, one sentence template, a different argument value per clip
(config/sweeps.yaml, device_video/sweeps.py). Per set: the template with its slot, a view switch and "play all", then the
clips side by side; under each clip the value and what the varied command changed (control angle, display text, amounts;
from the record's graph_changes) or, without a graph diff, the place and what the executor achieved; under the row, when
checks/effect_diff.json has the set (tools/effect_diff.py --save), the difference of neighbouring values' end frames."""
import json
import math
import re
from pathlib import Path

from device_video.sweeps import PREFIX, VIEWS, load_sweeps
SKIP_ATTRS = {"busy", "display", "oven_display", "hot", "cycles_started", "label", "holds", "at"}
ON = ' class="on"'


def view_words(scene):
    """The view-switch words of a set's scene: external, first-person, and hand close-up or effect close-up (catalog.view_labels)."""
    from device_video.catalog import _scene_cfg, view_labels
    return {v: lab.removesuffix(" camera") for v, lab in view_labels(_scene_cfg(scene)).items()}


def _item_index(x, sweep):
    """The position in the set of a pair element of effect_diff.json: the run id (<program id>_seed<N>) tools/effect_diff.py --save writes."""
    for k, (pid, value) in enumerate(sweep["items"]):
        if isinstance(x, str) and re.fullmatch(rf"{re.escape(pid)}_seed\d+", x):
            return k
    raise ValueError(f"effect_diff.json: pair element {x!r} is not the run id of a value of sweep {sweep['id']!r}")


def load_diffs(path, sweeps):
    """{set id: (view, threshold, [difference of values k and k+1, in item order])} from checks/effect_diff.json, the rows
    `tools/effect_diff.py --save` writes ({set, pair: [run id a, run id b], view, changed, diff, mean, threshold, ok}); view = the view the end
    frames were taken from (the effect close-up, whatever view the set shows first), threshold = the bar a pair must reach; {} when the file does
    not exist. A pair saved twice keeps its last row; a pair that is not two neighbours, an unknown view, or a set measured on two views or
    against two bars raises."""
    path = Path(path)
    if not path.exists():
        return {}
    rows = json.loads(path.read_text())
    if not isinstance(rows, list):
        raise ValueError(f"{path}: a list of rows expected")
    by_set = {sw["id"]: sw for sw in sweeps}
    last = {}                                                      # (set, pair) → its last row: a pair re-measured later supersedes the earlier row
    for r in rows:
        if r["set"] not in by_set:
            raise ValueError(f"{path}: set {r['set']!r} is not in config/sweeps.yaml")
        sw = by_set[r["set"]]
        if r["view"] not in VIEWS:
            raise ValueError(f"{path}: pair {r['pair']} of {r['set']!r} names the view {r['view']!r}; the views are {VIEWS}")
        a, b = (_item_index(x, sw) for x in r["pair"])
        if b != a + 1:
            raise ValueError(f"{path}: pair {r['pair']} of {r['set']!r} is not two neighbouring values")
        last[(r["set"], a)] = r
    out = {}
    for (_, a), r in last.items():                                 # one view and one bar among the rows that stand
        view, bar, d = out.setdefault(r["set"], (r["view"], float(r["threshold"]), {}))
        if view != r["view"]:
            raise ValueError(f"{path}: set {r['set']!r} was measured on two views ({view}, {r['view']})")
        if bar != float(r["threshold"]):
            raise ValueError(f"{path}: set {r['set']!r} was measured against two bars ({bar}, {r['threshold']})")
        d[a] = float(r["diff"])
    return {sid: (view, bar, [d[k] for k in sorted(d)]) for sid, (view, bar, d) in out.items()}


def _num(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "none"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v) if str(v) != "" else "—"          # a blank display reads as a dash


def _unit_of(node, norm, edges):
    if norm.get("unit"):
        return norm["unit"]
    for key in ("added", "changed", "removed"):
        for e in edges.get(key) or []:
            if e.get("type") == "contains" and e.get("from") == node and e.get("attrs", {}).get("unit"):
                return e["attrs"]["unit"]
    return ""


def outcome_lines(a, device=None):
    """What the command changed, a few short lines: joints in degrees (controls), openings in percent (parts), display
    texts, container totals with their unit, then the device's own fields; nothing about hands or derived flags.
    Without a graph diff: the place moved to and the executor's achieved summary."""
    from device_video.pipeline_page import achieved_short
    norm = a.get("normalized") or {}
    gc = a.get("graph_changes") or {}
    joints, displays, others = [], [], []
    for node, attrs in (gc.get("nodes") or {}).items():
        if node.endswith("_hand"):
            continue
        attrs = {k: v for k, v in attrs.items() if k not in SKIP_ATTRS and not isinstance(v[1], dict)}
        if not attrs:
            continue
        if node.startswith("display:"):
            if "text" in attrs:
                name = node.split(":", 1)[1]
                displays.append(f"display{'' if name == 'main' else ' ' + name} {_num(attrs['text'][0])} → {_num(attrs['text'][1])}")
            continue
        if "open" in attrs:
            o0, o1 = attrs["open"]
            joints.append(f"{node} open {abs(o0) * 100:.0f} → {abs(o1) * 100:.0f} %")
            attrs.pop("joint", None)
        elif "joint" in attrs:
            q0, q1 = attrs["joint"]
            line = f"{node} {math.degrees(q0):.0f}° → {math.degrees(q1):.0f}°"
            if "level" in attrs:
                line += f" · level {_num(attrs['level'][1])}"
            joints.append(line)
        for k in ("open", "joint", "level"):
            attrs.pop(k, None)
        if "total" in attrs:
            t0, t1 = attrs.pop("total")
            unit = _unit_of(node, norm, gc.get("edges") or {})
            others.append(f"{node} {_num(t0)} → {_num(t1)}{' ' + unit if unit else ''}")
        is_device = node == device or (device is None and ":" not in node and not {"joint", "open", "text", "total", "level"} & set(attrs))
        for k, (v0, v1) in attrs.items():
            others.append(f"{'' if is_device else node + ' '}{k} {_num(v0)} → {_num(v1)}")
    lines = joints + displays + others
    if lines:
        return lines
    if norm.get("place"):
        lines.append(f"→ {norm['place']}")
    ach = achieved_short(a)
    if ach and ach not in lines:
        lines.append(ach)
    return lines


def clip_html(value, a, ep, view, device=None):
    """One clip: the video in `view` (data-src-<view> / data-poster-<view> for every rendered view), the value, the outcome
    lines and the sentence; a placeholder when the value has no record (`a` None) or no videos yet."""
    from device_video.catalog import _e
    views = (ep or {}).get("views") or {}
    cap = [f"<b>{_e(value)}</b>"]
    if a is not None:
        cap += [f'<span class="oc">{_e(line)}</span>' for line in outcome_lines(a, device)]
        cap.append(f'<span class="sent">{_e(a["text"])}</span>')
    if not views:
        ph = "not recorded yet" if a is None else "not rendered yet"
        return f'<figure class="sclip novid"><div class="ph">{ph}</div><figcaption>{"".join(cap)}</figcaption></figure>'
    first = views.get(view) or next(iter(views.values()))
    data = "".join(f' data-src-{_e(v)}="{_e(views[v]["src"])}"' + (f' data-poster-{_e(v)}="{_e(views[v]["poster"])}"' if views[v].get("poster") else "")
                   for v in VIEWS if v in views)
    poster = f' poster="{_e(first["poster"])}"' if first.get("poster") else ""
    return (f'<figure class="sclip"><video controls preload="none" playsinline src="{_e(first["src"])}"{poster}{data}></video>'
            f'<figcaption>{"".join(cap)}</figcaption></figure>')


def section_html(sweep, recs, run_ids, eps, diffs=None):
    """One set: the template with its slot highlighted, the note, the view switch, the clips in one row and, with diffs ((view, bar, the
    neighbour differences) of load_diffs), one line under the row that names the measured view, defines the number, states the bar and
    marks every pair under it. recs = {program id: semantic record}, run_ids = {program id: run id},
    eps = {run id: episode with "views"}."""
    from device_video.catalog import _e
    title = _e(sweep["title"]).replace("⟨", '<span class="slot">').replace("⟩", "</span>")
    clips = []
    for pid, value in sweep["items"]:
        rec = recs.get(pid)
        a = rec["actions"][sweep["slot"]] if rec else None
        if a is not None and sweep.get("generated") and a["text"] != sweep["command"].format(v=value):      # positional ids: a stale run must not wear another value's label
            raise ValueError(f"{pid}: the recorded sentence {a['text']!r} is not {sweep['command'].format(v=value)!r}; config/sweeps.yaml changed after the bake — re-run `semantic sweeps` and bake {pid} again")
        ep = eps.get(run_ids.get(pid)) if rec else None
        clips.append(clip_html(value, a, ep, sweep["view"], (rec or {}).get("device")))
    words = view_words(sweep["scene"])
    btns = "".join(f'<button type="button" data-view="{v}"{ON if v == sweep["view"] else ""}>{words[v]}</button>' for v in VIEWS)
    note = f'<p class="small">{_e(sweep["note"])}</p>' if sweep.get("note") else ""
    if diffs:
        view, bar, values = diffs
        nums = " · ".join(f"{d:.3f}" + ("" if d >= bar else " below the bar") for d in values)
        diff = (f'<p class="small sdiff">neighbour difference ({words[view]} end frames; the share of the subject box whose pixels moved by more '
                f'than 8/255; bar {bar:.2f}): {nums}</p>')
    else:
        diff = ""
    return (f'<section class="sweep" id="sweep-{_e(sweep["id"])}"><h2>{title}</h2>{note}'
            f'<div class="svw"><span class="small">view</span>{btns}<button type="button" class="play">▶ play all</button></div>'
            f'<div class="sclips" style="--n:{len(clips)}">{"".join(clips)}</div>{diff}</section>')


def _command_family(sw):
    """The family of a set's varied command (its first value), parsed with the scene's own family set when it has one, else the generic parser."""
    from device_video.catalog import _scene_cfg
    from device_video.semantic.families import parse_action
    from device_video.semantic.family_set import load_set, parse_with
    text = sw["command"].format(v=sw["items"][0][1])
    fs = load_set(_scene_cfg(sw["scene"])["device"])
    return (parse_with(fs, text) if fs is not None else parse_action(text)).family


def page(cat, runs, eps, legend):
    """Returns (body html, tab image) of the Parameter sweeps page, or ("", None) when no set has a recorded run.
    runs = {program id: (run_dir, manifest, sequence)} of the sweep_* and reused programs; eps = {run id: episode}."""
    from device_video.catalog import _e, _semantic_record
    sweeps = load_sweeps()
    wanted = {pid for sw in sweeps for pid, _ in sw["items"]}
    recs, run_ids = {}, {}
    for pid, (run_dir, man, seq) in runs.items():
        if pid in wanted:
            recs[pid] = _semantic_record(pid, run_dir)
            run_ids[pid] = man["run_id"]
    if not recs:
        return "", None
    for sw in sweeps:                                                  # a recorded run whose sentences no longer match the set (config/sweeps.yaml
        for pid, value in sw["items"]:                                 # rewritten after the bake) is dropped: its value reads "not recorded yet"
            rec = recs.get(pid)
            if rec is None:
                continue
            acts = rec["actions"]
            ok = sw["slot"] < len(acts) and (not sw.get("generated") or acts[sw["slot"]]["text"] == sw["command"].format(v=value))
            if not ok:
                print(f"sweep page: {pid}: the recorded run's sentences differ from the current set {sw['id']} (config/sweeps.yaml changed after the bake) "
                      f"— not shown; re-run `semantic sweeps` and bake it again")
                recs.pop(pid); run_ids.pop(pid)
    from device_video.paths import load_project_config, outputs_dir
    diffs = load_diffs(outputs_dir(load_project_config()) / "checks" / "effect_diff.json", sweeps)
    body = []                                                         # the lead paragraph and the statistics tiles were removed on 2026-10-28 (user)
    tab_img = None
    for sw in sweeps:
        body.append(section_html(sw, recs, run_ids, eps, diffs.get(sw["id"])))
        if tab_img is None:
            for pid, _ in sw["items"]:
                views = (eps.get(run_ids.get(pid)) or {}).get("views") or {}
                v = views.get(sw["view"]) or next(iter(views.values()), None)
                if v and v.get("poster"):
                    tab_img = v["poster"]
                    break
    body.append(_JS)
    return "".join(body), tab_img


_JS = """<script>
document.querySelectorAll('.sweep').forEach(sec => {
  const vids = Array.from(sec.querySelectorAll('video'));
  const btns = Array.from(sec.querySelectorAll('.svw button[data-view]'));
  btns.forEach(b => b.addEventListener('click', () => {
    const v = b.dataset.view, key = v[0].toUpperCase() + v.slice(1);
    vids.forEach(x => { const s = x.dataset['src' + key]; if (!s) return; x.pause(); x.src = s; x.poster = x.dataset['poster' + key] || ''; x.load(); });
    btns.forEach(o => o.classList.toggle('on', o === b));
  }));
  const play = sec.querySelector('.svw .play');
  if (play) play.addEventListener('click', () => vids.forEach(x => { if (x.getAttribute('src')) { x.currentTime = 0; x.play(); } }));
});
</script>"""

_CSS = """
.sweep{margin-top:36px;min-width:0}.sweep h2{margin:0 0 4px;font-size:1.3rem}
.slot{display:inline-block;background:var(--panel-2);border:1px solid var(--line);border-radius:6px;padding:0 8px;color:#f2c14e;font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.9em}
.svw{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0 8px}.svw button{background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:3px 10px;font:inherit;font-size:.8rem;cursor:pointer}
.svw button.on{background:var(--panel-2);border-color:var(--muted);color:#fff}.svw button.play{margin-left:auto}
.sclips{display:grid;grid-template-columns:repeat(var(--n),minmax(220px,1fr));gap:10px;overflow-x:auto;padding-bottom:4px}
.sclip{margin:0;min-width:0}.sclip video{width:100%;aspect-ratio:16/9;background:#000;border-radius:6px;display:block}
.sclip .ph{aspect-ratio:16/9;border:1px dashed var(--line);border-radius:6px;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:.8rem}
.sclip figcaption{padding:6px 2px 0;font-size:.8rem;color:var(--ink)}.sclip figcaption b{display:block;font-size:1.05rem;font-weight:600;color:#fff}
.sdiff{margin:6px 0 0}.sclip .oc{display:block}.sclip .sent{display:block;color:var(--muted);font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.72rem;margin-top:3px;overflow-wrap:anywhere}
"""
