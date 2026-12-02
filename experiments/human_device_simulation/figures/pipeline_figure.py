"""Paper figure: the closed loop in three parts (user agent · simulation · assistant agent) with every input and output
as a labelled port. Writes a standalone SVG and an HTML page that embeds the same drawing."""
import html
from pathlib import Path

W, H = 1480, 600
ACC, ACC_FILL = "#c8641e", "#fbeee2"
INK, MUTE, LINE = "#111111", "#666666", "#333333"
F = "Liberation Sans, Arial, Helvetica, sans-serif"
out = []
def e(s): return html.escape(s, quote=False)
def rect(x, y, w, h, fill="#fff", stroke=LINE, sw=1, r=3, dash=None, extra=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}{extra}/>')
def text(x, y, s, size=10.5, fill=INK, weight="normal", anchor="start", style="normal", family=F):
    out.append(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}" font-style="{style}">{e(s)}</text>')
def rich(x, y, parts, size=10.5, anchor="start"):
    """parts: list of (string, style) with style in {"n","b","i","m"} (normal, bold, italic muted, mono)."""
    spans = []
    for s, st in parts:
        attrs = {"n": "", "b": ' font-weight="bold"', "i": f' font-style="italic" fill="{MUTE}"', "m": ' font-family="Menlo, Consolas, monospace" font-size="9.5"'}[st]
        spans.append(f"<tspan{attrs}>{e(s)}</tspan>")
    out.append(f'<text x="{x}" y="{y}" font-family="{F}" font-size="{size}" fill="{INK}" text-anchor="{anchor}">{"".join(spans)}</text>')
def line(pts, sw=1.1, stroke=LINE, head=True, tail=False, dash=None):
    d = " ".join(f"{x},{y}" for x, y in pts)
    m = (' marker-end="url(#ah)"' if head else "") + (' marker-start="url(#at)"' if tail else "")
    da = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<polyline points="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"{m}{da}/>')
def port(x, y, w, s, kind="in", example=None, h=24):
    """A labelled port box: in = white with a grey stroke, out = light grey fill, core = accent."""
    fill, stroke, sw = {"in": ("#ffffff", "#8a8a8a", 1), "out": ("#e9e9e9", "#555555", 1), "core": (ACC_FILL, ACC, 1.6), "dash": ("#ffffff", "#8a8a8a", 1)}[kind]
    rect(x, y, w, h, fill, stroke, sw, dash="4 3" if kind == "dash" else None)
    parts = [(s, "b" if kind == "core" else "n")]
    if example:
        parts.append(("   " + example, "i"))
    rich(x + 8, y + h / 2 + 3.8, parts)
def label(x, y, s):
    text(x, y, s, 9, MUTE, "bold")                      # the small IN / OUT group labels

# ---------------------------------------------------------------- frame
out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
           'aria-label="Closed loop: a simulated user agent issues semantic commands to the simulation, which returns execution feedback and video; the assistant agent watches the video and speaks to the user.">')
out.append('<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
           f'<path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker>'
           '<marker id="at" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
           f'<path d="M10,0 L0,5 L10,10 z" fill="{LINE}"/></marker></defs>')
out.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')

Y0, Y1 = 92, 548
U = (20, 270); S = (370, 740); A = (1190, 270)
for (x, w), name, sub in ((U, "User agent", "simulated human · language model (Gemini 3.8 Flash)"),
                          (S, "Simulation", "scene graph · rule-based device logic · trajectory baker · renderer — deterministic except grounding"),
                          (A, "Assistant agent", "model under test · vision-language model")):
    rect(x, Y0, w, Y1 - Y0, "#fdfdfd", LINE, 1.2, r=6)
    text(x + 14, Y0 + 24, name, 14, INK, "bold")
    text(x + 14, Y0 + 39, sub, 9, MUTE)

# ---------------------------------------------------------------- user agent
ux, uw = U[0] + 14, U[1] - 28
label(ux, 156, "IN")
port(ux, 162, uw, "conversation (assistant's guidance)", "in")
port(ux, 192, uw, "task goal + persona (private)", "in")
port(ux, 222, uw, "environment rules + action vocabulary", "in")
port(ux, 252, uw, "private state: display, door, hands, queue", "in")
port(ux, 282, uw, "past commands + their execution feedback", "in")
line([(ux + uw / 2, 306), (ux + uw / 2, 322)])
port(ux, 324, uw, "LLM turn → utterance · move · plan", "core", h=30)
line([(ux + uw / 2, 354), (ux + uw / 2, 370)])
label(ux, 380, "OUT")
port(ux, 386, uw, "semantic command", "out", "“turn the dial to 1:30”")
port(ux, 416, uw, "utterance or silence  →  conversation", "out")
port(ux, 446, uw, "plan update  →  own queue", "out")
label(ux, 498, "IN")
port(ux, 504, uw, "execution feedback", "in", "ok · dial 0:00 → 1:30")
# the feedback feeds the next turn's state: a loop along the inner-left edge
line([(ux, 516), (ux - 7, 516), (ux - 7, 294), (ux, 294)], stroke=MUTE)

# ---------------------------------------------------------------- simulation
sx, sw_ = S[0] + 14, S[1] - 28
label(sx, 156, "IN")
port(sx, 162, 300, "semantic command", "in", "“turn the dial to 1:30”")
stages = [("parse", ["sentence → family,", "phrases, quantity", "(rules)"], False),
          ("ground", ["phrase → entity id", "“the dial” → dial", "(language model)"], True),
          ("check + logic", ["preconditions;", "device state machine", "1:30 → 0.90 rad (rules)"], False),
          ("expand", ["primitive steps:", "look, reach, grasp,", "rotate / press, release"], False),
          ("bake", ["100 Hz body + device", "trajectory; press", "contact test (MuJoCo)"], False),
          ("render", ["egocentric, external,", "detail cameras", "(Blender)"], False)]
bw, gap, by, bh = 106, 15, 222, 92
centers = []
for i, (name, notes, acc) in enumerate(stages):
    x = sx + i * (bw + gap)
    rect(x, by, bw, bh, ACC_FILL if acc else "#ffffff", ACC if acc else LINE, 1.6 if acc else 1)
    text(x + bw / 2, by + 17, name, 10.5, INK, "bold", "middle")
    for k, n in enumerate(notes):
        text(x + bw / 2, by + 36 + 13 * k, n, 8.6, MUTE if not (acc and k == 2) else ACC, "normal", "middle", "italic" if n.startswith("“") else "normal")
    centers.append(x + bw / 2)
    if i < len(stages) - 1:
        line([(x + bw, by + bh / 2), (x + bw + gap, by + bh / 2)])
line([(sx + 60, 186), (sx + 60, by)])                       # command → parse
label(sx, 480, "OUT")
port(sx, 486, 290, "execution feedback", "out", "ok · dial 0:00 → 1:30")
port(sx + 302, 486, 150, "scene-graph state", "dash", None)
text(sx + 310, 526, "→ task predicates (evaluation)", 8.6, MUTE)
port(sx + 464, 486, sw_ - 464, "video frames", "out", "egocentric + external")
line([(centers[2], by + bh), (centers[2], 486)])            # check → feedback
text(centers[2] + 8, 345, "accepted: steps continue →", 8.6, MUTE)
text(centers[2] + 8, 358, "rejected: no steps, feedback only", 8.6, MUTE)
text(centers[2] + 8, 371, "(reason, candidates)", 8.6, MUTE)
line([(centers[2], 440), (sx + 377, 440), (sx + 377, 486)], dash="3 3", stroke="#8a8a8a")   # state branch
line([(centers[5], by + bh), (centers[5], 486)])            # render → video
text(centers[5] - 8, 345, "one frame per", 8.6, MUTE, anchor="end")
text(centers[5] - 8, 358, "camera and tick", 8.6, MUTE, anchor="end")

# ---------------------------------------------------------------- assistant agent
ax, aw = A[0] + 14, A[1] - 28
label(ax, 156, "IN")
port(ax, 162, aw, "conversation (user's utterances)", "in")
port(ax, 192, aw, "sampled video frames + timestamp", "in")
port(ax, 222, aw, "task instruction + rules + vocabulary", "in")
port(ax, 252, aw, "own previous output (memory)", "in")
line([(ax + aw / 2, 276), (ax + aw / 2, 322)])
port(ax, 324, aw, "VLM turn → text + progress record", "core", h=30)
line([(ax + aw / 2, 354), (ax + aw / 2, 370)])
label(ax, 380, "OUT")
port(ax, 386, aw, "spoken guidance or silence  →  conversation", "out")
text(ax + 8, 428, "“Now press +30s / Start.”", 9.5, MUTE, style="italic")
port(ax, 446, aw, "progress record · error flag (private)", "out")
text(ax + aw / 2, 522, "no action channel to the simulation", 9.5, MUTE, anchor="middle", style="italic")

# ---------------------------------------------------------------- between the parts
# command: user OUT → simulation IN
line([(ux + uw, 398), (340, 398), (340, 174), (sx, 174)], sw=1.4)
# feedback: simulation OUT → user IN (same height)
line([(sx, 498), (ux + uw, 498)], sw=1.4)
# video: simulation OUT → assistant IN
vx = 1150
line([(sx + sw_, 498), (vx, 498), (vx, 204), (ax, 204)], sw=2.4, stroke="#777777")
# conversation: a two-way bracket over the simulation
line([(ux + uw, 174), (320, 174), (320, 56), (1160, 56), (1160, 174), (ax, 174)], sw=1.4, head=True, tail=True)
rich(470, 48, [("user → assistant: ", "b"), ("ask · challenge · accept · reject · answer", "n"), ("   “Which key starts it?”", "i")], 9.5)
rich(970, 48, [("assistant → user: ", "b"), ("spoken guidance or silence", "n"), ("   “Now press +30s / Start.”", "i")], 9.5)
text(740, 72, "conversation · speech only · no action channel", 9, MUTE, anchor="middle", style="italic")

# ---------------------------------------------------------------- legend
lx, ly = 20, 572
rect(lx, ly - 9, 14, 10, ACC_FILL, ACC, 1.4); text(lx + 20, ly, "language-model call", 9, MUTE)
rect(lx + 150, ly - 9, 14, 10, "#fff", "#8a8a8a"); text(lx + 170, ly, "input", 9, MUTE)
rect(lx + 215, ly - 9, 14, 10, "#e9e9e9", "#555"); text(lx + 235, ly, "output", 9, MUTE)
line([(lx + 285, ly - 4), (lx + 315, ly - 4)], sw=1.4); text(lx + 322, ly, "text", 9, MUTE)
line([(lx + 355, ly - 4), (lx + 385, ly - 4)], sw=2.4, stroke="#777"); text(lx + 392, ly, "video", 9, MUTE)
text(lx + 440, ly, "italic: the worked example (microwave, “turn the dial to 1:30”)", 9, MUTE, style="italic")
out.append("</svg>")
svg = "\n".join(out)

FIG = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/results/human_device_simulation/figures")
(FIG / "pipeline_figure.svg").write_text(svg)
page = f"""<title>Closed Loop Figure</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* layout: one print figure on a paper-white sheet, centred on a quiet grey ground; the sheet keeps its print colours in both themes */
:root{{--bg:#ecebe7;--fg:#1a1a1a;--muted:#6b6b6b;--sheet:#ffffff;--rule:#d6d4cf;--accent:#c8641e;--serif:Georgia,"Times New Roman",serif;--sans:Helvetica,Arial,sans-serif}}
@media (prefers-color-scheme: dark){{:root:not([data-theme="light"]){{--bg:#1f1f1e;--fg:#ececea;--muted:#a4a4a0;--sheet:#ffffff;--rule:#3a3a38;color-scheme:dark}}}}
:root[data-theme="dark"]{{--bg:#1f1f1e;--fg:#ececea;--muted:#a4a4a0;--sheet:#ffffff;--rule:#3a3a38;color-scheme:dark}}
body{{background:var(--bg);color:var(--fg);font-family:var(--sans);margin:0;padding-block:28px 40px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}}
main{{max-width:1480px;margin:0 auto}}
h1{{font-family:var(--serif);font-weight:normal;font-size:1.5rem;margin:0 0 4px;text-wrap:balance}}
p.lead{{color:var(--muted);font-size:.9rem;margin:0 0 18px;max-width:70ch}}
figure{{margin:0;background:var(--sheet);border:1px solid var(--rule);padding:18px 18px 10px;overflow-x:auto}}
figure svg{{display:block;width:100%;height:auto;min-width:900px}}
figcaption{{font-family:var(--serif);font-size:.86rem;line-height:1.5;color:#2a2a2a;margin:12px 4px 4px;max-width:140ch}}
figcaption b{{font-weight:bold}}
ul.files{{font-size:.84rem;color:var(--muted);margin:16px 0 0;padding-left:18px}}ul.files code{{color:var(--fg)}}
</style>
<main>
<h1>Closed loop of the human–device simulation</h1>
<p class="lead">Three parts and every input and output as a labelled port. Solid arrows carry text, the grey arrow carries video; the accent marks the three language-model calls. The italic strings are one worked example from the microwave run.</p>
<figure>
{svg}
<figcaption><b>Figure 1. Closed loop.</b> The user agent (a language model playing a person) reads its task, persona, the environment rules and action vocabulary, its private text state and the conversation, and emits one semantic command per turn plus an utterance or silence. The simulation parses the command, resolves its referring phrases with a language model (grounding), checks preconditions and runs the device's state machine, expands the command into primitive steps, bakes a 100 Hz trajectory and renders three cameras. It returns execution feedback (text) to the user agent and video frames to the assistant agent, and exposes its scene-graph state to task predicates. The assistant agent (the model under test) sees sampled frames, the conversation and the public task description, and can only speak: it has no action channel. A rejected command produces no motion, only feedback.</figcaption>
</figure>
<ul class="files">
<li>Vector files for the paper: <code>results/human_device_simulation/figures/pipeline_figure.svg</code> and <code>pipeline_figure.pdf</code>; raster preview <code>pipeline_figure.png</code> (3×).</li>
</ul>
</main>
"""
(FIG / "pipeline_figure.html").write_text(page)
print("svg", len(svg), "bytes")
