"""Builds page/allen_espresso_room/ (the experiment's site): the station, the coverage tables, the manual's tasks each with its simulated
video, the real Linea videos (YouTube embeds) each beside our re-enactment with the steps aligned in time. Adapted from
coffee_manual_coverage/page/build_site.py (2026-12-03). Material only; no prose sections.

    python experiments/allen_espresso_room/page/build_site.py
"""
import collections, html, json, pathlib, re, shutil
import yaml

EXP = pathlib.Path(__file__).resolve().parents[1]
ROOT = EXP.parents[1]
PAGE_DIR = EXP / "page"
OUT = ROOT / "page" / "allen_espresso_room"
TEMPLATE = ROOT / "page" / "interactive_model_panel" / "experiment-template"
STEPS = ROOT / "outputs" / "allen_espresso_room" / "steps"
REENACT = ROOT / "outputs" / "allen_espresso_room" / "reenact"
REENACT_CFG = EXP / "config" / "reenact.yaml"
RUNS = ROOT / "outputs" / "human_device_simulation" / "runs"                 # real_<slug>_seed37/semantic.json: t_start / t_end per sentence
SIM_ASSETS = OUT / "assets"                                                 # reenact/real_<slug>_<view>.mp4, manual/manual_<task>_<view>.mp4 (tools/encode_videos.sh)
MARK = {"covered": "✓", "mechanism": "≈", "gap": "✗", "out": "–"}
VIEW_WORDS = {"ego": "first-person camera", "front": "front close-up camera", "external": "external camera"}
GROUP_WORDS = {"tutorial": "The official tutorials", "overview": "Overview", "settings": "Settings", "espresso": "Espresso", "milk": "Milk", "cleaning": "Care and cleaning"}
KIND_WORDS = {"prepare": "preparation", "setting": "setting", "drink": "drink", "care": "care", "repair": "repair"}


def esc(s):
    return html.escape(str(s), quote=False)


def secs(t):
    parts = [int(x) for x in t.split(":")]
    return parts[0] * 60 + parts[1] if len(parts) == 2 else parts[0] * 3600 + parts[1] * 60 + parts[2]


def load():
    ct = yaml.safe_load((PAGE_DIR / "content.yaml").read_text())
    videos = yaml.safe_load((EXP / "config" / "videos.yaml").read_text())["videos"]
    manual = yaml.safe_load((EXP / "config" / "manual_tasks.yaml").read_text())
    mapping = yaml.safe_load((EXP / "coverage" / "mapping.yaml").read_text())
    slugs = {vid: c["slug"] for vid, c in yaml.safe_load(REENACT_CFG.read_text())["videos"].items()} if REENACT_CFG.exists() else {}
    for v in videos:
        v["steps"] = json.loads((STEPS / f"{v['id']}.json").read_text())["steps"]
        v["map"] = {n: (st, tx) for n, st, tx in mapping["videos"][v["id"]]}
        v["counts"] = collections.Counter(st for st, _ in v["map"].values())
        v["run"] = None
        rj = REENACT / f"real_{slugs.get(v['id'], '')}.json"
        if rj.exists():                                                       # step 3: the program that re-enacts the video, run on the CPU
            run = json.loads(rj.read_text())
            by_step = collections.defaultdict(list)
            for a in run["actions"]:
                by_step[a["step"]].append(a)
            v["run"] = {"ok": run["ok"], "rejected": run["rejected"], "n": len(run["actions"]), "by_step": by_step, "program": run["program"]}
            v["sim"] = sim_timing(f"real_{slugs[v['id']]}", run["actions"], "reenact")
    for t in manual["tasks"]:                                                 # the manual's tasks: the program, its sentences and the baked clock
        t["run"] = manual_run(t["id"])
    return ct, videos, manual, mapping


def manual_run(tid):
    """The manual task's program run (coverage/manual_programs.py run) and, once baked, its sentences' clock and the page asset."""
    rec = ROOT / "outputs" / "allen_espresso_room" / "manual" / f"{tid}.json"
    if not rec.exists():
        return None
    r = json.loads(rec.read_text())
    out = {"accepted": r["accepted"], "total": r["total"], "rejected": r["rejected"], "sentences": None, "total_s": None, "views": {}}
    sem = RUNS / f"manual_{tid}_seed37" / "semantic.json"
    if sem.exists():
        acts = json.loads(sem.read_text())["actions"]
        out["sentences"] = [(a["text"], a.get("t_start"), a.get("t_end"), a["status"]) for a in acts]
        man = sem.parent / "manifest.json"
        out["total_s"] = json.loads(man.read_text())["timing"]["total_s"] if man.exists() else None
        out["views"] = {v: f"assets/manual/manual_{tid}_{v}.mp4" for v in ("ego", "front", "external") if (SIM_ASSETS / "manual" / f"manual_{tid}_{v}.mp4").exists()}
    return out


def sim_timing(stem, actions, kind):
    """The baked run's clock for every real step (seconds into our video: the strided video keeps the bake's wall clock), and the page
    asset if it has been encoded. None before the bake. `stem` = real_<slug>, `kind` = the assets subfolder."""
    sem = RUNS / f"{stem}_seed37" / "semantic.json"
    if not sem.exists():
        return None
    rec = json.loads(sem.read_text())
    ran = rec["actions"]
    if len(ran) != len(actions) or any(a["text"] != b["action"] for a, b in zip(ran, actions)):
        raise ValueError(f"{stem}: the baked run's sentences differ from the re-enactment record (re-run coverage.reenact run, or re-bake)")
    spans = {}
    for a, b in zip(ran, actions):
        if b["step"] is None or a["status"] not in ("succeeded", "planned") or "t_start" not in a:   # no span: bridging, or a no-op
            continue                                                                                   # ("already in its place")
        t0, t1 = spans.get(b["step"], (a["t_start"], a["t_end"]))
        spans[b["step"]] = (min(t0, a["t_start"]), max(t1, a["t_end"]))
    total = json.loads((sem.parent / "manifest.json").read_text())["timing"]["total_s"] if (sem.parent / "manifest.json").exists() else None
    views = {v: f"assets/{kind}/{stem}_{v}.mp4" for v in ("ego", "front", "external") if (SIM_ASSETS / kind / f"{stem}_{v}.mp4").exists()}
    return {"spans": spans, "total_s": total, "mp4": views.get("ego") or views.get("front") or views.get("external"), "views": views, "slug": stem}


def mmss(t):
    t = int(round(t)); return f"{t // 60}:{t % 60:02d}"


def header(ct, status):
    label = {"completed": "Completed", "in-progress": "In progress"}[status]
    spans = "".join(f"\n      <span>{esc(s)}</span>" for s in ct["header_spans"])
    return f"""  <header class="exp-header">
    <aside class="note">
      <span class="status {status}">{label}</span>
      <time datetime="{ct['date']}">{ct['date_words']}</time>{spans}
    </aside>
    <h1>{esc(ct['title'])}</h1>
    <p class="exp-summary">{esc(ct['finding'])}</p>
  </header>"""


def station_section(ct):
    rows = "".join(f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in ct["station_table"])
    figs = "".join(f'<figure class="still"><img src="assets/{f}" alt="{esc(cap)}" loading="lazy"><figcaption>{esc(cap)}</figcaption></figure>' for f, cap in ct["station_figures"])
    return f"""  <section class="exp-section" id="station">
    <h2>The station</h2>
    <p class="legend">{esc(ct['station_text'])}</p>
    <div class="stills">{figs}</div>
    <table class="results"><thead><tr><th>part</th><th>in the simulation</th></tr></thead><tbody>{rows}</tbody></table>
  </section>"""


def legend():
    return ('<p class="legend"><span class="mark covered">✓</span> covered: one of our sentences does the same (checked by hand against the action space and the device logic; the sentences are executed, step for step, when each video is re-enacted in step 3) · '
            '<span class="mark mechanism">≈</span> mechanism: done, but the machine or the hands work differently · '
            '<span class="mark gap">✗</span> gap: nothing in the simulation does it · '
            '<span class="mark out">–</span> out: not an interaction to simulate. Coverage = (✓ + ≈) / (steps − out).</p>')


def coverage_section(ct, videos, manual, mapping):
    gaps = mapping["gaps"]
    rows, tot = [], collections.Counter()
    gap_count, gap_videos = collections.Counter(), collections.defaultdict(set)
    for v in videos:
        c = v["counts"]; tot.update(c)
        for st, tx in v["map"].values():
            if st == "gap":
                gap_count[tx] += 1; gap_videos[tx].add(v["id"])
        denom = len(v["steps"]) - c["out"]
        rows.append(f"<tr><td><a href=\"#v-{v['id']}\">{esc(v['title'])}</a></td><td>{esc(v['channel'])}</td><td class=\"num\">{len(v['steps'])}</td>"
                    f"<td class=\"num\">{c['covered']}</td><td class=\"num\">{c['mechanism']}</td><td class=\"num\">{c['gap']}</td><td class=\"num\">{c['out']}</td>"
                    f"<td class=\"num\">{(c['covered'] + c['mechanism']) / denom:.0%}</td></tr>")
    n = sum(tot.values()); denom = n - tot["out"]
    rows.append(f"<tr><th>all {len(videos)} videos</th><th></th><th class=\"num\">{n}</th><th class=\"num\">{tot['covered']}</th><th class=\"num\">{tot['mechanism']}</th>"
                f"<th class=\"num\">{tot['gap']}</th><th class=\"num\">{tot['out']}</th><th class=\"num\">{(tot['covered'] + tot['mechanism']) / denom:.0%}</th></tr>")
    per_video = ("<table class=\"results\"><thead><tr><th>video</th><th>channel</th><th>steps</th><th>✓</th><th>≈</th><th>✗</th><th>–</th><th>coverage</th></tr></thead>"
                 f"<tbody>{''.join(rows)}</tbody></table>")
    grows = "".join(f"<tr><td>{esc(g)}</td><td class=\"num\">{k}</td><td class=\"num\">{len(gap_videos[g])}</td><td>{esc(gaps[g])}</td></tr>" for g, k in gap_count.most_common())
    gap_table = f"<table class=\"results\"><thead><tr><th>gap</th><th>steps</th><th>videos</th><th>what is missing</th></tr></thead><tbody>{grows}</tbody></table>"
    mc = collections.Counter(mapping["manual"][t["id"]]["status"] for t in manual["tasks"])
    k = len(manual["tasks"]) - mc["out"]
    mrows = "".join(f"<tr><td>{esc(s)}</td><td class=\"num\">{mc[s]}</td></tr>" for s in ("covered", "mechanism", "gap", "out"))
    manual_table = (f"<table class=\"results\"><thead><tr><th>manual tasks ({len(manual['tasks'])})</th><th>count</th></tr></thead><tbody>{mrows}"
                    f"<tr><th>covered + mechanism</th><th class=\"num\">{(mc['covered'] + mc['mechanism']) / k:.0%} of {k} in scope</th></tr></tbody></table>")
    stats = {"n_steps": n, "n_gap": tot["gap"], "n_gaps": len(gap_count), "pct_steps": f"{(tot['covered'] + tot['mechanism']) / denom:.0%}",
             "pct_tasks": f"{(mc['covered'] + mc['mechanism']) / k:.0%}"}
    sec = f"""  <section class="exp-section" id="coverage">
    <h2>Coverage</h2>
    <p class="legend">Simulator as of {esc(ct['simulator_state'])}.</p>
    {legend()}
    <h3>Real steps, per video</h3>
    {per_video}
    <h3>Gaps, largest first</h3>
    {gap_table}
    <h3>The manual's tasks</h3>
    {manual_table}
    <h3>The videos re-enacted on the CPU</h3>
    {reenact_table(videos)}
  </section>"""
    return sec, stats


def reenact_table(videos):
    """Step 3: each video's program (the mapping's sentences plus the bridging ones) run through the simulator's session, sentence by
    sentence; accepted = the simulator did it, rejected = it refused. The lines under each step say what ran."""
    rows, n_all = [], [0, 0, 0, 0]
    for v in videos:
        r = v.get("run")
        if not r:
            rows.append(f"<tr><td>{esc(v['title'])}</td><td colspan=\"4\">not re-enacted yet</td></tr>"); continue
        steps = {k for k in r["by_step"] if k is not None}
        done = {k for k in steps if all(a["status"] == "ok" for a in r["by_step"][k])}
        n_all[0] += r["n"]; n_all[1] += r["ok"]; n_all[2] += len(steps); n_all[3] += len(done)
        rows.append(f"<tr><td>{esc(v['title'])}</td><td class=\"num\">{r['n']}</td><td class=\"num\">{r['ok']}</td><td class=\"num\">{len(steps)}</td><td class=\"num\">{len(done)}</td></tr>")
    rows.append(f"<tr><th>all videos</th><th class=\"num\">{n_all[0]}</th><th class=\"num\">{n_all[1]}</th><th class=\"num\">{n_all[2]}</th><th class=\"num\">{n_all[3]}</th></tr>")
    return ('<p class="legend">Each video written as a program of our sentences (the step lists\' sentences plus the bridging ones a video leaves implicit, such as taking the hopper lid off before pouring beans) '
            'and run through the simulator on the CPU, sentence by sentence: accepted means the simulator did it and its state changed as the sentence says; the lines marked "ran" under each step show it.</p>'
            '<table class="results"><thead><tr><th>video</th><th>sentences</th><th>accepted</th><th>real steps with a sentence</th><th>steps executed</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def manual_section(ct, manual, mapping):
    rows = []
    for t in manual["tasks"]:
        m = mapping["manual"][t["id"]]
        page = t["page"] if not isinstance(t["page"], list) else ", ".join(map(str, t["page"]))
        steps = "".join(f"<li>{esc(s)}</li>" for s in t["steps"])
        ind = "<br>".join(esc(i) for i in t.get("indicators", []))
        gaps = ", ".join(m.get("gaps", []))
        note = m.get("note", "")
        gaps_html = (" · " + esc(gaps)) if gaps else ""
        note_html = ('<br><span class="ind">' + esc(note) + "</span>") if note else ""
        rows.append(f"<tr><td><b>{esc(t['title'])}</b><br><span class=\"ind\">{KIND_WORDS[t['kind']]} · p. {page}</span></td>"
                    f"<td><ol>{steps}</ol></td><td class=\"ind\">{ind}</td>"
                    f"<td><span class=\"mark {m['status']}\">{MARK[m['status']]}</span> {m['status']}{gaps_html}{note_html}</td></tr>")
    blocks = "\n".join(manual_block(t) for t in manual["tasks"])
    return f"""  <section class="exp-section" id="manual">
    <h2>The manual</h2>
    <p class="legend">{esc(manual['source'])} — <a href="{ct['manual_url']}">the operating manual (PDF)</a>. Every task it asks the user to perform, with its steps and the lights, displays and gauges it tells the user to watch.</p>
    <table class="results manual"><thead><tr><th>task</th><th>the manual's steps</th><th>indicators</th><th>in our simulation</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
    <h3>Each task, simulated</h3>
{blocks}
  </section>"""


def manual_block(t):
    """The manual task's program as our video (first-person first, the other cameras by the buttons) over its sentences; a click on a
    sentence plays our video from it. The same article / step markup as the real videos, without a real embed."""
    r = t.get("run")
    title = esc(t["title"])
    if not r:
        return f'    <article class="vid manual" id="m-{t["id"]}"><h4>{title}</h4><p class="meta">not run yet</p></article>'
    meta = f'{KIND_WORDS[t["kind"]]} · manual p. {t["page"]} · program <code>manual_{esc(t["id"])}</code> · {r["accepted"]}/{r["total"]} sentences accepted on the CPU'
    if r["views"]:
        views = r["views"]; first = "ego" if "ego" in views else next(iter(views))
        vids = "".join(f'<video src="{src}" data-view="{v}" controls preload="metadata" playsinline{"" if v == first else " hidden"}></video>' for v, src in views.items())
        toggle = ("".join(f'<button type="button" data-view="{v}"{" class=on" if v == first else ""}>{VIEW_WORDS[v]}</button>' for v in views)) if len(views) > 1 else VIEW_WORDS[first]
        fig = f'<figure class="sim solo">{vids}<figcaption>our simulation · <span class="views">{toggle}</span> · 10 fps · {mmss(r["total_s"])}</figcaption></figure>'
    elif r["total_s"] is not None:
        fig = f'<figure class="sim solo"><div class="pending">our simulation: baked ({mmss(r["total_s"])}), rendering</div></figure>'
    else:
        fig = '<figure class="sim solo"><div class="pending">our simulation: not baked yet</div></figure>'
    items = []
    if r["sentences"]:
        for text, t0, t1, st in r["sentences"]:
            if t0 is None:
                items.append(f'<li><span class="mark {"covered" if st != "rejected" else "gap"}">{"✓" if st != "rejected" else "✗"}</span><span class="t sim"></span><span>{esc(text)}</span></li>')
            else:
                items.append(f'<li data-real="0" data-t0="{t0:.2f}" data-t1="{t1:.2f}" title="play our video from this sentence"><span class="mark covered">✓</span>'
                             f'<span class="t sim"><a href="#m-{t["id"]}" data-seek="{t0:.2f}">{mmss(t0)}</a></span><span>{esc(text)}</span></li>')
    steps = "".join(f"<li>{esc(x)}</li>" for x in t["steps"])
    return f"""    <article class="vid manual" id="m-{t['id']}">
      <h4>{title}</h4>
      <p class="meta">{meta}</p>
      <div class="pair">
        <div class="manual-steps"><b>The manual says</b><ol>{steps}</ol></div>
        {fig}
      </div>
      <ol class="steps">{''.join(items)}</ol>
    </article>"""


def video_block(v):
    c = v["counts"]; denom = len(v["steps"]) - c["out"]
    sim = v.get("sim"); spans = sim["spans"] if sim else {}
    items = []
    for i, s in enumerate(v["steps"], 1):
        st, tx = v["map"][i]
        t = s["t"]; link = f"https://www.youtube.com/watch?v={v['id']}&t={secs(t)}s"
        extra = " · ".join(x for x in [s.get("quantity"), s.get("state_change")] if x)
        ind = f" (watch: {s['indicator']})" if s.get("indicator") else ""
        ours = f"<span class=\"ours\">{esc(tx if st in ('covered', 'mechanism') else 'gap: ' + tx if st == 'gap' else 'not simulated')}</span>"
        if v.get("run") and v["run"]["by_step"].get(i):
            ran = v["run"]["by_step"][i]
            marks = " · ".join(f"{esc(a['action'])} {'✓' if a['status'] == 'ok' else '✗ ' + esc(a['message'][:80])}" for a in ran)
            ours += f"<span class=\"ours ran\">ran: {marks}</span>"
        if i in spans:
            t0, t1 = spans[i]
            sim_t = f"<span class=\"t sim\"><a href=\"#v-{v['id']}\" data-seek=\"{t0:.2f}\" title=\"our video at this step\">{mmss(t0)}</a></span>"
            data = f" data-real=\"{secs(t)}\" data-t0=\"{t0:.2f}\" data-t1=\"{t1:.2f}\""
        else:
            sim_t, data = "<span class=\"t sim\"></span>", f" data-real=\"{secs(t)}\""
        items.append(f"<li{data} title=\"play both videos from this step\"><span class=\"mark {st}\">{MARK[st]}</span><span class=\"t\"><a href=\"{link}\" data-real=\"{secs(t)}\" title=\"the real video at this step\">{esc(t)}</a></span>{sim_t}"
                     f"<span>{esc(s['action'])} — {esc(s['object'])}{(' · ' + esc(extra)) if extra else ''}{esc(ind)}{ours}</span></li>")
    dur = f" · {v['duration']}" if v.get("duration") else ""
    ran = ""
    if v.get("run"):
        r = v["run"]; bridging = len(r["by_step"].get(None, []))
        ran = (f' · re-enacted on the CPU: <b>{r["ok"]}/{r["n"]}</b> sentences accepted' + (f" ({bridging} bridging sentences the video leaves implicit)" if bridging else "")
               + (f', {r["rejected"]} rejected' if r["rejected"] else ""))
    if sim and sim["mp4"]:
        views = sim["views"]; first = "ego" if "ego" in views else next(iter(views))
        vids = "".join(f'<video src="{src}" data-view="{v}" controls preload="metadata" playsinline{"" if v == first else " hidden"}></video>' for v, src in views.items())
        toggle = ("".join(f'<button type="button" data-view="{v}"{" class=on" if v == first else ""}>{VIEW_WORDS[v]}</button>' for v in views)) if len(views) > 1 else VIEW_WORDS[first]
        ours_fig = (f'<figure class="sim">{vids}'
                    f'<figcaption>our simulation re-enacting the video · <span class="views">{toggle}</span> · 10 fps · {mmss(sim["total_s"])}</figcaption></figure>')
    elif sim:
        ours_fig = f'<figure class="sim"><div class="pending">our simulation: baked ({mmss(sim["total_s"])}), rendering</div><figcaption>our simulation re-enacting the video</figcaption></figure>'
    else:
        ours_fig = '<figure class="sim"><div class="pending">our simulation: not baked yet</div><figcaption>our simulation re-enacting the video</figcaption></figure>'
    return f"""    <article class="vid" id="v-{v['id']}">
      <h3>{esc(v['title'])}</h3>
      <p class="meta">{esc(v.get('model', ''))} · {len(v['steps'])} steps · <span class="mark covered">✓</span> {c['covered']} · <span class="mark mechanism">≈</span> {c['mechanism']} · <span class="mark gap">✗</span> {c['gap']} · <span class="mark out">–</span> {c['out']} · coverage {(c['covered'] + c['mechanism']) / denom:.0%}{ran}</p>
      <div class="pair">
        <figure class="embed">
          <iframe id="yt-{v['id']}" src="https://www.youtube-nocookie.com/embed/{v['id']}?enablejsapi=1&amp;origin=https://jxb1st.github.io" title="{esc(v['title'])}" loading="lazy" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>
          <figcaption>{esc(v['channel'])}{dur} · <a href="https://www.youtube.com/watch?v={v['id']}">on YouTube</a></figcaption>
        </figure>
        {ours_fig}
      </div>
      <ol class="steps">{''.join(items)}</ol>
    </article>"""


def videos_section(videos):
    order = ["tutorial", "overview", "espresso", "milk", "settings", "cleaning"]
    parts = []
    for g in order:
        vs = [v for v in videos if v["group"] == g]
        if not vs:
            continue
        parts.append(f"    <h3 class=\"group\">{GROUP_WORDS[g]}</h3>")
        parts += [video_block(v) for v in vs]
    return f"""  <section class="exp-section" id="videos">
    <h2>The videos</h2>
    <p class="legend">{len(videos)} public YouTube videos of the Linea Classic / Classic S / Linea EE, embedded from YouTube (left), each beside our simulation re-enacting it (right: the program of our sentences under each step, baked and rendered from the first-person camera, with a fixed front close-up like the how-to videos' tripod shot as the alternative). Each step list was written by a vision model from the video and checked against the manual; click a step to play both videos from it (the first timestamp plays the real video alone, the second ours), and the step being re-enacted is highlighted while our video plays. {legend()[len('<p class="legend">'):-4]}</p>
{chr(10).join(parts)}
  </section>"""


def fill(s, stats):
    for k, v in stats.items():
        s = s.replace("{" + k + "}", str(v))
    return s


PLAYER_JS = """  <script>
  (function () {
    // The real video's embed is driven through the YouTube IFrame API (loaded once); a player is made for a block on its first use.
    var ytReady = false, pending = [];
    window.onYouTubeIframeAPIReady = function () { ytReady = true; pending.forEach(function (f) { f(); }); pending = []; };
    var tag = document.createElement('script'); tag.src = 'https://www.youtube.com/iframe_api'; document.head.appendChild(tag);
    window.__players = {};
    function withReal(art, fn) {
      var iframe = art.querySelector('figure.embed iframe'); if (!iframe) return;
      var p = window.__players[iframe.id];
      if (p && p.ready) { fn(p.player); return; }
      var go = function () {
        if (!p) {
          p = window.__players[iframe.id] = {ready: false, queue: []};
          p.player = new YT.Player(iframe, {events: {onReady: function () { p.ready = true; p.queue.forEach(function (g) { g(p.player); }); p.queue = []; }}});
        }
        p.queue.push(fn);
      };
      if (ytReady) go(); else pending.push(go);
    }
    document.querySelectorAll('article.vid').forEach(function (art) {
      var videos = Array.prototype.slice.call(art.querySelectorAll('figure.sim video'));
      var video = videos.filter(function (v) { return !v.hidden; })[0] || videos[0] || null;
      var rows = Array.prototype.slice.call(art.querySelectorAll('ol.steps li[data-t0]'));
      function seekSim(t) { if (!video) return; video.currentTime = t; video.play(); }
      function seekReal(t) { withReal(art, function (pl) { pl.seekTo(t, true); pl.playVideo(); }); }
      art.querySelectorAll('a[data-seek]').forEach(function (a) {
        a.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); seekSim(parseFloat(a.dataset.seek)); });
      });
      art.querySelectorAll('a[data-real]').forEach(function (a) {
        a.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); seekReal(parseFloat(a.dataset.real)); });
      });
      art.querySelectorAll('ol.steps li[data-real]').forEach(function (li) {     // a click on the step itself: both videos from this step
        li.addEventListener('click', function (e) {
          if (e.target.closest('a')) return;
          seekReal(parseFloat(li.dataset.real));
          if (li.dataset.t0) seekSim(parseFloat(li.dataset.t0));
        });
      });
      function follow() {
        if (!video) return;
        var t = video.currentTime, now = null;
        rows.forEach(function (li, k) {
          var t0 = parseFloat(li.dataset.t0), t1 = k + 1 < rows.length ? parseFloat(rows[k + 1].dataset.t0) : parseFloat(li.dataset.t1) + 1;
          if (t >= t0 && t < t1) now = li;
        });
        rows.forEach(function (li) { li.classList.toggle('now', li === now); });
      }
      videos.forEach(function (v) { v.addEventListener('timeupdate', function () { if (v === video) follow(); }); });
      art.querySelectorAll('figcaption .views button').forEach(function (b) {
        b.addEventListener('click', function () {
          var next = videos.filter(function (v) { return v.dataset.view === b.dataset.view; })[0]; if (!next || next === video) return;
          var t = video.currentTime, playing = !video.paused; video.pause(); video.hidden = true;
          next.hidden = false; next.currentTime = t; if (playing) next.play(); video = next;
          art.querySelectorAll('figcaption .views button').forEach(function (x) { x.classList.toggle('on', x === b); });
        });
      });
    });
  })();
  </script>"""   # a click on a step plays both videos from it; the timestamps play one; the step highlight follows our video   # follows our video: highlights the step whose span holds the current time; a sim timestamp seeks


def main():
    ct, videos, manual, mapping = load()
    cov_html, stats = coverage_section(ct, videos, manual, mapping)
    stats.update({"n_tasks": len(manual["tasks"]), "n_videos": len(videos)})
    ct["finding"] = fill(ct["finding"], stats)
    ct["header_spans"] = [fill(s, stats) for s in ct["header_spans"]]
    ct["stats"] = [fill(s, stats) for s in ct["stats"]]
    status = "completed" if all(v.get("sim") and v["sim"]["mp4"] for v in videos) and all(t.get("run") and t["run"]["views"] for t in manual["tasks"]) else "in-progress"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    shutil.copy2(TEMPLATE / "style.css", OUT / "style.css")
    shutil.copy2(PAGE_DIR / "wide.css", OUT / "assets" / "wide.css")
    for f, _ in ct["station_figures"]:
        if (PAGE_DIR / "assets" / f).exists():
            shutil.copy2(PAGE_DIR / "assets" / f, OUT / "assets" / f)
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(ct['title'])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:ital,opsz,wght@0,8..60,400..700;1,8..60,400..700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="style.css">
<link rel="stylesheet" href="assets/wide.css">
</head>
<body>
<main class="page">
  <nav class="crumb"><a href="https://jxb1st.github.io/interactive_model_panel/">Interactive Model Experiments</a></nav>

{header(ct, status)}

{station_section(ct)}

{cov_html}

{manual_section(ct, manual, mapping)}

{videos_section(videos)}

{PLAYER_JS}
  <footer class="page-footer">
    <a href="https://jxb1st.github.io/interactive_model_panel/">Interactive Model Experiments</a>
    <a href="https://jxb1st.github.io/">Home</a>
  </footer>
</main>
</body>
</html>
"""
    (OUT / "index.html").write_text(page)
    manifest = {"slug": ct["slug"], "title": ct["title"], "date": ct["date"], "status": status, "summary": ct["finding"], "stats": ct["stats"], "tags": ct["tags"]}
    (PAGE_DIR / "manifest_entry.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    words = len(re.sub(r"<[^>]+>", " ", re.sub(r"<(pre|script|svg|table)[\s\S]*?</\1>", " ", page)).split())
    print(json.dumps({"page": str(OUT / "index.html"), "status": status, **stats, "words_outside_tables": words, "kb": (OUT / "index.html").stat().st_size // 1024}))


if __name__ == "__main__":
    main()
