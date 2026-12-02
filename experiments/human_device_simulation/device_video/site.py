"""Static gallery. M0: reference check of a built page and the preflight playback page."""
import html
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from device_video import video

_REF_ATTRS = {"src", "href", "poster", "data-src"}


class _RefCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in _REF_ATTRS and v:
                self.refs.append(v)


def local_references(html_text):
    p = _RefCollector()
    p.feed(html_text)
    out = []
    for r in p.refs:
        u = urlparse(r)
        if u.scheme or u.netloc or r.startswith("#"):
            continue
        if u.path:
            out.append(u.path)
    return out


def check_site(site_dir):
    site_dir = Path(site_dir)
    index = site_dir / "index.html"
    if not index.exists():
        return {"ok": False, "checked": 0, "missing": ["index.html"], "videos": {}}
    refs = list(dict.fromkeys(r for page in sorted(site_dir.glob("*.html")) for r in local_references(page.read_text())))
    missing = [r for r in refs if not (site_dir / r).exists()]
    videos = {}
    for r in refs:
        if r.endswith(".mp4") and (site_dir / r).exists():
            try:
                videos[r] = video.probe(site_dir / r)
            except Exception as e:  # recorded, not hidden
                videos[r] = f"probe failed: {e}"
                missing.append(r)
    return {"ok": not missing, "checked": len(refs), "missing": missing, "videos": videos}


def write_preflight_page(page_dir, video_rel, poster_rel, title):
    page_dir = Path(page_dir)
    page_dir.mkdir(parents=True, exist_ok=True)
    t = html.escape(title)
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{t}</title>
<style>body{{margin:0;background:#101413;color:#e6ebe8;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:960px;margin:0 auto;padding:24px 16px}}video{{width:100%;background:#000;border-radius:8px}}
p{{color:#9fb0a8}}</style></head><body><main><h1>{t}</h1>
<p>Rendered 3D simulation preview (Stage A toolchain test). Playback is paused by default.</p>
<video controls playsinline preload="metadata" poster="{html.escape(poster_rel)}">
<source src="{html.escape(video_rel)}" type="video/mp4">Your browser cannot play this MP4.</video>
</main></body></html>"""
    index = page_dir / "index.html"
    index.write_text(doc)
    return index


def check_main(site_dir):
    rep = check_site(site_dir)
    print(json.dumps(rep, indent=2))
    return 0 if rep["ok"] else 1


# ---------------------------------------------------------------- gallery build (spec Stage I)

ATTRIBUTION = ("Microwave model: NVIDIA PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF (CC BY 4.0), distributed with RoboCasa. "
               "Human character: MakeHuman / MPFB (assets CC0). Printer, microwave_v2, coffee machine, induction range and props modelled for this project. "
               "Rendered with Blender 4.5 LTS (Cycles); contact dynamics with MuJoCo 3.5.")


def _episode(run_dir, out, profile):
    import shutil
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    rid = manifest["run_id"]
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text().splitlines() if l.strip()]
    media, data = out / "media" / rid, out / "data" / rid
    media.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    views = {}
    stages = run_dir / "stages.json"                                    # the last bake attempt; its inputs differ from the manifest's after a failed re-bake
    stale_run = stages.exists() and json.loads(stages.read_text()).get("inputs_hash") != manifest.get("inputs_hash")
    if stale_run:
        print(f"site build: {rid}: the last bake attempt used other inputs than the recorded run (a failed re-bake?) — its clips are not published")
    for view in manifest["cameras"]:
        mp4 = run_dir / "videos" / profile / f"{view}.mp4"
        meta = mp4.with_suffix(".mp4.json")
        if stale_run or not mp4.exists() or not meta.exists():
            continue
        m = json.loads(meta.read_text())
        if "trajectory_hash" not in m:
            raise ValueError(f"{rid}/{view}: {meta.name} carries no trajectory_hash — re-encode (`render --encode-only`) before publishing")
        if m["trajectory_hash"] != manifest.get("trajectory_hash"):   # a clip encoded from an older bake: never a stale clip on the page
            print(f"site build: {rid}/{view}: clip from trajectory {m['trajectory_hash'][:12]}…, the run is {str(manifest.get('trajectory_hash'))[:12]}… — not published")
            continue
        shutil.copy2(mp4, media / f"{view}.mp4")
        poster = run_dir / "videos" / profile / f"{view}_poster.png"
        if poster.exists():
            shutil.copy2(poster, media / f"{view}_poster.png")
        rr = m.get("render_report") or {}
        views[view] = {"src": f"media/{rid}/{view}.mp4", "poster": f"media/{rid}/{view}_poster.png" if poster.exists() else None,
                       "ok": m["ok"], "frames": m["probe"]["frames"], "fps": m["probe"]["fps"], "duration_s": m["probe"]["duration_s"],
                       "width": m["probe"]["width"], "height": m["probe"]["height"], "engine": rr.get("engine"),
                       "device": rr.get("compute_device_type") or rr.get("gpu_renderer"), "s_per_frame": rr.get("seconds_per_frame_mean"),
                       "hidden_for_this_camera": rr.get("hidden_for_this_camera", [])}
    shutil.copy2(run_dir / "manifest.json", data / "manifest.json")
    shutil.copy2(run_dir / "events.jsonl", data / "events.jsonl")
    physics = {}
    for pdir in sorted((run_dir / "physics").glob("*/summary.json")) if (run_dir / "physics").exists() else []:
        s = json.loads(pdir.read_text())
        shutil.copy2(pdir, data / f"physics_{pdir.parent.name}.json")
        physics[pdir.parent.name] = {k: s.get(k) for k in ("part", "pass", "checks", "thresholds", "positive", "negative",
                                                           "sphere_lead_max_m", "visible_tip_penetration_max_m", "params")}
    chapters = [{"id": e["id"], "action": e["action"], "t": e["t_start"], "t_end": e["t_end"], "mechanism": e["mechanism"],
                 "hand": e.get("hand"), "target": e.get("target") or e.get("prop") or e.get("part")}
                for e in events if e.get("source") == "planned" and e.get("type") == "step"]
    measured = [e for e in events if e.get("source") == "measured"]
    effects = [e for e in events if e.get("source") == "planned" and e.get("type") == "effect"]
    return {"id": rid, "sequence_id": manifest["sequence_id"], "device_id": manifest["device_id"], "seed": manifest.get("seed"),
            "status": manifest.get("status"), "owner_review": manifest.get("owner_review", "pending"), "profile": profile,
            "timing": manifest["timing"], "trajectory_hash": manifest.get("trajectory_hash"), "views": views, "chapters": chapters,
            "effects": effects, "measured_events": measured, "mechanisms": manifest.get("mechanisms", []),
            "limitations": manifest.get("limitations", []), "physics": physics, "proxies_check": manifest.get("proxies_check"),
            "versions": manifest.get("versions", {}), "complete": all(v in views and views[v]["ok"] for v in manifest["cameras"])}


def build_site(run_dirs, out_dir, profile="preview", title="Human / Device Operations", force_stills=False):
    """One page per tab: index.html (overview), <device>.html (the device's stills, one block per task with its three videos,
    phases, timeline, keyframes, and the movable-parts diagram), pipeline.html, space.html, sweeps.html (the Action families and Execution
    layer pages were removed on 2026-10-28). Run records are copied to data/<run_id>/."""
    from device_video import catalog
    out = Path(out_dir)
    (out / "media").mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(parents=True, exist_ok=True)
    episodes = [_episode(r, out, profile) for r in run_dirs]
    site = catalog.build_catalog(out, run_dirs, force=force_stills, episodes=episodes)
    (out / "data" / "episodes.json").write_text(json.dumps({"episodes": episodes}, indent=1))
    for stale in out.glob("*.html"):                                   # pages of devices that no longer exist
        if stale.name not in site["pages"]:
            stale.unlink()
    from device_video import human_space, pipeline_page, space_page, sweep_page
    css = _CSS + catalog._CSS + pipeline_page._CSS + space_page._CSS + sweep_page._CSS + human_space._CSS
    ver = {"styles.css": _short_hash(css), "app.js": _short_hash(_JS)}      # cache-busting query: GitHub Pages caches assets for 10 min
    for fname, page in site["pages"].items():
        (out / fname).write_text(_page_html(title, site["tabs"], fname, page["title"], page["body"], ver))
    (out / "styles.css").write_text(css)
    (out / "app.js").write_text(_JS)
    (out / ".nojekyll").write_text("")
    return {"episodes": episodes, "index": str(out / "index.html")}


def build_main(runs, out, profile, force_stills=False):
    from device_video.paths import load_project_config, outputs_dir
    cfg = load_project_config()
    base = outputs_dir(cfg) / "runs"
    run_dirs = [base / r for r in runs.split(",") if r]
    for r in run_dirs:
        if not (r / "manifest.json").exists():
            print(f"site build: {r} has no manifest.json")
            return 1
    out_dir = Path(out) if out else outputs_dir(cfg) / "site"
    rep = build_site(run_dirs, out_dir, profile, force_stills=force_stills)
    chk = check_site(out_dir)
    for e in rep["episodes"]:
        print(f"site build: {e['id']}: views {sorted(e['views'])} complete={e['complete']} status={e['status']}")
    print(f"site build: {rep['index']} ; check ok={chk['ok']} missing={chk['missing']} videos={len(chk['videos'])}")
    return 0 if chk["ok"] else 1


def _short_hash(text):
    import hashlib
    return hashlib.md5(text.encode()).hexdigest()[:8]


def _page_html(title, tabs, active, page_title, body, ver=None):
    """Shared shell: sticky header with the title and the tab strip (one thumbnail + label per page), the page body, a
    one-line credits footer. tabs = [(file, label, image or None)]; ver = {asset file: version string} appended as ?v= so a
    changed stylesheet is never served from a browser's cache next to a new page."""
    ver = ver or {}
    css_href = "styles.css" + (f"?v={ver['styles.css']}" if ver.get("styles.css") else "")
    js_src = "app.js" + (f"?v={ver['app.js']}" if ver.get("app.js") else "")
    t = html.escape(title)
    nav = []
    for f, label, img in tabs:
        on = ' class="on"' if f == active else ""
        pic = f'<img src="{html.escape(img)}" alt="">' if img else '<span class="noimg"></span>'
        nav.append(f'<a href="{html.escape(f)}"{on}>{pic}<span>{html.escape(label)}</span></a>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(page_title)} — {t}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap">
<link rel="stylesheet" href="{css_href}"></head><body>
<header><div class="hdr"><div class="brand"><a href="index.html">{t}</a></div><nav class="tabs" aria-label="Pages">{"".join(nav)}</nav></div></header>
<main>
{body}
</main>
<footer class="small">{html.escape(ATTRIBUTION)}</footer>
<script src="{js_src}"></script></body></html>
"""


_CSS = """:root{--bg:#1a1c1b;--panel:#232726;--panel-2:#2d3231;--well:#2a3130;--ink:#eceeec;--muted:#9ea6a2;--line:#363c3a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line)}
.hdr{max-width:1180px;margin:0 auto;padding:8px 16px 0;display:flex;align-items:flex-end;gap:24px}
.brand{font-weight:600;font-size:1.05rem;letter-spacing:-.01em;align-self:center;padding-bottom:4px;white-space:nowrap}.brand a{color:var(--ink);text-decoration:none}
.tabs{display:flex;gap:2px;margin-left:auto;overflow-x:auto;scrollbar-width:none}.tabs::-webkit-scrollbar{display:none}
.tabs a{flex:none;display:flex;flex-direction:column;align-items:center;gap:5px;width:104px;padding:4px 4px 8px;color:var(--muted);text-decoration:none;font-size:.76rem;line-height:1.2;text-align:center;border-bottom:2px solid transparent;opacity:.55}
.tabs a img,.tabs a .noimg{width:88px;height:62px;object-fit:contain;border-radius:5px;background:var(--well);display:block}
.tabs a:hover{opacity:1}.tabs a.on{opacity:1;color:var(--ink);border-bottom-color:var(--ink)}.tabs a:focus-visible{outline:2px solid var(--ink);outline-offset:-2px;opacity:1}
main{max-width:1180px;margin:0 auto;padding:16px 16px 60px}h2{margin:34px 0 10px;font-size:1.35rem;font-weight:600;letter-spacing:-.01em}h3{margin:18px 0 8px;font-size:1rem;color:var(--muted);font-weight:500}
.lead{font-size:1rem;color:var(--muted);margin:10px 0 16px;max-width:72ch}.small{font-size:.85rem;color:var(--muted)}.mono{font-family:"IBM Plex Mono",ui-monospace,Menlo,Consolas,monospace;font-size:.82rem}
button{background:var(--panel-2);color:var(--ink);border:0;border-radius:6px;padding:6px 12px;font:inherit;font-size:.85rem;cursor:pointer}button:hover{background:var(--line)}button:focus-visible{outline:2px solid var(--ink)}
table{border-collapse:collapse;width:100%;font-size:.85rem}td,th{border-bottom:1px solid var(--line);padding:4px 6px;text-align:left;vertical-align:top}th{color:var(--muted);font-weight:500}
footer{max-width:1180px;margin:0 auto;padding:16px;border-top:1px solid var(--line)}
@media(max-width:1600px){.tabs a{width:80px;font-size:.7rem}.tabs a img,.tabs a .noimg{width:68px;height:48px}}
@media(max-width:860px){.hdr{flex-direction:column;align-items:stretch;gap:0}.brand{align-self:flex-start;padding:6px 0 4px}.tabs{margin-left:0}.tabs a{width:92px;font-size:.76rem}.tabs a img,.tabs a .noimg{width:76px;height:54px}}
@media(prefers-reduced-motion:no-preference){.tabs a{transition:opacity .15s}}
"""


_JS = r"""(function(){
const $$=(s,r)=>[...(r||document).querySelectorAll(s)];
function seek(task,t,play){$$('video',task).forEach(v=>{try{v.currentTime=t;}catch(e){} if(play) v.play().catch(()=>{});});}
$$('.task').forEach(task=>{
  const vs=$$('video',task); if(!vs.length) return;
  const lead=vs[0], svg=task.querySelector('svg.tl'), ph=svg&&svg.querySelector('.ph'), time=task.querySelector('.vtime');
  const bars=$$('.tl-bar[data-end]',task);
  $$('.vbtns button',task).forEach(b=>b.addEventListener('click',()=>{const a=b.dataset.act;
    if(a==='play') vs.forEach(v=>v.play().catch(()=>{})); if(a==='pause') vs.forEach(v=>v.pause()); if(a==='restart') seek(task,0,true);}));
  vs.forEach(v=>v.addEventListener('seeked',()=>{vs.forEach(o=>{if(o!==v&&Math.abs(o.currentTime-v.currentTime)>0.3){try{o.currentTime=v.currentTime;}catch(e){}}});}));
  function tick(){const t=lead.currentTime; if(svg&&ph){const tot=parseFloat(svg.dataset.total); const x=parseFloat(svg.dataset.l)+parseFloat(svg.dataset.w)*Math.min(t,tot)/tot;
      ph.setAttribute('x1',x); ph.setAttribute('x2',x); ph.setAttribute('opacity',(lead.paused&&t===0)?0:1);}
    bars.forEach(b=>b.classList.toggle('on',t>=parseFloat(b.dataset.seek)&&t<=parseFloat(b.dataset.end))); if(time) time.textContent=t.toFixed(1)+' s';}
  lead.addEventListener('timeupdate',tick); lead.addEventListener('seeked',tick);
});
$$('.tl-bar[data-seek]').forEach(b=>b.addEventListener('click',()=>{const task=b.closest('.task'); if(!task||!task.querySelector('video')) return;
  seek(task,parseFloat(b.dataset.seek),true); const v=task.querySelector('.vids'); if(v) v.scrollIntoView({block:'nearest',behavior:'smooth'});}));
})();
"""
