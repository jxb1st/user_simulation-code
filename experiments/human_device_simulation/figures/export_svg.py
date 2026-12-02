"""SVG → PDF (vector, exact size) and PNG (3×) through headless Chromium."""
import sys
from playwright.sync_api import sync_playwright
svg_path, W, H = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
base = svg_path[:-4]
html = f'<!doctype html><html><head><meta charset="utf-8"><style>@page{{size:{W}px {H}px;margin:0}}html,body{{margin:0;padding:0;background:#fff}}svg{{display:block}}</style></head><body>{open(svg_path).read()}</body></html>'
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=3)
    pg.set_content(html); pg.wait_for_timeout(300)
    pg.screenshot(path=base + ".png", clip={"x": 0, "y": 0, "width": W, "height": H})
    pg.pdf(path=base + ".pdf", width=f"{W}px", height=f"{H}px", print_background=True, prefer_css_page_size=True)
    # overflow check: every text node inside the viewBox and inside its nearest rect when the rect is a port box
    bad = pg.evaluate("""() => { const svg = document.querySelector('svg'); const r = svg.getBoundingClientRect(); const out = [];
      for (const t of svg.querySelectorAll('text')) { const b = t.getBoundingClientRect(); if (b.right > r.right - 2 || b.left < r.left + 2) out.push(['edge', t.textContent.slice(0, 50)]); }
      return out; }""")
    print("text outside the canvas:", bad)
    # ports: text wider than its box
    wide = pg.evaluate("""() => { const out = []; const rects = [...document.querySelectorAll('rect')];
      for (const t of document.querySelectorAll('text')) { const b = t.getBoundingClientRect();
        const host = rects.find(q => { const c = q.getBoundingClientRect(); return c.left <= b.left + 1 && c.top <= b.top + 1 && c.bottom >= b.bottom - 1 && c.width < 700 && c.height < 40; });
        if (host) { const c = host.getBoundingClientRect(); if (b.right > c.right - 2) out.push([t.textContent.slice(0, 60), Math.round(b.right - c.right)]); } }
      return out; }""")
    print("text wider than its box:", wide)
    b.close()
