"""Pipeline figures of software_use_simulation (step 1): one overview and three stage figures, drawn with the sites' figlib.
Run with any python from this folder's parent: python figures/build_figures.py → fig1…fig4 .svg + figures.json + figures.md.
Every label is a real value of the code or of the smoke run of 2026-11-23 (blender_donut_materials, 27 ticks)."""
import json
from pathlib import Path

from figlib import Fig

HERE = Path(__file__).resolve().parent
LEGEND = [("a", "Blender's window and data"), ("b", "the dataset: tasks, files, mistakes"), ("neutral", "our code")]
FIGS = []


def fig(file, title, sources, description):
    def deco(fn):
        FIGS.append({"file": file, "title": title, "sources": sources, "description": description, "draw": fn})
        return fn
    return deco


@fig("fig1-overview.svg", "The whole simulator: a sentence in, a frame and a scene graph out", "swsim/engine.py; blender/server.py; blender/ui.py",
     ["Read it top to bottom. A sentence from the user agent (in step 1 the fake user that replays a task) is parsed against the listed "
      "forms; anything else comes back as a refusal with the forms. A parsed sentence is bound to the open file (which object `the icing` "
      "is) and expanded into a short UI program: the cursor travels, a menu pops, an operator runs. One step runs per tick of 1.2 s.",
      "Inside Blender a small server executes the steps on the real window, lets it redraw, and copies the virtual display's framebuffer "
      "into a PNG with the cursor drawn in. The same tick returns the scene graph: every object with its vertices, modifiers, materials "
      "and keyframes, plus the window's workspace, shading and mode. Sub-goals are conditions on that graph and are re-checked every tick."])
def draw_overview(f):
    f.box(40, 20, 600, "User agent (step 1: a fake that replays the task)", "says one sentence per turn", "e.g. “add a subdivision surface modifier to the donut”", color="b")
    f.arrow((340, 99), (340, 137))
    f.group(40, 140, 600, 256, "The engine, outside Blender")
    f.box(60, 180, 270, "Parser", "40 families, 8 aliases, templates", "e.g. refused: “make me a donut”")
    f.box(370, 180, 250, "Binding", "object words → the file's objects", "e.g. the donut → Torus.001")
    f.arrow((334, 218), (366, 218))
    f.arrow((190, 259), (190, 297))
    f.box(60, 300, 560, "UI program", "warp → menu → operator or property set, one step per tick", "e.g. wrench tab · Add Modifier menu · modifier_add(SUBSURF): 5 ticks")
    f.arrow((340, 399), (340, 437))
    f.box(40, 440, 600, "One tick: run the due step, then capture", "1.2 s of simulated time; a real tick ≈ 0.4 s")
    f.arrow((340, 499), (340, 537))
    f.group(40, 540, 600, 256, "Inside the Blender window (Xvfb, software OpenGL)")
    f.box(60, 580, 270, "Step executor", "runs the step on the live window", "e.g. the Add Modifier menu pops", color="a")
    f.box(370, 580, 250, "Framebuffer capture", "the display's pixels → PNG + cursor", "e.g. frame_00005.png, 1920 × 1080", color="a")
    f.arrow((334, 618), (366, 618))
    f.arrow((190, 659), (190, 697))
    f.box(60, 700, 560, "Scene graph", "objects, modifiers, materials, keyframes, instances; the window's state", "e.g. Torus.001.modifiers.subsurf.levels = 1", color="a")
    f.arrow((340, 799), (340, 837))
    f.box(40, 840, 600, "Sub-goals and the record", "conditions on the graph, re-checked every tick; frames, actions, states", "e.g. 4 of 4 sub-goals · 27 ticks · 27 frames")
    f.legend(LEGEND)


@fig("fig2-sentence.svg", "From a sentence to UI steps: the parser, the binding, the plan", "swsim/actions.py; blender/ui.py; config/families/blender.yaml; config/ui_anchors.yaml",
     ["The sentence is matched against the families' templates in table order, then the aliases; a slot such as <modifier> accepts only the "
      "listed words, so the arguments come out typed. The object word is resolved on the current scene graph: a role from the program "
      "(the donut = Torus.001), an exact name (torus.002), a base name when it is unique, or the camera by type; an ambiguous or unknown "
      "word is refused with the names that exist.",
      "The plan is a list of whole-tick steps. Every plan starts with a warp: the cursor travels to an anchor measured on the factory "
      "layout (the wrench tab, the Add Modifier button) or computed live (an object's projected position, an outliner row, a frame on "
      "the timeline). Menus really pop open; moving the cursor away closes them. When the object is not yet active, two steps come first: the "
      "cursor goes to its outliner row and clicks it, because the properties editor shows the active object's tabs."])
def draw_sentence(f):
    f.box(40, 20, 600, "Sentence", None, "e.g. “add a subdivision surface modifier to the donut”")
    f.arrow((340, 79), (340, 117))
    f.group(40, 120, 600, 216, "Parse")
    f.row(60, 160, 560, "template", "add a <modifier> modifier to <object>", split=120)
    f.row(60, 200, 560, "family", "add_modifier, number 23 of 40; the alias “subdivide the donut” maps here", split=120)
    f.row(60, 240, 560, "args", "modifier = subdivision surface · object = the donut", split=120)
    f.row(60, 280, 560, "otherwise", "a Refusal: “not a sentence I know; use one of the listed forms” + the forms", split=120)
    f.arrow((340, 339), (340, 377))
    f.group(40, 380, 600, 136, "Bind the object word on the current graph")
    f.row(60, 420, 560, "roles", "the program's names map: donut → Torus.001, icing → Torus.002", split=120)
    f.row(60, 460, 560, "names", "an exact name · a unique base name (sphere → Sphere) · a type (the camera)", split=120)
    f.arrow((340, 519), (340, 557))
    f.group(40, 560, 600, 256, "Plan: five whole-tick steps")
    f.row(60, 600, 560, "1 warp", "the wrench tab of the properties editor (anchor props:tab:MODIFIER)", split=120)
    f.row(60, 640, 560, "2 set", "the properties editor shows the modifier tab", split=120)
    f.row(60, 680, 560, "3 warp", "the Add Modifier button (anchor props:add_modifier)", split=120)
    f.row(60, 720, 560, "4 menu", "the Add Modifier menu pops open under the cursor", split=120)
    f.row(60, 760, 560, "5 op", "object.modifier_add(type=SUBSURF) on Torus.001", split=120)


@fig("fig3-tick.svg", "One tick inside Blender: run the step, redraw, capture, read the state", "blender/server.py; blender/execute.py; blender/capture.py; blender/state.py",
     ["The client sends `tick`. In the next timer callback the server runs the due step with the right editor as context (the 3D "
      "viewport, the properties editor, the node editor) and tags every area for redraw. A quarter of a second later, after the window "
      "has redrawn, it reads the virtual display's framebuffer file, draws the cursor arrow at the last warp, writes the PNG and "
      "serialises the scene graph. Blender's own screenshot operator is black under software OpenGL, which is why the framebuffer file "
      "is read instead.",
      "A step that cannot run (a modifier on the camera, an extrude outside edit mode) raises with the reason; the rest of that action's "
      "steps are dropped and the action is reported failed with the reason, exactly like a refused sentence."])
def draw_tick(f):
    f.box(40, 20, 600, "tick (one JSON line from the engine)", "the engine waits for the reply; a real tick ≈ 0.4 s, the first material preview ≈ 6 s")
    f.arrow((340, 79), (340, 117))
    f.group(40, 120, 600, 256, "Timer callback 1")
    f.box(60, 160, 560, "Run the due step", "with the right editor as context; a sculpt step runs one stroke", "e.g. warp · menu · op · set · mode · sculpt · hold", color="a")
    f.arrow((340, 239), (340, 277))
    f.box(60, 280, 270, "Failure: the action stops", "its remaining steps are dropped", "e.g. “modifiers go on meshes”", color="fail")
    f.box(370, 280, 250, "Redraw", "every area is tagged; Blender draws", color="a")
    f.arrow((340, 379), (340, 417))
    f.group(40, 420, 600, 216, "Timer callback 2, 0.25 s later")
    f.box(60, 460, 270, "Capture", "framebuffer → PNG with the cursor", "e.g. 14 ms read, 50 ms write", color="a")
    f.box(370, 460, 250, "Scene graph", "objects, materials, node groups", "e.g. 4 nodes + the window node", color="a")
    f.arrow((190, 539), (190, 557))
    f.arrow((495, 539), (495, 557))
    f.box(60, 560, 560, "Reply to the engine", "tick, t, the frame path, the graph, the running step, steps finished or failed", color="a")


@fig("fig4-graph.svg", "The state as a scene graph, and a sub-goal on it", "blender/state.py; swsim/graph.py; config/programs/blender_donut_materials.yaml",
     ["Every tick the file is serialised into nodes with attributes: one node per object (type, vertex count, location, scale, smooth "
      "shading, the modifiers by type with their settings, the materials and the first base colour, the keyframes, the instances the "
      "geometry nodes produce), one per material, and a `blender` node for the window (workspace, shading, mode, frame, the active "
      "object). A sub-goal is a conjunction of conditions on these attributes; a node that does not exist yet, or a modifier that is "
      "absent, makes the condition false rather than an error.",
      "Because the graph is re-read every tick, a sub-goal can go true and false again; the record keeps when it was first true and "
      "last true. The example is the materials task's second sub-goal; the last two graph rows are from the fall and sprinkles tasks."])
def draw_graph(f):
    f.group(40, 20, 600, 296, "Graph at tick 27 of the materials run (excerpt)")
    f.row(60, 60, 560, "blender", "workspace Shading · shading MATERIAL · mode OBJECT · active Torus.002", split=150, color="a")
    f.row(60, 100, 560, "Torus.001", "MESH · 768 verts · no modifiers · material donut-base · colour r 0.45", split=150, color="a")
    f.row(60, 140, 560, "Torus.002", "MESH · 1263 verts · solidify thickness 0.07 · material frosting", split=150, color="a")
    f.row(60, 180, 560, "frosting", "a material node: base colour r 0.9 g 0.4 b 0.6 · 1 user", split=150, color="a")
    f.row(60, 220, 560, "a fall run", "Torus.001.keyframes [1, 24] · keyframe_z_drop 2.0", split=150, color="a")
    f.row(60, 260, 560, "a sprinkles run", "Torus.002.nodes.has_distribute true · instances 57", split=150, color="a")
    f.arrow((340, 319), (340, 357))
    f.group(40, 360, 600, 176, "Sub-goal icing_material (when: end)")
    f.row(60, 400, 560, "atom 1", "Torus.002.n_materials ≥ 1", split=150)
    f.row(60, 440, 560, "atom 2", "Torus.002.material ≠ donut-base", split=150)
    f.row(60, 480, 560, "record", "first true tick 19 · last true tick 27 · true at the end · satisfied", split=150)
    f.arrow((340, 539), (340, 577))
    f.box(40, 580, 600, "Progress", "4 of 4 sub-goals satisfied → success; the page shows when each turned true", "e.g. donut_material 6 · icing_material 19 · colors 23 · preview 27")


def main():
    rows = []
    for spec in FIGS:
        f = Fig(spec["title"])
        spec["draw"](f)
        f.save(HERE / spec["file"])
        rows.append({k: spec[k] for k in ("file", "title", "sources", "description")})
    (HERE / "figures.json").write_text(json.dumps({"scope": "the simulator of step 1: a sentence becomes UI steps on the real Blender window, a frame and a scene graph come back; the agents are fakes",
                                                    "running_example": "blender_donut_materials, smoke run 515801 (27 ticks): “add a subdivision surface modifier to the donut” and sub-goal icing_material",
                                                    "figures": rows, "examples_from_run": ["the graph excerpt and sub-goal ticks: smoke 515801 and the fixture graphs"],
                                                    "illustrative": ["the fall and sprinkles rows of figure 4 (their demo runs were pending when drawn)"]}, indent=1))
    md = ["# software_use_simulation: pipeline figures", "", f"**Scope:** the simulator of step 1.", ""]
    for i, r in enumerate(rows, 1):
        md += [f"## Figure {i}. {r['title']}", f"![Figure {i}]({r['file']})", f"*Source: {r['sources']}*", "", *r["description"], ""]
    (HERE / "figures.md").write_text("\n".join(md))
    print("figures:", [r["file"] for r in rows])


if __name__ == "__main__":
    main()
