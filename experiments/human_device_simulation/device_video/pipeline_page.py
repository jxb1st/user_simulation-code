"""The Pipeline page of the gallery (user, 2026-10-28: the semantic pipeline is the point, rendering is not): the stage flow —
the scene, then Sentence → Read → Match → Check → Apply, then one muted card for the motion and the cameras — drawn as cards with
arrows and carrying one sentence through every stage; then the example task (EXAMPLE) as a trace table, one row per sentence with
what the semantic layer made of it, over its videos; then the refused sentences of REFUSALS with the stage that stopped each. The
older exhibits (expansion table, display strip, scene graphs, press charts, filmstrip) stay in this module unused."""
import html
import json
import re
from pathlib import Path

import numpy as np

EXAMPLE = "microwave_v2_cook"
VIEWS = ("external", "ego", "detail")

REFUSALS = "fam_rejections"      # the program whose refused sentences show the stage that stopped each (page section "When a sentence cannot be done")

# (title, colour, plain-word chips = what the stage does, the one line = what it made of the example sentence "turn the dial to 2:25")
STAGES = [
    ("Sentence", "#9aa7a2", ["one line of the task", "written by hand"], "“turn the dial to 2:25”"),
    ("Read", "#f2c14e", ["which primitive", "its arguments"], "turn(the dial, to 2:25)"),
    ("Match", "#4fc3a1", ["each phrase → one thing in the scene", "left / second / nearest / in my hand", "rules, or a language model", "ambiguous or missing → refused, with the candidates"], "the dial → dial"),
    ("Check", "#b98cf0", ["the device's rules", "the current state", "quantities and settings", "cannot be done → refused with a reason"], "2:25 is on the dial → 83°"),
    ("Apply", "#f2784b", ["state change", "display and effects", "one line of feedback"], "display “P100” → “2:25”, cycle set · 7 motion steps"),
]
CHECK_LABELS = {"travel_ge_min": "travel", "contact_seen": "contact", "returns_after_release": "returns",
                "negative_no_motion": "control still", "negative_no_contact": "control no contact", "penetration_le_max": "no penetration"}
_ARROW = '<svg class="arr" viewBox="0 0 10 16" aria-hidden="true"><path d="M1 1l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2"/></svg>'
_STEP_RE = re.compile(r"^a\d+_")


def flow_html():
    from device_video.catalog import _e
    cards = []
    for i, (title, col, subs, out) in enumerate(STAGES, 1):
        chips = "".join(f"<span>{_e(s)}</span>" for s in subs)
        cards.append(f'<div class="stage" style="--c:{col}"><div class="sname"><i>{i}</i>{_e(title)}</div><div class="schips">{chips}</div><div class="swhere">{_e(out)}</div></div>')
    pre = ('<div class="stage pre" style="--c:#55605c"><div class="sname"><i>0</i>Scene</div>'
           '<div class="schips"><span>parts, keys and dials</span><span>objects and places</span><span>the device\'s rules and state</span></div>'
           '<div class="swhere">built once per device</div></div>')
    post = ('<div class="stage post" style="--c:#55605c"><div class="sname"><i>6</i>Motion and video</div>'
            '<div class="schips"><span>the hands follow the motion steps</span><span>three cameras film the run</span></div>'
            '<div class="swhere">the videos below</div></div>')
    return f'<div class="flowpre">{pre}</div><div class="flow">' + _ARROW.join(cards) + f'</div><div class="flowpost">{post}</div>'


def _t(x):
    return html.escape(str(x), quote=False)


_ARG_WORDS = {"to": "to", "by": "by", "frac": "to", "value": "to", "hold": "for", "substance": "of", "src": "from", "dst": "into"}
_ARG_ORDER = ("ref", "obj", "object", "qty", "substance", "src", "dst", "rel", "place", "back", "to", "by", "value", "frac", "hold", "times", "dur")


def read_as(a):
    """What the Read stage made of a sentence: `<b>family</b>(args)` in the sentence's own words — "turn(the dial, to 2:25)",
    "move(the bowl, into the microwave)", "pour(2/5 cup, of water, from the kettle, into the pot)"."""
    args = a.get("args") or {}
    parts, skip = [], set()
    for k in sorted(args, key=lambda k: _ARG_ORDER.index(k) if k in _ARG_ORDER else len(_ARG_ORDER)):
        v = args[k]
        if k in skip:
            continue
        if k == "rel" and "place" in args:
            parts.append(f"{v} {args['place']}"); skip.add("place")
        elif k in _ARG_WORDS:
            parts.append(f"{_ARG_WORDS[k]} {v}")
        else:
            parts.append(str(v))
    return f"<b>{_t(a['family'])}</b>({_t(', '.join(parts))})"


def step_verbs(step_ids):
    """The motion steps a sentence became, as plain verbs: a05_pull_door → pull, a07_left_back → left back, a22_turn_dial_1 → turn."""
    out = []
    for sid in step_ids:
        name = _STEP_RE.sub("", sid)
        m = re.match(r"^(left|right)_back", name)
        out.append(f"{m.group(1)} back" if m else name.split("_")[0])
    return out


def trace_table(sem, only=None):
    """One row per action sentence (user, 2026-10-28): the sentence (◆ = it satisfied a sub-goal), what it was read as, what each
    phrase matched in the scene, the check, the state change in words (the session's feedback), and the motion steps it became.
    A refused sentence is muted; the reason sits in the cell of the stage that stopped it — Read (not a sentence I know), Match
    (ambiguous or missing phrase) or Check (a rule, the state, a value) — and the later cells are empty. A sentence with its run times
    is a `.tl-bar` like the task blocks' rows. only="rejected" keeps the refused sentences alone."""
    from device_video.catalog import _marks_html, _subgoal_marks
    marks = _subgoal_marks(sem.get("progress"))
    fbs = sem.get("feedback") or []
    rows = []
    for i, a in enumerate(sem["actions"], 1):
        if only and a.get("status") != only:
            continue
        fb = fbs[i - 1] if i - 1 < len(fbs) and fbs[i - 1].get("command") == a.get("text") else {}
        ok = a.get("status") in ("succeeded", "planned")
        code, _, tail = (a.get("feedback") or "").partition(":")
        code = code.strip()
        bad_slot = next(((k, v) for k, v in (a.get("grounded") or {}).items() if not v.get("ok")), None)
        stop = None if ok else ("match" if bad_slot else ("read" if code == "unparsed" else "check"))
        message = fb.get("message") or tail.strip() or code
        # read
        if stop == "read":
            read = f'<td class="why">{_t(message)}</td>'
        else:
            read = f"<td>{read_as(a)}</td>"
        # match
        slots = []
        for k, v in (a.get("grounded") or {}).items():
            phrase = v.get("phrase") or (a.get("args") or {}).get(k, k)
            if v.get("ok"):
                slots.append(f"{_t(phrase)} → <code>{_t(v.get('entity'))}</code>")
            else:
                reason = v.get("reason") or code
                if reason == "ambiguous_reference":
                    cands = fb.get("candidates") or v.get("candidates") or []
                    why = "ambiguous: " + " or ".join(cands) if cands else "ambiguous"
                else:
                    why = reason.replace("_", " ")
                slots.append(f"{_t(phrase)} → ? {_t(why)}")
        if stop == "read":
            match = "<td>—</td>"
        elif stop == "match":
            match = f'<td class="why">{"; ".join(slots)}</td>'
        else:
            match = f"<td>{'; '.join(slots) if slots else '—'}</td>"
        # check
        if ok:
            check = '<td class="chk">ok</td>'
        elif stop == "check":
            check = f'<td class="why">refused: {_t(message)}</td>'
        else:
            check = "<td>—</td>"
        # changed, steps
        changes = fb.get("changes") or {}
        changed = f"<td>{'<br>'.join(f'{_t(k)}: {_t(v)}' for k, v in changes.items())}</td>" if ok and changes else "<td>—</td>"
        verbs = step_verbs(a.get("steps") or []) if ok else []
        steps = f"<td>{_t(' · '.join(verbs))}</td>" if verbs else "<td>—</td>"
        cls = "ok" if ok else "rej"
        timed = a.get("t_start") is not None and a.get("t_end") is not None
        attrs = f' class="{cls} tl-bar" data-seek="{a["t_start"]:.2f}" data-end="{a["t_end"]:.2f}"' if timed else f' class="{cls}"'
        rows.append(f'<tr{attrs}><td>{_t(a["text"])}{_marks_html(marks.get(i, []))}</td>{read}{match}{check}{changed}{steps}</tr>')
    if not rows:
        return ""
    head = "".join(f"<th>{c}</th>" for c in ("Sentence", "Read as", "Matched to", "Check", "Changed", "Motion steps"))
    return f'<div class="actwrap"><table class="acttable trace"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def achieved_short(a):
    """What the executor realized, in a few words (the full fields are on the device page's sentence table)."""
    from device_video.catalog import _achieved_text
    ach = a.get("achieved") or {}
    fam = a.get("family"); norm = a.get("normalized") or {}
    if a.get("status") in ("rejected", "failed") and a.get("feedback"):
        return a["feedback"]
    if fam in ("open", "close") and "opening" in ach:
        return f"opening {abs(ach['opening']) * 100:.0f} %"
    if fam == "move" and "distance_to_place_m" in ach:
        d = ach["distance_to_place_m"]
        return "at the place" if d < 0.01 else f"{d * 100:.0f} cm off the place"
    if ach.get("presses"):
        ok = sum(1 for p in ach["presses"].values() if p.get("activated")); n = len(ach["presses"])
        return ("activated ✓" if ok == 1 else "not activated ✗") if n == 1 else f"{ok}/{n} activated"
    if fam in ("turn", "set"):
        if "level" in ach:
            return f"level {ach['level']}"
        if "joint_rad" in ach:
            s = norm.get("setting")
            return f"{s} = {ach['joint_rad']:.2f} rad" if s else f"{ach['joint_rad']:.2f} rad"
    if fam == "wait" and "duration_s" in norm:
        return f"{norm['duration_s']:g} s"
    return _achieved_text(a)


def _axis_svg(total, W=420):
    tick = 5 if total <= 60 else 10
    o = [f'<svg class="xaxis" viewBox="0 0 {W} 14" xmlns="http://www.w3.org/2000/svg" font-family="system-ui,sans-serif" font-size="9">']
    for k in range(0, int(total) + 1, tick):
        xx = W * k / total
        o.append(f'<line x1="{xx:.1f}" y1="9" x2="{xx:.1f}" y2="14" stroke="#9fb0a8"/><text x="{xx:.1f}" y="8" text-anchor="{"start" if k == 0 else "middle"}" fill="#9fb0a8">{k}s</text>')
    o.append("</svg>")
    return "".join(o)


def expansion_table(acts, steps, total, W=420):
    """One row per sentence: the sentence (family · grounded target under it), its steps drawn on the run's time axis (click a
    bar to seek the videos), what was achieved."""
    from device_video.catalog import ACTION_COLORS, _e, _grounded_target
    by_id = {s["id"]: s for s in steps}
    x = lambda t: W * t / total
    rows = []
    for i, a in enumerate(acts, 1):
        segs = []
        for sid in a.get("steps", []):
            s = by_id.get(sid)
            if not s:
                continue
            x0, x1 = x(s["t_start"]), x(s["t_end"]); w = max(x1 - x0, 1.2)
            mech = s.get("mechanism", "kinematic")
            stroke = ' stroke="#f2784b" stroke-width="2"' if mech == "contact_dynamics" else (' stroke="#dfe7e3" stroke-width=".8" stroke-dasharray="3 2"' if mech == "assisted_grasp" else "")
            segs.append(f'<g class="tl-bar" data-seek="{s["t_start"]:.2f}" data-end="{s["t_end"]:.2f}"><title>{_e(sid)} · {_e(s["action"])}{" " + _e(s["hand"]) if s.get("hand") else ""} · {s["t_start"]:.1f}–{s["t_end"]:.1f} s · {_e(mech)}</title>'
                        f'<rect x="{x0:.1f}" y="2" width="{w:.1f}" height="12" rx="2" fill="{ACTION_COLORS.get(s["action"], "#888")}"{stroke}/></g>')
        svg = f'<svg class="xbar" viewBox="0 0 {W} 16" xmlns="http://www.w3.org/2000/svg"><rect x="0" y="2" width="{W}" height="12" fill="#161c1a"/>{"".join(segs)}</svg>'
        cls = {"succeeded": "ok", "planned": "ok", "rejected": "rej", "failed": "rej"}.get(a.get("status"), "")
        sub = " · ".join(v for v in (a.get("family", ""), _grounded_target(a) or "") if v)
        rows.append(f'<tr class="{cls}"><td class="mono small">{i}</td><td>{_e(a["text"])}<div class="mono small">{_e(sub)}</div></td>'
                    f'<td class="bar">{svg}<div class="small">{len(a.get("steps", []))} steps</div></td><td class="small">{_e(achieved_short(a))}</td></tr>')
    return ('<div class="actwrap"><table class="acttable expand"><thead><tr><th>#</th><th>sentence</th>'
            f'<th class="bar">steps on the run clock{_axis_svg(total, W)}</th><th>achieved</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def display_strip(cat, run_dir, rid):
    from device_video.catalog import _e, _shrink_png
    sj = Path(run_dir) / "display" / "states.json"
    if not sj.exists():
        return ""
    cells = []
    for name, d in json.loads(sj.read_text()).items():
        states = d["states"]
        for k, s in enumerate(states):
            src = Path(s["png"])
            if not src.exists():
                continue
            dst = cat / "pipeline" / f"{rid}_{name}_{k:02d}.png"
            _shrink_png(src, dst, 240)
            t_end = states[k + 1]["t"] if k + 1 < len(states) else s["t"] + 1.0
            cells.append(f'<figure class="dstate tl-bar" data-seek="{s["t"]:.2f}" data-end="{t_end:.2f}"><img src="catalog/pipeline/{dst.name}" alt="{_e(s["text"])}">'
                         f'<figcaption>{s["t"]:.1f} s</figcaption></figure>')
    return f'<div class="actwrap"><div class="dstrip">{"".join(cells)}</div></div>' if cells else ""


def press_chart(run_dir, sid, measured):
    """Key travel over the press window: the fingertip on the key (solid) against the offset control (dashed), the activation
    threshold, the key's full travel and the measured activation / release instants."""
    from device_video.catalog import _e
    pdir = Path(run_dir) / "physics" / sid
    if not (pdir / "state.npz").exists():
        return ""
    s = json.loads((pdir / "summary.json").read_text())
    pos = np.load(pdir / "state.npz")
    neg = np.load(pdir / "negative" / "state.npz") if (pdir / "negative" / "state.npz").exists() else None
    t0, t1 = s["interval_s"]; w0, w1 = t0 - 0.3, t1 + 0.4
    sel = (pos["t"] >= w0) & (pos["t"] <= w1)
    t = pos["t"][sel]; q = pos["q"][sel] * 1e3
    act = s["thresholds"]["activation_m"] * 1e3; rng = s["params"]["range_m"][1] * 1e3
    W, H, L, B, T, R = 320, 150, 36, 24, 12, 10
    ymax = max(rng, float(q.max()) * 1.1, 0.1)
    X = lambda tt: L + (W - L - R) * (tt - w0) / (w1 - w0)
    Y = lambda v: T + (H - T - B) * (1 - v / ymax)
    pts = lambda arr: " ".join(f"{X(tt):.1f},{Y(v):.1f}" for tt, v in zip(t, arr))
    o = [f'<svg class="pchart" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="system-ui,sans-serif" font-size="9">',
         f'<rect x="{X(t0):.1f}" y="{T}" width="{X(t1) - X(t0):.1f}" height="{H - T - B}" fill="#2d3231"/>',
         f'<line x1="{L}" y1="{Y(0):.1f}" x2="{W - R}" y2="{Y(0):.1f}" stroke="#9fb0a8" stroke-width=".6"/>',
         f'<line x1="{L}" y1="{Y(act):.1f}" x2="{W - R}" y2="{Y(act):.1f}" stroke="#f2784b" stroke-dasharray="4 3" stroke-width=".8"/>',
         f'<text x="{W - R}" y="{Y(act) - 3:.1f}" text-anchor="end" fill="#f2784b">activation {act:g} mm</text>',
         f'<line x1="{L}" y1="{Y(rng):.1f}" x2="{W - R}" y2="{Y(rng):.1f}" stroke="#55605c" stroke-dasharray="2 3" stroke-width=".8"/>',
         f'<text x="{W - R}" y="{Y(rng) - 3:.1f}" text-anchor="end" fill="#9fb0a8">full travel {rng:g} mm</text>',
         f'<text x="{L - 4}" y="{Y(0) + 3:.1f}" text-anchor="end" fill="#9fb0a8">0</text><text x="{L - 4}" y="{Y(ymax) + 8:.1f}" text-anchor="end" fill="#9fb0a8">{ymax:.1f}</text>',
         f'<text x="{L - 4}" y="{(Y(0) + Y(ymax)) / 2:.1f}" text-anchor="end" fill="#9fb0a8">mm</text>',
         f'<text x="{X(t0):.1f}" y="{H - 10}" text-anchor="middle" fill="#9fb0a8">{t0:.1f} s</text><text x="{X(t1):.1f}" y="{H - 10}" text-anchor="middle" fill="#9fb0a8">{t1:.1f} s</text>',
         f'<text x="{(X(t0) + X(t1)) / 2:.1f}" y="{T + 9}" text-anchor="middle" fill="#9fb0a8">press window</text>']
    if neg is not None:
        o.append(f'<polyline points="{pts(neg["q"][sel] * 1e3)}" fill="none" stroke="#dfe7e3" stroke-width="1.2" stroke-dasharray="4 3"/>')
    o.append(f'<polyline points="{pts(q)}" fill="none" stroke="#f2784b" stroke-width="2"/>')
    for m in measured:
        if m.get("step") != sid or m["type"] not in ("button_activated", "button_released"):
            continue
        xm, ym = X(m["t"]), Y(m.get("q_m", 0) * 1e3)
        if m["type"] == "button_activated":
            o.append(f'<g><title>activated @ {m["t"]:.2f} s</title><polygon points="{xm:.1f},{ym - 6:.1f} {xm + 6:.1f},{ym:.1f} {xm:.1f},{ym + 6:.1f} {xm - 6:.1f},{ym:.1f}" fill="#f2784b" stroke="#0f1412"/></g>')
        else:
            o.append(f'<g><title>released @ {m["t"]:.2f} s</title><circle cx="{xm:.1f}" cy="{ym:.1f}" r="4" fill="#f2784b" stroke="#0f1412"/></g>')
    o.append("</svg>")
    checks = "".join(f'<span class="chk {"ok" if v else "bad"}">{"✓" if v else "✗"} {_e(CHECK_LABELS.get(k, k))}</span>' for k, v in s["checks"].items())
    force = s.get("positive", {}).get("max_contact_force_n")
    return (f'<div class="pcard"><div class="name mono small">{_e(s["part"])} · {_e(sid)}</div>{"".join(o)}'
            f'<div class="chks">{checks}</div><div class="small">solid: fingertip on the key · dashed: offset control · peak {force:.1f} N</div></div>')


def filmstrip(cat, run_dir, rid, acts, fps):
    from device_video.catalog import _frame, _thumb
    cols = []
    for i, a in enumerate(acts, 1):
        t_end = a.get("achieved", {}).get("t_end_s")
        if t_end is None:
            continue
        t = max(t_end - 0.15, 0.0)
        imgs = []
        for v in VIEWS:
            src = _frame(run_dir, v, t, fps)
            if src.exists():
                dst = cat / "pipeline" / f"{rid}_s{i:02d}_{v}.jpg"
                _thumb(src, dst, 256)
                imgs.append(f'<img src="catalog/pipeline/{dst.name}" alt="">')
        if imgs:
            cols.append(f'<figure class="fcol tl-bar" data-seek="{t:.2f}"><figcaption>{i} · {t:.1f} s</figcaption>{"".join(imgs)}</figure>')
    if not cols:
        return ""
    return ('<div class="actwrap"><div class="film"><div class="flab"><b>sentence</b><span>external</span><span>first-person</span><span>hand close-up</span></div>'
            f'{"".join(cols)}</div></div>')


def tab_png(dst):
    """Tab thumbnail: the five stage boxes with arrows, in the stage colours."""
    from PIL import Image, ImageDraw
    W, H = 352, 264
    im = Image.new("RGB", (W, H), (42, 49, 48)); d = ImageDraw.Draw(im)
    cols = [tuple(int(c[j:j + 2], 16) for j in (1, 3, 5)) for _, c, *_ in STAGES]
    n = len(cols); bw, bh, m = 46, 70, 18
    gap = (W - 2 * m - n * bw) / (n - 1)
    for i, c in enumerate(cols):
        x0 = m + i * (bw + gap); y0 = H / 2 - bh / 2
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=9, fill=c)
        if i < n - 1:
            ax = x0 + bw + gap / 2; ay = H / 2
            d.polygon([(ax - 6, ay - 7), (ax + 6, ay), (ax - 6, ay + 7)], fill=(158, 166, 162))
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "PNG", optimize=True)


# ---- the scene graph drawn: nodes as boxes in four columns (parts · controls · displays | device | objects | regions · hands · substances),
#      every edge a labelled line; `against` an earlier graph marks what differs in orange.
KIND_COL = {"part": 0, "display": 0, "control": 0, "device": 1, "object": 2, "container": 2, "region": 3, "hand": 3, "substance": 3}
KIND_COLORS = {"device": "#f2c14e", "part": "#b98cf0", "control": "#b98cf0", "display": "#b98cf0", "object": "#4fc3a1", "container": "#4fc3a1",
               "region": "#9aa7a2", "hand": "#9aa7a2", "substance": "#9aa7a2", "home": "#9aa7a2"}
_COLW = (150, 176, 150, 150)
_GAP, _LH, _X0 = 70, 11, 8


def _val(v):
    """An attribute value as the graph prints it (the sub-goal language's literals: true / false / none, numbers as written, strings quoted)."""
    from device_video.semantic.subgoals import _lit
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k} {_val(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(_val(x) for x in v) + "]"
    return _lit(v)


def _attr_lines(attrs):
    """One line per attribute; a container's amounts carry its unit."""
    unit = attrs.get("unit")
    return [(k, f"{k} {_val(v)}" + (f" {unit}" if unit and k in ("capacity", "total") and isinstance(v, (int, float)) else ""))
            for k, v in attrs.items() if k != "unit"]


def _edge_text(e):
    return f"{e['type']}({e['from']}, {e['to']})"


def _t(x):
    """Escape for text content (SVG text, table cells): quotes stay quotes."""
    return html.escape(str(x), quote=False)


def _boxes(graph, changed_nodes):
    """[(column, node id, kind, [(hot, line)])] in drawing order; controls at rest fold into one box that names the moved ones."""
    nodes = graph["nodes"]
    order = {k: i for i, k in enumerate(("part", "display", "control", "device", "object", "container", "region", "hand", "substance"))}
    out, controls = [], []
    for nid, n in sorted(nodes.items(), key=lambda kv: (order.get(kv[1]["kind"], 9), kv[0])):
        kind = n["kind"]
        if kind == "control":
            controls.append((nid, n["attrs"]))
            continue
        hot = changed_nodes.get(nid, {})
        out.append((KIND_COL[kind], nid, kind, [(k in hot, line) for k, line in _attr_lines(n["attrs"])]))
    if controls:
        moved = []
        for nid, a in controls:
            if a.get("joint", 0) or a.get("level", 0) or nid in changed_nodes:
                parts = [f"joint {_val(a['joint'])}"] + ([f"level {_val(a['level'])}"] if "level" in a else [])
                moved.append((nid in changed_nodes, f"{nid} " + " · ".join(parts)))
        out.append((0, f"{len(controls)} controls", "control", moved or [(False, "all at rest")]))
    if any(e["to"] == "home" for e in graph["edges"]):
        out.append((3, "home", "home", []))
    return out


def graph_svg(graph, against=None):
    from device_video.catalog import _e
    from device_video.semantic.scene_graph import diff
    d = diff(against, graph) if against is not None else {"nodes": {}, "edges": {"added": [], "changed": []}}
    hot_edges = {(e["type"], e["from"], e["to"]) for e in d["edges"]["added"] + d["edges"]["changed"]}
    cols = [[] for _ in _COLW]
    pos = {}                                                           # node id → (x, y, w, h)
    for col, nid, kind, lines in _boxes(graph, d["nodes"]):
        h = 18 + _LH * len(lines) + (4 if lines else 0)
        x = _X0 + sum(_COLW[:col]) + _GAP * col
        y = 8 + sum(b[3] for b in cols[col]) + 8 * len(cols[col])
        cols[col].append((nid, kind, lines, h))
        pos[nid] = (x, y, _COLW[col], h)
    H = max((8 + sum(b[3] for b in c) + 8 * len(c)) for c in cols) + 8
    W = _X0 * 2 + sum(_COLW) + _GAP * (len(_COLW) - 1)
    o = [f'<svg class="sgraph" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="system-ui,sans-serif" font-size="10">']
    gap_used = {}                                                      # column gap → edges routed through it (each gets its own lane)
    for e in graph["edges"]:
        if e["from"] not in pos or e["to"] not in pos:
            raise KeyError(f"edge {_edge_text(e)} names a node that is not drawn")
        (x0, y0, w0, h0), (x1, y1, w1, h1) = pos[e["from"]], pos[e["to"]]
        hot = (e["type"], e["from"], e["to"]) in hot_edges
        label = e["type"] + (f" {_val(e['attrs']['amount'])} {e['attrs'].get('unit', '')}".rstrip() if "amount" in e["attrs"] else "")
        col = "#f2784b" if hot else "#9fb0a8"
        ay, by = y0 + h0 / 2, y1 + h1 / 2
        if x1 > x0:                                                    # left → right: out of the source's right side, an elbow in the gap, into the target's left side
            ax, bx = x0 + w0, x1
            lane = gap_used[x1] = gap_used.get(x1, -1) + 1
            xm = x1 - _GAP / 2 + ((lane % 5) - 2) * 7
            d = f"M{ax:.1f} {ay:.1f}H{xm:.1f}V{by:.1f}H{bx:.1f}"
            lx, ly = (xm, (ay + by) / 2 + 3) if abs(ay - by) > 14 else ((ax + bx) / 2, ay - 3)
        else:                                                          # anything else: centre to centre
            ax, bx = x0 + w0 / 2, x1 + w1 / 2
            d = f"M{ax:.1f} {ay:.1f}L{bx:.1f} {by:.1f}"
            lx, ly = (ax + bx) / 2, (ay + by) / 2 - 3
        o.append(f'<g class="ge{" hot" if hot else ""}"><title>{_t(_edge_text(e))}</title>'
                 f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{2 if hot else 1.2}"/>'
                 f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="2.6" fill="{col}"/>'
                 f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" fill="#dfe7e3" stroke="#0f1412" stroke-width="3" paint-order="stroke">{_t(label)}</text></g>')
    for c in cols:
        for nid, kind, lines, h in c:
            x, y, w, _ = pos[nid]
            o.append(f'<g class="gnode"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="#161c1a" stroke="#55605c"/>'
                     f'<rect x="{x}" y="{y}" width="3" height="{h}" rx="1.5" fill="{KIND_COLORS[kind]}"/>'
                     f'<text x="{x + 9}" y="{y + 12}" font-size="11" font-weight="600" fill="#dfe7e3">{_t(nid)}</text>')
            for k, (hot, line) in enumerate(lines):
                o.append(f'<text x="{x + 9}" y="{y + 24 + _LH * k}" fill="{"#f2784b" if hot else "#9fb0a8"}" class="ga{" hot" if hot else ""}">{_t(line)}</text>')
            o.append("</g>")
    o.append("</svg>")
    return "".join(o)


def changes_table(sem):
    """One row per command: what it changed in the scene graph — node attributes old → new, edges added (+), removed (−) and changed (~);
    ◆ where a sub-goal became true."""
    from device_video.catalog import _e, _marks_html, _subgoal_marks
    marks = _subgoal_marks(sem.get("progress"))
    rows = []
    for i, a in enumerate(sem["actions"], 1):
        ch = a.get("graph_changes") or {"nodes": {}, "edges": {"added": [], "removed": [], "changed": []}}
        attrs = [f"{nid}.{k} {_val(o)} → {_val(n)}" for nid, dd in ch["nodes"].items() for k, (o, n) in dd.items()]
        edges = ([f"+ {_edge_text(e)}" for e in ch["edges"]["added"]] + [f"− {_edge_text(e)}" for e in ch["edges"]["removed"]] +
                 [f"~ {_edge_text(e)} " + ", ".join(f"{k} {_val(o)} → {_val(n)}" for k, (o, n) in e["attrs"].items()) for e in ch["edges"]["changed"]])
        cls = {"succeeded": "ok", "planned": "ok", "rejected": "rej", "failed": "rej"}.get(a.get("status"), "")
        rows.append(f'<tr class="{cls}"><td class="mono small">{i}</td><td>{_e(a["text"])}{_marks_html(marks.get(i, []))}</td>'
                    f'<td class="mono small">{"<br>".join(_t(x) for x in attrs) or "—"}</td><td class="mono small">{"<br>".join(_t(x) for x in edges) or "—"}</td></tr>')
    return ('<div class="actwrap"><table class="acttable changes"><thead><tr><th>#</th><th>sentence</th><th>node attributes · old → new</th><th>edges · + added · − removed · ~ changed</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def graph_block(sem):
    """The graph before the first command and after the last one (differences in orange), the kind key, then the per-command change table."""
    g0, g1 = sem["scene_graph"]["initial"], sem["scene_graph"]["final"]
    figs = (f'<figure class="gfig"><figcaption>before the first command · {g0["t"]:.1f} s</figcaption>{graph_svg(g0)}</figure>'
            f'<figure class="gfig"><figcaption>after the last command · {g1["t"]:.1f} s · what differs in orange</figcaption>{graph_svg(g1, against=g0)}</figure>')
    key = ('<div class="gkey small"><span style="--c:#f2c14e">device</span><span style="--c:#b98cf0">parts · controls · displays</span>'
           '<span style="--c:#4fc3a1">objects · containers</span><span style="--c:#9aa7a2">regions · hands · substances · home</span>'
           '<span class="nokey">lines: at · held_by · contains (amount) · locked_in</span></div>')
    return f'<div class="graphs">{figs}</div>{key}<p class="small">What each command changed in the graph · ◆ a sub-goal became true there.</p>{changes_table(sem)}'


def page(cat, runs, eps, sequences, goals, legend):
    """Returns (body html, tab image path) of the Pipeline page (user, 2026-10-28: the semantic pipeline, plain words, one example):
    one lead sentence, the stage figure, the example task as a trace table over its goal and videos, and the refused sentences of
    REFUSALS with the stage that stopped each. `runs` = {task id: (run_dir, manifest)} of the recorded task runs."""
    from device_video.catalog import _e, _semantic_record, _task_block
    tab = cat / "stills" / "pipeline.png"
    tab_png(tab)
    body = ['<p class="lead">A task is a list of sentences. Each one is read into a primitive, its phrases are matched to things in the '
            'scene, the device\'s rules decide whether it can be done, and it becomes a state change and motion steps.</p>', flow_html()]
    if EXAMPLE in runs:
        run_dir, man = runs[EXAMPLE]
        ep = eps.get(man["run_id"])
        sem = _semantic_record(EXAMPLE, run_dir)
        block = _task_block(EXAMPLE, sequences[EXAMPLE], goals[EXAMPLE], run_dir, man, ep, cat, progress=sem.get("progress"))
        block = block.replace('<p class="goal small"', trace_table(sem) + '<p class="goal small"', 1)
        body.append(f'<h2>Example · cook a bowl in the microwave</h2>{block}')
    refused = trace_table(_semantic_record(REFUSALS, runs[REFUSALS][0] if REFUSALS in runs else None), only="rejected")
    if refused:
        body.append(f'<h2>When a sentence cannot be done</h2>{refused}')
    return "".join(body), f"catalog/stills/{tab.name}"


_CSS = """
.flowpre{margin:12px 0 6px}.flowpost{margin:0 0 8px}.flow{display:flex;gap:6px;align-items:stretch;margin:0 0 6px}
.stage{flex:1 1 0;min-width:0;background:var(--panel);border-radius:10px;border-top:4px solid var(--c);padding:10px 12px 12px;display:flex;flex-direction:column}
.stage.pre{border-top-color:transparent;border-left:4px solid var(--c);flex-direction:row;flex-wrap:wrap;gap:4px 18px;align-items:center}
.stage.post{border-top-color:transparent;border-left:4px solid var(--c);flex-direction:row;flex-wrap:wrap;gap:4px 18px;align-items:center;opacity:.6}\n.stage.pre .schips,.stage.pre .sout,.stage.pre .swhere,.stage.post .schips,.stage.post .swhere{margin:0}\ntable.trace th{text-align:left;font-weight:500;font-size:.72rem;color:var(--muted);padding:4px 8px;white-space:nowrap}table.trace td{vertical-align:top;font-size:.8rem}\ntable.trace td:first-child{min-width:13em}table.trace td:nth-child(4),table.trace td:nth-child(5){min-width:12em}table.acttable tr.rej td.why{color:#f2784b}table.trace td:last-child{color:var(--muted)}table.trace code{font-size:.76rem;background:var(--panel-2);padding:0 4px;border-radius:3px}
.flow .arr{flex:none;width:10px;height:16px;align-self:center;color:var(--muted)}
.sname{font-weight:600}.sname i{font-style:normal;display:inline-block;min-width:1.4em;height:1.4em;line-height:1.4em;text-align:center;border-radius:50%;background:var(--c);color:#0f1412;font-size:.78rem;margin-right:8px;font-weight:700}
.schips{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0}.schips span{background:var(--panel-2);border-left:3px solid var(--c);padding:1px 7px;border-radius:4px;font-size:.74rem;color:var(--ink)}
.sout{font-size:.72rem;color:var(--muted);margin:4px 0 0}.swhere{font-size:.76rem;color:var(--ink);margin-top:6px}
.sstop{font-size:.74rem;color:var(--muted);margin-top:auto;padding-top:8px}.sstop b{color:#f2784b;font-weight:600}
table.expand td.bar,table.expand th.bar{min-width:340px;width:46%}table.expand .xbar{width:100%;height:auto;display:block}table.expand .xaxis{width:100%;height:auto;display:block;margin-top:2px}
table.expand td.bar .small{font-size:.7rem}table.expand td:nth-child(2){min-width:220px}
.dstrip{display:flex;gap:6px;min-width:max-content;padding:2px 0}.dstate{margin:0;width:120px;cursor:pointer}.dstate img{width:100%;display:block;border-radius:4px;background:#000}.dstate figcaption{font-size:.7rem;color:var(--muted);text-align:center;padding-top:2px}
.dstate.on img{outline:2px solid #fff}
.graphs{display:grid;gap:10px}.gfig{margin:0;background:var(--panel-2);border-radius:10px;padding:8px;min-width:0;overflow-x:auto}.gfig svg{width:100%;min-width:640px;height:auto;display:block}.gfig figcaption{font-size:.76rem;color:var(--muted);padding:0 0 6px}
.gkey{display:flex;flex-wrap:wrap;gap:4px 14px;margin:6px 0 8px}.gkey span:not(.nokey)::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--c);margin-right:5px;vertical-align:-1px}
table.changes td:nth-child(2){min-width:200px}table.changes td.mono{white-space:nowrap}
.pcharts{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}.pcard{background:var(--panel-2);border-radius:10px;padding:8px 10px}.pchart{width:100%;height:auto;display:block;margin:4px 0}
.chks{display:flex;flex-wrap:wrap;gap:4px;margin:4px 0}.chk{font-size:.72rem;padding:1px 7px;border-radius:4px;background:var(--panel);color:var(--ink)}.chk.bad{color:#f2784b}
.film{display:flex;gap:4px;min-width:max-content;padding:2px 0}.fcol{margin:0;width:160px;display:flex;flex-direction:column;gap:3px;cursor:pointer}.fcol img{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:4px;background:#000;display:block}
.fcol figcaption,.flab b{font-size:.72rem;color:var(--muted);text-align:center;height:20px;line-height:20px;font-weight:500}.flab{display:flex;flex-direction:column;gap:3px;width:84px;font-size:.72rem;color:var(--muted)}.flab span{height:90px;display:flex;align-items:center}
.fcol.on img{outline:2px solid #fff}
@media(max-width:860px){.flow{flex-direction:column}.flow .arr{transform:rotate(90deg)}}
"""
