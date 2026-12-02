"""coffee_page_check.py <url-or-site-dir>: counts and sanity checks on the coffee page, the space page and the index (Playwright).
Selectors follow device_video/catalog.py: parts diagram = .partfig svg circle + table.legend rows, props = .assets .asset img (index)."""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
arg = sys.argv[1]
base = arg if arg.startswith("http") else "file://" + str(Path(arg).resolve())
out = {}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    for page, w in (("coffee_machine.html", 1280), ("coffee_machine.html", 420), ("space.html", 1280), ("index.html", 1280)):
        pg = b.new_page(viewport={"width": w, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto(f"{base}/{page}", wait_until="load"); pg.wait_for_timeout(1500)
        info = pg.evaluate("""() => { const txt = document.body.innerText;
          return {tasks: document.querySelectorAll('article.task, .task').length, videos: document.querySelectorAll('video').length,
            task_titles: [...document.querySelectorAll('article.task h2, article.task h3, .task h2, .task h3')].map(e => e.textContent.trim().slice(0, 60)),
            parts_markers: document.querySelectorAll('.partfig svg circle').length,
            legend_parts: [...document.querySelectorAll('table.legend tbody tr td:nth-child(2)')].map(e => e.textContent.trim()),
            props: [...document.querySelectorAll('.assets .asset img')].map(i => i.getAttribute('alt')),
            broken_imgs: [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute('src')),
            overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
            h2s: [...document.querySelectorAll('h2')].map(e => e.textContent.trim().slice(0, 50)).slice(0, 30),
            has_hopper_lid: /hopper[ _]lid/i.test(txt), has_tare: /tare/i.test(txt), has_pitcher: /water[ _]pitcher/i.test(txt),
            dspace_rows: [...document.querySelectorAll('section.dspace')].map(s => [s.querySelector('h2,h3')?.textContent.trim(), s.querySelectorAll('table.fbtable tbody tr').length])}; }""")
        info["errors"] = errs; out[f"{page}@{w}"] = info; pg.close()
    b.close()
print(json.dumps(out, indent=1))
