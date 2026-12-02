"""shot.py <site-dir-or-url> <out-dir>: viewport and element screenshots of the coffee page, the space page and the index."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
arg, out = sys.argv[1], Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
base = arg if arg.startswith("http") else "file://" + str(Path(arg).resolve())
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(f"{base}/coffee_machine.html", wait_until="load"); pg.wait_for_timeout(1500)
    pg.screenshot(path=str(out / "coffee_top.png"))
    for sel, name in ((".partfig", "coffee_parts"), ("article.task:nth-of-type(1)", "coffee_task1"), ("article.task:nth-of-type(4)", "coffee_task4")):
        el = pg.query_selector(sel)
        if el: el.scroll_into_view_if_needed(); pg.wait_for_timeout(300); el.screenshot(path=str(out / f"{name}.png"))
        else: print("missing", sel)
    pg.close()
    pg = b.new_page(viewport={"width": 420, "height": 900})
    pg.goto(f"{base}/coffee_machine.html", wait_until="load"); pg.wait_for_timeout(1500); pg.screenshot(path=str(out / "coffee_mobile.png"))
    pg.close()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(f"{base}/index.html", wait_until="load"); pg.wait_for_timeout(1500)
    el = pg.query_selector(".assets")
    if el: el.scroll_into_view_if_needed(); pg.wait_for_timeout(300); el.screenshot(path=str(out / "index_assets.png"))
    pg.goto(f"{base}/space.html", wait_until="load"); pg.wait_for_timeout(1500)
    el = pg.query_selector("#space-coffee_machine")
    if el: el.scroll_into_view_if_needed(); pg.wait_for_timeout(300); pg.screenshot(path=str(out / "space_coffee.png"))
    b.close()
print("done", sorted(x.name for x in out.iterdir()))
