"""Builds page/coffee_sim_realism/ (the experiment's site): what changed (with check frames), the judge's before / after table, and
every real video beside its first-person re-enactment before and after, the steps aligned in time with a click playing all three.

    python experiments/coffee_sim_realism/page/build_site.py
"""
import html
import json
import pathlib
import re
import shutil
import sys

import yaml

EXP = pathlib.Path(__file__).resolve().parents[1]
ROOT = EXP.parents[1]
PAGE_DIR = EXP / "page"
OUT = ROOT / "page" / "coffee_sim_realism"
TEMPLATE = ROOT / "page" / "interactive_model_panel" / "experiment-template"
STEPS = ROOT / "outputs" / "coffee_manual_coverage" / "steps"
PROGRAMS = ROOT / "outputs" / "coffee_sim_realism" / "programs"
FIGURES = ROOT / "results" / "coffee_sim_realism" / "figures"
JUDGE = ROOT / "results" / "coffee_sim_realism" / "tables" / "judge.json"
sys.path.insert(0, str(EXP))
from judge.judge import sim_times  # noqa: E402

CHANGES = [("Fills coloured by what they hold", "americano_glass_cup_detail.png", "A glass of hot water turns brown under the shot instead of staying blue-grey; milk with a shot in it goes beige. The colour is keyed from the ledger's mixture at every pour."),
           ("Steam", "steam_wisps_ego.png", "Two crossed wisp planes with a noise alpha that scrolls upward replace the translucent cone, while the dial is at steam."),
           ("Milk foam and the cappuccino's dome", "cappuccino_cup_detail.png", "The jug's foam cap and the cups' milk film carry a bubble bump; a pour that brings in 60 mL of foam or more raises a dome over the fill."),
           ("Espresso streams, crema, splash", "brew_streams_crema_detail.png", "The two streams taper and start crema-coloured; the hot-water stream lands in a splash. A keying bug that hid the streams after the first five seconds of every shot was found and fixed."),
           ("Served", "latte_mug_served_top.png", "Every drink ends with the vessel set down on a serving spot at the counter's front, in the first-person view's foreground (a 26th primitive, serve)."),
           ("Fingers close by the grasp", "tamper_knob_grip_detail.png", "Each grasp carries its radius; a thin handle curls the fingers more than a wide body (the tamper's knob here).")]


def esc(s):
    return html.escape(str(s), quote=False)


def secs(t):
    p = [int(x) for x in t.split(":")]
    return p[0] * 60 + p[1] if len(p) == 2 else p[0] * 3600 + p[1] * 60 + p[2]


def mmss(t):
    t = int(round(t)); return f"{t // 60}:{t % 60:02d}"


def load():
    ct = yaml.safe_load((PAGE_DIR / "content.yaml").read_text())
    videos = yaml.safe_load((EXP / "config" / "videos.yaml").read_text())["videos"]
    judge = json.loads(JUDGE.read_text()) if JUDGE.exists() else {"rows": [], "per_step": {}}
    for v in videos:
        v["steps"] = json.loads((STEPS / f"{v['id']}.json").read_text())["steps"]
        rec = PROGRAMS / f"realism_{v['slug']}.json"
        v["program"] = json.loads(rec.read_text()) if rec.exists() else None
        v["times"] = {}
        for cond in ("before", "after"):
            try:
                v["times"][cond] = sim_times(cond, v["slug"])
            except (FileNotFoundError, ValueError):
                v["times"][cond] = None
        v["assets"] = {c: f"assets/{c}/{v['slug']}_ego.mp4" for c in ("before", "after") if (OUT / "assets" / c / f"{v['slug']}_ego.mp4").exists()}
        v["judge"] = {int(k.split(":")[1]): val for k, val in judge["per_step"].items() if k.split(":")[0] == v["slug"]}
    return ct, videos, judge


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


def changes_section():
    cards = []
    for title, fig, text in CHANGES:
        src = FIGURES / fig
        img = f'<img src="assets/figures/{fig}" alt="{esc(title)}" loading="lazy">' if src.exists() else '<div class="pending">check frame to come</div>'
        cards.append(f'<figure class="change">{img}<figcaption><b>{esc(title)}.</b> {esc(text)}</figcaption></figure>')
    return f"""  <section class="exp-section" id="changes">
    <h2>What changed</h2>
    <p class="legend">Everything below is a material, a small mesh or a compile-time rule keyed from state the simulator already tracked; the action space, the machine's rules and the rendering cost are unchanged. The frames are CPU check frames from the detail, first-person and top cameras.</p>
    <div class="changes">{''.join(cards)}</div>
  </section>"""


def judge_section(judge):
    rows = judge.get("rows", [])
    if not rows:
        return """  <section class="exp-section" id="judge"><h2>The judge</h2><p class="legend">Scores to come: one first-person frame per real step, before and after, judged by a vision model against the real footage around that step.</p></section>"""
    by = {}
    for r in rows:
        by.setdefault(r["slug"], {})[r["condition"]] = r
    trs = []
    for slug, d in by.items():
        cells = []
        for cond in ("before", "after"):
            r = d.get(cond)
            cells.append(f"<td class=\"num\">{r['same_action']}/{r['n']}</td><td class=\"num\">{r['same_object']}/{r['n']}</td><td class=\"num\">{r['realism_mean']:.2f}</td>" if r else '<td class="num">–</td><td class="num">–</td><td class="num">–</td>')
        trs.append(f"<tr><td>{esc(slug.replace('_', ' '))}</td>{''.join(cells)}</tr>")
    tot = {}
    for cond in ("before", "after"):
        rs = [r for r in rows if r["condition"] == cond]
        if rs:
            n = sum(r["n"] for r in rs)
            tot[cond] = (sum(r["same_action"] for r in rs), sum(r["same_object"] for r in rs), sum(r["realism_mean"] * r["n"] for r in rs) / n, n)
    cells = "".join(f"<th class=\"num\">{a}/{n}</th><th class=\"num\">{o}/{n}</th><th class=\"num\">{m:.2f}</th>" if cond in tot else '<th class="num">–</th><th class="num">–</th><th class="num">–</th>' for cond in ("before", "after") for (a, o, m, n) in [tot.get(cond, (0, 0, 0, 0))])
    trs.append(f"<tr><th>all</th>{cells}</tr>")
    return f"""  <section class="exp-section" id="judge">
    <h2>The judge</h2>
    <p class="legend">For every real step a vision model (Gemini) sees the real video in a ±5 s window around the step and one simulated first-person frame at the step's time, and answers: same action, same kind of object, and a realism score from 1 (cartoon-like) to 5 (could pass for a photo). Before = the coverage re-enactments' renders; after = this experiment's.</p>
    <table class="results"><thead><tr><th rowspan="2">video</th><th colspan="3">before</th><th colspan="3">after</th></tr><tr><th>same action</th><th>same object</th><th>realism</th><th>same action</th><th>same object</th><th>realism</th></tr></thead>
    <tbody>{''.join(trs)}</tbody></table>
  </section>"""


def video_block(v):
    by_step = {}
    if v["program"]:
        for a in v["program"]["actions"]:
            by_step.setdefault(a["step"], []).append(a)
    items = []
    for i, s in enumerate(v["steps"], 1):
        t = s["t"]; link = f"https://www.youtube.com/watch?v={v['id']}&t={secs(t)}s"
        extra = " · ".join(x for x in [s.get("quantity"), s.get("state_change")] if x)
        data = f' data-real="{secs(t)}"'
        tcells = ""
        for cond in ("before", "after"):
            tm = (v["times"].get(cond) or {}).get(i)
            if tm is not None:
                data += f' data-{cond}="{tm:.2f}"'
                tcells += f'<span class="t sim"><a href="#v-{v["id"]}" data-seek="{cond}" data-t="{tm:.2f}" title="the {cond} video at this step">{mmss(tm)}</a></span>'
            else:
                tcells += '<span class="t sim"></span>'
        ours = ""
        if by_step.get(i):
            ours = '<span class="ours">' + " · ".join(f"{esc(a['action'])} {'✓' if a['status'] == 'ok' else '✗'}" for a in by_step[i]) + "</span>"
        jm = ""
        j = v["judge"].get(i)
        if j:
            parts = []
            for cond in ("before", "after"):
                a = j.get(cond)
                if a:
                    parts.append(f"{cond}: {'same action' if a.get('same_action') else 'other action'}, realism {a.get('realism')}")
            if parts:
                jm = f'<span class="ours judge">judge · {esc(" · ".join(parts))}</span>'
        items.append(f'<li{data} title="play the real video and ours from this step"><span class="t"><a href="{link}" data-real="{secs(t)}">{esc(t)}</a></span>{tcells}'
                     f"<span>{esc(s['action'])} — {esc(s['object'])}{(' · ' + esc(extra)) if extra else ''}{ours}{jm}</span></li>")
    figs = [f'<figure class="embed"><iframe id="yt-{v["id"]}" src="https://www.youtube-nocookie.com/embed/{v["id"]}?enablejsapi=1&amp;origin=https://jxb1st.github.io" title="{esc(v["title"])}" loading="lazy" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe><figcaption>{esc(v["channel"])} · <a href="https://www.youtube.com/watch?v={v["id"]}">on YouTube</a></figcaption></figure>']
    for cond, words in (("before", "before: the coverage re-enactment, first-person"), ("after", "after: this experiment, first-person")):
        if cond in v["assets"]:
            figs.append(f'<figure class="sim"><video src="{v["assets"][cond]}" data-cond="{cond}" controls preload="metadata" playsinline></video><figcaption>{words}</figcaption></figure>')
        else:
            figs.append(f'<figure class="sim"><div class="pending">{cond}: rendering</div><figcaption>{words}</figcaption></figure>')
    n_ok = sum(a["status"] == "ok" for a in v["program"]["actions"]) if v["program"] else 0
    n_all = len(v["program"]["actions"]) if v["program"] else 0
    return f"""    <article class="vid" id="v-{v['id']}">
      <h3>{esc(v['title'])}</h3>
      <p class="meta">{len(v['steps'])} real steps · our program: {n_ok}/{n_all} sentences accepted · the first-person videos: before and after</p>
      <div class="triple">{''.join(figs)}</div>
      <ol class="steps">{''.join(items)}</ol>
    </article>"""


def videos_section(videos):
    return f"""  <section class="exp-section" id="videos">
    <h2>The videos</h2>
    <p class="legend">Left: the real video (YouTube). Middle: the coverage re-enactment before this work. Right: the same program re-baked and re-rendered after it (served ending, cup variant and roast where the video calls for them). Each step list is the real video's steps; the timestamps open the real video, the before video and the after video at that step, and a click on a step plays all three from it. The grey line under a step is our sentence; the judge line is the vision model's answer per condition.</p>
{chr(10).join(video_block(v) for v in videos)}
  </section>"""


PLAYER_JS = """  <script>
  (function () {
    var ytReady = false, pending = [];
    window.onYouTubeIframeAPIReady = function () { ytReady = true; pending.forEach(function (f) { f(); }); pending = []; };
    var tag = document.createElement('script'); tag.src = 'https://www.youtube.com/iframe_api'; document.head.appendChild(tag);
    window.__players = {};
    function withReal(art, fn) {
      var iframe = art.querySelector('figure.embed iframe'); if (!iframe) return;
      var p = window.__players[iframe.id];
      if (p && p.ready) { fn(p.player); return; }
      var go = function () {
        if (!p) { p = window.__players[iframe.id] = {ready: false, queue: []};
          p.player = new YT.Player(iframe, {events: {onReady: function () { p.ready = true; p.queue.forEach(function (g) { g(p.player); }); p.queue = []; }}}); }
        p.queue.push(fn);
      };
      if (ytReady) go(); else pending.push(go);
    }
    document.querySelectorAll('article.vid').forEach(function (art) {
      var vids = {}; art.querySelectorAll('figure.sim video').forEach(function (v) { vids[v.dataset.cond] = v; });
      var main = vids.after || vids.before || null;
      var rows = Array.prototype.slice.call(art.querySelectorAll('ol.steps li'));
      function seekSim(cond, t) { var v = vids[cond]; if (!v) return; v.currentTime = t; v.play(); }
      function seekReal(t) { withReal(art, function (pl) { pl.seekTo(t, true); pl.playVideo(); }); }
      art.querySelectorAll('a[data-seek]').forEach(function (a) {
        a.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); seekSim(a.dataset.seek, parseFloat(a.dataset.t)); });
      });
      art.querySelectorAll('a[data-real]').forEach(function (a) {
        a.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); seekReal(parseFloat(a.dataset.real)); });
      });
      rows.forEach(function (li) {
        li.addEventListener('click', function (e) {
          if (e.target.closest('a')) return;
          seekReal(parseFloat(li.dataset.real));
          ['before', 'after'].forEach(function (c) { if (li.dataset[c]) seekSim(c, parseFloat(li.dataset[c])); });
        });
      });
      if (main) {
        var key = main.dataset.cond;
        main.addEventListener('timeupdate', function () {
          var t = main.currentTime, now = null, timed = rows.filter(function (li) { return li.dataset[key]; });
          timed.forEach(function (li, k) {
            var t0 = parseFloat(li.dataset[key]), t1 = k + 1 < timed.length ? parseFloat(timed[k + 1].dataset[key]) : t0 + 8;
            if (t >= t0 && t < t1) now = li;
          });
          rows.forEach(function (li) { li.classList.toggle('now', li === now); });
        });
      }
    });
  })();
  </script>"""


def fill(s, stats):
    for k, v in stats.items():
        s = s.replace("{" + k + "}", str(v))
    return s


def main():
    ct, videos, judge = load()
    n_steps = sum(len(v["steps"]) for v in videos)
    rows = judge.get("rows", [])
    tot = {}
    for cond in ("before", "after"):
        rs = [r for r in rows if r["condition"] == cond]
        if rs:
            n = sum(r["n"] for r in rs); tot[cond] = (sum(r["same_action"] for r in rs) / n, sum(r["realism_mean"] * r["n"] for r in rs) / n, n)
    if "before" in tot and "after" in tot:
        judge_line = f"same action {tot['before'][0]:.0%} → {tot['after'][0]:.0%}, realism {tot['before'][1]:.2f} → {tot['after'][1]:.2f} over {tot['after'][2]} steps."
        judge_stat = f"realism {tot['before'][1]:.2f} → {tot['after'][1]:.2f}"
    elif "before" in tot:
        judge_line = f"before, the same action is recognised in {tot['before'][0]:.0%} of {tot['before'][2]} steps at a realism of {tot['before'][1]:.2f}; the after scores follow the render."
        judge_stat = f"realism before {tot['before'][1]:.2f}"
    else:
        judge_line = "the scores follow the renders."; judge_stat = "judge to come"
    stats = {"n_videos": len(videos), "n_steps": n_steps, "judge_line": judge_line, "judge_stat": judge_stat}
    ct["finding"] = fill(ct["finding"], stats); ct["header_spans"] = [fill(s, stats) for s in ct["header_spans"]]; ct["stats"] = [fill(s, stats) for s in ct["stats"]]
    status = "completed" if "after" in tot else "in-progress"
    OUT.mkdir(parents=True, exist_ok=True); (OUT / "assets").mkdir(exist_ok=True); (OUT / "assets" / "figures").mkdir(exist_ok=True)
    shutil.copy2(TEMPLATE / "style.css", OUT / "style.css"); shutil.copy2(PAGE_DIR / "wide.css", OUT / "assets" / "wide.css")
    for _, fig, _ in CHANGES:
        if (FIGURES / fig).exists():
            shutil.copy2(FIGURES / fig, OUT / "assets" / "figures" / fig)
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

{changes_section()}

{judge_section(judge)}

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
