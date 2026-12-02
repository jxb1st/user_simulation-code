"""The human asset's action space (user, 2026-11-03): config/human_actions.yaml → the Human section of the Action space page — the
asset's facts, one row per primitive (signature, arguments, meaning, mechanism) and one clip per primitive cut from the published
runs with a media fragment (the longest step of that action, the coffee machine's runs first). The primitives are the executor's
step actions (device_video/motion.py, one act_<id> each); a device's sentence-level primitives expand into them."""
import json
from pathlib import Path

import yaml

from device_video.paths import CONFIG_DIR

GROUP_COLORS = {"gaze": "#9aa7a2", "arm": "#f2c14e", "key": "#4fc3a1", "part": "#b98cf0", "prop": "#f2784b", "time": "#8a948f"}
PREFER_DEVICE = "coffee_machine"        # the exemplar: its runs supply the example clips when they contain the action


def load_actions(path=None):
    with open(path or CONFIG_DIR / "human_actions.yaml") as f:
        return yaml.safe_load(f)


def signature(a):
    return f"{a['id']}({', '.join(next(iter(x)) for x in a['args'])})"


def _steps(run_dir):
    p = Path(run_dir) / "events.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        if e.get("type") == "step" and e.get("action") and e.get("t_start") is not None and e.get("t_end") is not None:
            out.append(e)
    return out


def examples(actions, runs, prefer=PREFER_DEVICE):
    """{primitive id: example or None}: a typical step of that action among the published runs ({pid: (run_dir, manifest)}) — the
    median-duration step of the `prefer` device's runs, or of every run when that device has none (the longest step picked the
    outliers: a 10 s cleaning hold for press, a 31 s tank fill for pour); n_steps / n_runs count every step of the action and the
    runs holding one."""
    cands, n_steps, run_ids = {}, {}, {}
    for pid, (run_dir, man) in runs.items():
        rid, dev = man["run_id"], man.get("device_id") or ""
        for s in _steps(run_dir):
            a = s["action"]
            n_steps[a] = n_steps.get(a, 0) + 1
            run_ids.setdefault(a, set()).add(rid)
            cands.setdefault(a, []).append((dev == prefer, float(s["t_end"]) - float(s["t_start"]),
                                            {"run_id": rid, "pid": pid, "step": s["id"], "t0": float(s["t_start"]), "t1": float(s["t_end"])}))
    out = {}
    for a in actions["primitives"]:
        c = cands.get(a["id"])
        if not c:
            out[a["id"]] = None
            continue
        pool = [x for x in c if x[0]] or c
        pool = sorted(pool, key=lambda x: (x[1], x[2]["run_id"], x[2]["step"]))
        out[a["id"]] = {**pool[len(pool) // 2][2], "n_steps": n_steps[a["id"]], "n_runs": len(run_ids[a["id"]])}
    return out


def section_html(actions, ex, eps):
    """The Human section: header with the asset's facts, the primitive rows (the `.cmd` rows of the device sections) and one clip per
    primitive — the example step's video opened at its time window (`#t=start,end`), captioned with the program, the step and the
    counts; a primitive without a rendered example gets a placeholder. eps = {run id: episode with "views"}."""
    from device_video.catalog import _e
    prims = actions["primitives"]
    facts = " · ".join(_e(f) for f in actions["asset"]["facts"])
    head = (f'<section class="dspace" id="space-human"><div class="dhead"><img src="catalog/stills/human.png" alt=""><div><h2>Human '
            f'<span class="mono small">human asset</span></h2><div class="small">{len(prims)} primitives · {facts}</div></div></div>')
    rows, figs, n_vid = [], [], 0
    for a in prims:
        dom = "".join(f'<div class="cph"><b>{_e(k)}</b> {_e(v)}</div>' for x in a["args"] for k, v in x.items())
        rows.append(f'<div class="cmd" style="--c:{GROUP_COLORS[a["group"]]}"><div class="cfam">{_e(a["id"].replace("_", " "))}</div>'
                    f'<div class="ctpl mono"><span>{_e(signature(a))}</span></div><div class="cdom small">{dom}<div class="cmean">{_e(a["meaning"])}</div>'
                    f'<div class="cmech">{_e(a["mechanism"].replace("_", " "))}</div></div></div>')
        e = ex.get(a["id"])
        views = ((eps.get(e["run_id"]) or {}).get("views") or {}) if e else {}
        cap = [f'<b>{_e(a["id"])}</b>']
        if e:
            cap.append(f'<span class="sent">{_e(e["pid"])} · {_e(e["step"])} · {e["t0"]:.1f}–{e["t1"]:.1f} s</span>')
            cap.append(f'<span class="setup">{e["n_steps"]} step{"s" if e["n_steps"] != 1 else ""} in {e["n_runs"]} run{"s" if e["n_runs"] != 1 else ""}</span>')
        if not views:
            figs.append(f'<figure class="hclip novid"><div class="ph">{"not rendered" if e else "no published step"}</div><figcaption>{"".join(cap)}</figcaption></figure>')
            continue
        v = views.get(a["view"]) or next(iter(views.values()))
        n_vid += 1
        poster = f' poster="{_e(v["poster"])}"' if v.get("poster") else ""
        figs.append(f'<figure class="hclip"><video controls preload="none" playsinline src="{_e(v["src"])}#t={e["t0"]:.2f},{e["t1"]:.2f}"{poster}></video>'
                    f'<figcaption>{"".join(cap)}</figcaption></figure>')
    return (head + f'<h3>Primitives</h3><div class="cmds">{"".join(rows)}</div>'
            f'<h4>One clip per primitive · {n_vid}/{len(figs)} from the published runs</h4><div class="pclips">{"".join(figs)}</div></section>')


_CSS = """
.hclip{margin:0;min-width:0}.hclip video{width:100%;aspect-ratio:16/9;background:#000;border-radius:6px;display:block}
.hclip .ph{aspect-ratio:16/9;border:1px dashed var(--line);border-radius:6px;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:.8rem}
.hclip figcaption{padding:6px 2px 0;font-size:.8rem;color:var(--ink)}
.hclip .sent{display:block;color:var(--muted);font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.72rem;margin-top:3px;overflow-wrap:anywhere}
.hclip .setup{display:block;color:var(--muted);font-size:.72rem;margin-top:2px;opacity:.75}
.cmech{font-size:.7rem;color:var(--muted);margin-top:3px}
"""
