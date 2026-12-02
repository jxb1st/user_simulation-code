"""Builds page/coffee_manual_coverage/ (the experiment's site): the coverage tables, the manual's tasks, the real videos (YouTube embeds)
each beside its step list with a status mark per step. Material only, by the user's request; no prose sections.

    python experiments/coffee_manual_coverage/page/build_site.py
"""
import collections, html, json, pathlib, re, shutil
import yaml

EXP = pathlib.Path(__file__).resolve().parents[1]
ROOT = EXP.parents[1]
PAGE_DIR = EXP / "page"
OUT = ROOT / "page" / "coffee_manual_coverage"
TEMPLATE = ROOT / "page" / "interactive_model_panel" / "experiment-template"
STEPS = ROOT / "outputs" / "coffee_manual_coverage" / "steps"
MARK = {"covered": "✓", "mechanism": "≈", "gap": "✗", "out": "–"}
GROUP_WORDS = {"setup": "Setting up", "settings": "Settings", "espresso": "Espresso", "milk": "Milk", "drinks": "Drinks", "cleaning": "Care and cleaning"}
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
    for v in videos:
        v["steps"] = json.loads((STEPS / f"{v['id']}.json").read_text())["steps"]
        v["map"] = {n: (st, tx) for n, st, tx in mapping["videos"][v["id"]]}
        v["counts"] = collections.Counter(st for st, _ in v["map"].values())
    return ct, videos, manual, mapping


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
  </section>"""
    return sec, stats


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
    return f"""  <section class="exp-section" id="manual">
    <h2>The manual</h2>
    <p class="legend">{esc(manual['source'])} — <a href="{ct['manual_url']}">the instruction book (PDF)</a>. Every task it asks the user to perform, with its steps and the lights, sounds and gauges it tells the user to watch.</p>
    <table class="results manual"><thead><tr><th>task</th><th>the manual's steps</th><th>indicators</th><th>in our simulation</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
  </section>"""


def video_block(v):
    c = v["counts"]; denom = len(v["steps"]) - c["out"]
    items = []
    for i, s in enumerate(v["steps"], 1):
        st, tx = v["map"][i]
        t = s["t"]; link = f"https://www.youtube.com/watch?v={v['id']}&t={secs(t)}s"
        extra = " · ".join(x for x in [s.get("quantity"), s.get("state_change")] if x)
        ind = f" (watch: {s['indicator']})" if s.get("indicator") else ""
        ours = f"<span class=\"ours\">{esc(tx if st in ('covered', 'mechanism') else 'gap: ' + tx if st == 'gap' else 'not simulated')}</span>"
        items.append(f"<li><span class=\"mark {st}\">{MARK[st]}</span><span class=\"t\"><a href=\"{link}\">{esc(t)}</a></span>"
                     f"<span>{esc(s['action'])} — {esc(s['object'])}{(' · ' + esc(extra)) if extra else ''}{esc(ind)}{ours}</span></li>")
    dur = f" · {v['duration']}" if v.get("duration") else ""
    return f"""    <article class="vid" id="v-{v['id']}">
      <figure class="embed">
        <iframe src="https://www.youtube-nocookie.com/embed/{v['id']}" title="{esc(v['title'])}" loading="lazy" allow="encrypted-media; picture-in-picture" allowfullscreen></iframe>
        <figcaption>{esc(v['channel'])}{dur} · <a href="https://www.youtube.com/watch?v={v['id']}">on YouTube</a></figcaption>
      </figure>
      <div>
        <h3>{esc(v['title'])}</h3>
        <p class="meta">{len(v['steps'])} steps · <span class="mark covered">✓</span> {c['covered']} · <span class="mark mechanism">≈</span> {c['mechanism']} · <span class="mark gap">✗</span> {c['gap']} · <span class="mark out">–</span> {c['out']} · coverage {(c['covered'] + c['mechanism']) / denom:.0%}</p>
        <ol class="steps">{''.join(items)}</ol>
      </div>
    </article>"""


def videos_section(videos):
    order = ["setup", "settings", "espresso", "milk", "drinks", "cleaning"]
    parts = []
    for g in order:
        vs = [v for v in videos if v["group"] == g]
        if not vs:
            continue
        parts.append(f"    <h3 class=\"group\">{GROUP_WORDS[g]}</h3>")
        parts += [video_block(v) for v in vs]
    return f"""  <section class="exp-section" id="videos">
    <h2>The videos</h2>
    <p class="legend">{len(videos)} public YouTube videos of the Barista Express, embedded from YouTube. Each step list was written by a vision model from the video and checked against the manual; the timestamps open the video at that step. {legend()[len('<p class="legend">'):-4]}</p>
{chr(10).join(parts)}
  </section>"""


def fill(s, stats):
    for k, v in stats.items():
        s = s.replace("{" + k + "}", str(v))
    return s


def main():
    ct, videos, manual, mapping = load()
    cov_html, stats = coverage_section(ct, videos, manual, mapping)
    stats.update({"n_tasks": len(manual["tasks"]), "n_videos": len(videos)})
    ct["finding"] = fill(ct["finding"], stats)
    ct["header_spans"] = [fill(s, stats) for s in ct["header_spans"]]
    ct["stats"] = [fill(s, stats) for s in ct["stats"]]
    status = "in-progress"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    shutil.copy2(TEMPLATE / "style.css", OUT / "style.css")
    shutil.copy2(PAGE_DIR / "wide.css", OUT / "assets" / "wide.css")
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

{cov_html}

{manual_section(ct, manual, mapping)}

{videos_section(videos)}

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
