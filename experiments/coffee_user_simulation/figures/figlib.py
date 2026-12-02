"""figlib.py - dependency-free SVG helper for pipeline figures on the experiment and benchmark sites.

Same drawing API as the figlib in the paper-pipeline-figures skill (box, row, group, heading, arrow,
label, legend, save), restyled with the sites' design tokens: one serif family, the UW purple as the
first accent, muted gold as the second, brick red only for failure or a threshold. Edit STYLE / PALETTE
to restyle every figure at once, then re-run build_figures.py. Each saved SVG gets its own arrow-marker
id so several figures can be inlined in one HTML page.

Text budgets (characters that fit, from the cw estimates): a box line holds (w - 24) / cw, i.e. for a
600-px box about 73 title / 90 desc / 102 eg characters and for a 200-px box 22 / 27 / 31; a row's right
column holds (w - split - 12) / 5.6, i.e. 66 characters for a 560-px row with the default split=176
(pass a smaller split when the titles are short). budget(kind, width) returns the number.
save() warns about text that is too wide, boxes that overlap, an arrow that crosses a box or a group's
heading band, and an arrow label that sits on a box or on a group heading."""
import re
from pathlib import Path
from xml.sax.saxutils import escape

W = 680  # canvas width; keep content within x = 40..640
SERIF = "'Source Serif 4', Georgia, 'Times New Roman', serif"
SANS = SERIF  # the pages use one family; titles differ by weight, examples by italic
STYLE = {  # cw = estimated px per character, used for the overflow check
    "title": dict(size=14, weight=600, family=SERIF, italic=False, cw=7.8),
    "desc": dict(size=12, weight=400, family=SERIF, italic=False, cw=6.4),
    "eg": dict(size=11, weight=400, family=SERIF, italic=True, cw=5.6),
}
PALETTE = {  # fill, stroke, title colour, body colour  (page tokens: field, ink-3, ink, ink-2 ...)
    "neutral": ("#f3f2ee", "#8b867e", "#1f1d1b", "#5f5b55"),
    "a": ("#ece7f4", "#4b2e83", "#3a2366", "#4b2e83"),      # accent: UW purple
    "b": ("#f4f0e6", "#b7a57a", "#5e5030", "#7a6a45"),      # second series: muted gold
    "fail": ("#f6ebe8", "#9a3b2e", "#7a2e24", "#9a3b2e"),   # failure, wrong, threshold only
}
INK = "#5f5b55"
RULE = "#8b867e"
HEAD_H = 40  # a group's heading band: children start this far below the group's top


def budget(kind, width):
    """How many characters of STYLE[kind] fit in width px (box lines use w - 24, rows w - split - 12)."""
    return int(width / STYLE[kind]["cw"])


def _bbox(x, y, s, kind, anchor):
    st = STYLE[kind]; w = len(s) * st["cw"]
    x0 = x if anchor == "start" else x - w / 2 if anchor == "middle" else x - w
    return (x0, y - st["size"] * 0.8, x0 + w, y + st["size"] * 0.25)


def _hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class Fig:
    def __init__(self, title, desc=""):
        self.title, self.desc = title, desc
        self.el, self.boxes, self.segs, self.warn, self.bottom = [], [], [], [], 0
        self.groups, self.labels = [], []   # (x, y, w, h, label) and (bbox, text) for the save() checks

    def text(self, x, y, s, kind="desc", color=INK, anchor="start", maxw=None):
        """One line of text; y is the baseline."""
        st = STYLE[kind]
        if maxw is not None and len(s) * st["cw"] > maxw:
            self.warn.append(f"text too wide ({len(s) * st['cw']:.0f} > {maxw:.0f}px): {s!r}")
        italic = ' font-style="italic"' if st["italic"] else ""
        self.el.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{st["family"]}" '
            f'font-size="{st["size"]}" font-weight="{st["weight"]}"{italic} fill="{color}">{escape(s)}</text>')
        self.bottom = max(self.bottom, y + 5)

    def _rect(self, x, y, w, h, color, rx):
        fill, stroke = PALETTE[color][:2]
        if x < 40 or x + w > W - 40:
            self.warn.append(f"box at ({x},{y}) leaves the 40..{W - 40} safe area")
        for bx, by, bw, bh in self.boxes:
            if x < bx + bw and bx < x + w and y < by + bh and by < y + h:
                self.warn.append(f"boxes overlap at ({x},{y}) and ({bx},{by})")
        self.boxes.append((x, y, w, h))
        self.el.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
                       f'fill="{fill}" stroke="{stroke}" stroke-width="0.75"/>')
        self.bottom = max(self.bottom, y + h)

    def box(self, x, y, w, title, desc=None, eg=None, color="neutral"):
        """Centred box: title, a short line on what it does, and an 'e.g. ...' example.
        Height is 44 / 56 / 76 for 1 / 2 / 3 lines. Returns (x, y, w, h)."""
        lines = [(s, k) for s, k in ((desc, "desc"), (eg, "eg")) if s]
        h = (44, 56, 76)[len(lines)]
        ys = ((27,), (24, 42), (25, 44, 62))[len(lines)]
        self._rect(x, y, w, h, color, 8)
        tcol, bcol = PALETTE[color][2:]
        self.text(x + w / 2, y + ys[0], title, "title", tcol, "middle", w - 24)
        for (s, k), dy in zip(lines, ys[1:]):
            self.text(x + w / 2, y + dy, s, k, bcol, "middle", w - 24)
        return x, y, w, h

    def row(self, x, y, w, title, eg, color="neutral", split=176):
        """36px row for list-like content: title on the left, example on the right."""
        self._rect(x, y, w, 36, color, 6)
        tcol, bcol = PALETTE[color][2:]
        self.text(x + 16, y + 23, title, "title", tcol, "start", split - 28)
        self.text(x + split, y + 22, eg, "eg", bcol, "start", w - split - 12)
        return x, y, w, 36

    def group(self, x, y, w, h, label, note=None):
        """Dashed container for a stage or a set of related boxes; children start at y + 40."""
        self.el.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="none" '
                       f'stroke="{RULE}" stroke-width="0.75" stroke-dasharray="4 4"/>')
        self.heading(x + 20, y + 27, label, note, x + w - 20)
        self.groups.append((x, y, w, h, label))
        self.bottom = max(self.bottom, y + h)

    def heading(self, x, y, label, note=None, right=None):
        """Bold label with an optional right-aligned note; also used as a sub-header inside a group."""
        self.text(x, y, label, "title", PALETTE["neutral"][2])
        if note:
            self.text(right, y - 1, note, "desc", INK, "end")

    def arrow(self, *pts):
        """Arrow through the points. Keep segments horizontal or vertical, and start and end
        2-4px outside the boxes being connected."""
        self.segs += list(zip(pts, pts[1:]))
        d = "M" + " L".join(f"{x} {y}" for x, y in pts)
        self.el.append(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="1.25" marker-end="url(#arrow)"/>')

    def label(self, x, y, s, eg=None, anchor="start"):
        """Arrow label placed in clear space beside the arrow, with an optional example line.
        Two lines need about 48 px of free vertical room (the lines sit at y and y + 15)."""
        self.text(x, y, s, "desc", INK, anchor)
        self.labels.append((_bbox(x, y, s, "desc", anchor), s))
        if eg:
            self.text(x, y + 15, eg, "eg", INK, anchor)
            self.labels.append((_bbox(x, y + 15, eg, "eg", anchor), eg))

    def legend(self, items):
        """One-line colour key, e.g. [("a", "Model under test"), ("b", "Reference data")]."""
        x, y = 40, self.bottom + 22
        for color, s in items:
            fill, stroke = PALETTE[color][:2]
            self.el.append(f'<rect x="{x}" y="{y}" width="12" height="12" rx="2" fill="{fill}" '
                           f'stroke="{stroke}" stroke-width="0.75"/>')
            self.text(x + 18, y + 10, s, "desc")
            x += 18 + len(s) * STYLE["desc"]["cw"] + 24

    def save(self, path):
        heads = [(gx, gy, gx + gw, gy + HEAD_H, lbl) for gx, gy, gw, gh, lbl in self.groups]
        for (x1, y1), (x2, y2) in self.segs:
            seg = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            for bx, by, bw, bh in self.boxes:
                if _hit(seg, (bx, by, bx + bw, by + bh)):
                    self.warn.append(f"arrow ({x1},{y1})-({x2},{y2}) crosses the box at ({bx},{by})")
            for hx0, hy0, hx1, hy1, lbl in heads:
                if _hit(seg, (hx0, hy0, hx1, hy1)):
                    self.warn.append(f"arrow ({x1},{y1})-({x2},{y2}) crosses the heading band of group {lbl!r}; "
                                     "end it 3 px above the group border or start it 3 px below")
        for bb, s in self.labels:
            for bx, by, bw, bh in self.boxes:
                if _hit(bb, (bx, by, bx + bw, by + bh)):
                    self.warn.append(f"label {s!r} sits on the box at ({bx},{by}); give the arrow more room")
            for hx0, hy0, hx1, hy1, lbl in heads:
                if _hit(bb, (hx0, hy0, hx1, hy1)):
                    self.warn.append(f"label {s!r} sits on the heading of group {lbl!r}")
        h = int(self.bottom + 20)
        mid = "arrow-" + re.sub(r"[^a-z0-9]+", "-", Path(path).stem.lower()).strip("-")
        body = "".join(self.el).replace("url(#arrow)", f"url(#{mid})")
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}">'
               f'<title>{escape(self.title)}</title><desc>{escape(self.desc)}</desc>'
               f'<defs><marker id="{mid}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" '
               f'markerHeight="7" orient="auto"><path d="M2 1L8 5L2 9" fill="none" stroke="{INK}" '
               'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></marker></defs>'
               f'<rect width="{W}" height="{h}" fill="#FFFFFF"/>' + body + "</svg>")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
        for w in self.warn:
            print(f"[{path}] WARNING: {w}")
        return self.warn
