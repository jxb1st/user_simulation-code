# software_use_simulation — design (2026-11-23)

**Intent.** The digital counterpart of `human_device_simulation`: a simulated novice uses a real software application while an assistant
watches the screen, so the "digital world" interactive model can be trained and tested at scale. First software: Blender 4.5 LTS, on
the four Blender tasks of the DigitalCoach dataset (Berkeley HCI, EMNLP 2026, CC-BY-4.0: 17 coached sessions of the donut tutorial).
Step 1 (this design): action space, simulation, one clip per action, the four task programs with sub-goals, a novice-error catalogue,
and the engine / user-agent / assistant-agent / record interfaces, exercised by fake agents only. Step 2 (later, like
`coffee_user_simulation`): the Gemini user and assistant on this engine. The page is published at
https://jxb1st.github.io/software_use_simulation/ when step 1 is done.

**User decisions (2026-11-23).** Blender first; the assistant must see the complete application window; no agent is connected in
step 1; experiment name `software_use_simulation` (other software joins the same site later, one tab each, like the devices); the
mouse follows scripted paths and menus really pop open (no pixel-level input injection); all four tasks.

## Goals, non-goals, anti-goals

- Goals: the full Blender window at 1920×1080 as the only observation; a constrained sentence vocabulary with refusals and accepted
  forms; the same YAML formats, parser, program loader and sub-goal evaluator as the device simulation; an engine with
  `CoffeeEngine`'s surface so the coffee loop's rollout code can drive it in step 2; a record identical to `record.json`.
- Non-goals: pixel-level clicking (xdotool), sculpt-quality geometry, Cycles renders, any model call, any evaluation metric.
- Anti-goals: a fake UI drawn by us (the screen must be Blender's own); replaying the dataset's human sessions (its input events have
  no widget names; the dataset gives tasks, mistakes, coach references and initial files, not trajectories to copy).

## Constraints

- Tillicum: no root, no Xvfb package on the nodes, Mesa 25.2 with llvmpipe present. Xvfb comes from the conda-forge CDT package
  `xorg-x11-server-xvfb-cos7-x86_64` (+ `openssl-libs-cos7-x86_64`) in env `/gpfs/projects/embodied3d/jianxu/conda/envs/software_use`.
  Everything that draws runs in a `debug`-QoS MIG job (1/7 H200, CPU-bound software GL); the login node only edits, tests the parser
  and builds the page.
- Blender 4.5.14 LTS at `/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender` (the device simulation's copy);
  the dataset files were saved by Blender 5.0 and open in 4.5 (verified: objects, modifiers, materials, actions all read).
- Public page: English, no IVG / CookSim / Gym names, no cluster paths, no key. The dataset may be named and cited.

## Approaches considered

1. **Display.** (a) Xvfb from conda + Mesa llvmpipe, Blender's own GUI — picked: no root, nothing to build, software GL is enough for
   one 1080p frame per 1.2 s tick. (b) Apptainer image with Xvfb (e.g. the Playwright image) and the host's Blender bound in — the
   fallback if (a) fails on a node. (c) Offscreen `bpy` render without a UI — rejected by the user (the UI is the point).
2. **Making actions visible.** (a) Scripted cursor paths + real menu pop-ups (`wm.call_menu`) + operator calls + panel switches,
   one screenshot per tick with a cursor sprite composited at the warped position — picked. (b) Synthetic X input (xdotool) driving
   the real widgets — more faithful, a week more, deferred. (c) Operators only, no cursor, no menus — too little for coaching about
   "where the button is".
3. **Process model.** (a) Blender GUI as a server (JSON lines over a local TCP socket, a `bpy.app.timers` loop executing UI steps),
   the engine as a client in a normal Python process — picked: the loop code stays Blender-free and testable, and step 2 keeps the
   coffee loop's structure. (b) Everything inside Blender's Python — simpler but drags Gemini, the record and the tests into Blender.

## The parts

### 1. Server inside Blender (`blender/server.py`)

Started by `blender --factory-startup -noaudio --window-geometry 0 0 1920 1080 --python blender/server.py -- --port N --out DIR`.
Factory startup gives a deterministic layout (Layout workspace: 3D viewport, outliner, properties, timeline). A timer (20 Hz) reads
commands and advances the running UI program one step per tick boundary. Commands: `reset(file)`, `issue(steps)`, `tick()` (advance
1.2 s: run the due UI steps, take the screenshot, composite the cursor, return the frame path and the state snapshot), `state()`,
`save(path)`, `quit`. A screenshot is `bpy.ops.screen.screenshot` of the whole window; the cursor sprite is drawn by PIL at the last
warp position (the window capture has no pointer). The server never parses sentences; it executes UI steps.

### 2. Action space (`config/families/blender.yaml`, `config/procedures/blender.yaml`)

Same three layers and the same template syntax as `coffee_machine.yaml`, parsed by the device simulation's `family_set` with new
slot patterns registered for this software: `object` (the donut, the icing, the sprinkle, the camera, …: names from the live state),
`axis` (X | Y | Z), `amount` (a number with m, cm, degrees, %, or none), `count`, `primitive` (torus | uv sphere | cube | plane | …),
`modifier` (subdivision surface | solidify | geometry nodes), `property` (a named control: thickness, offset, levels, density, scale,
seed, …), `value`, `color` (a named colour or hex), `workspace` (Layout | Modeling | Sculpting | Shading | Animation | Geometry Nodes),
`shading` (solid | material preview | wireframe | rendered), `mode` (object | edit | sculpt), `frame` (an integer), `node` (a geometry
node type), `brush` (inflate | grab | smooth | draw). Primitives (about 24), each one verb, one target, at most one quantity:

| group | primitive sentences (templates) | UI program (what the screen shows) |
|---|---|---|
| navigation | `switch to the <workspace> workspace`, `set the viewport shading to <shading>`, `orbit the view <amount> to the left/right`, `zoom in/out`, `frame the <object>` | cursor to the workspace tab / shading buttons, the click's effect |
| selection, mode | `select the <object>`, `select everything`, `deselect everything`, `enter <mode> mode`, `leave <mode> mode` | cursor to the object in the viewport / outliner row, orange outline, mode dropdown |
| mesh | `add a <primitive>`, `add a <primitive> with <property> <value>`, `delete the selection`, `extrude <amount> along <axis>`, `duplicate the <object>`, `separate the selection`, `shade the <object> smooth`, `turn proportional editing on/off` | Add menu pops (Shift+A's menu), the operator panel in the corner |
| transform | `move the <object> <amount> along <axis>`, `rotate the <object> <amount> around <axis>`, `scale the <object> by <amount>`, `scale the <object> by <amount> along <axis>` | the gizmo / header; the result over 1–2 ticks |
| modifiers | `add a <modifier> modifier to the <object>`, `set the <property> of the <modifier> modifier to <value>`, `apply the <modifier> modifier`, `move the <modifier> modifier up/down` | properties editor jumps to the wrench tab, the Add Modifier menu pops, the panel fields |
| sculpt | `sculpt the <object> with the <brush> brush <count> strokes` | Sculpting workspace, a stroke of a few ticks |
| material | `add a new material to the <object>`, `set the base color of the <object> to <color>`, `name the material <name>` | material tab, the New button, the colour field |
| animation | `go to frame <frame>`, `insert a location keyframe for the <object>`, `set the end frame to <frame>`, `play the animation` | timeline cursor, the keyframe diamonds, I key's menu |
| geometry nodes | `add a geometry nodes modifier to the <object>`, `add a <node> node`, `connect <node> to <node>`, `set the <property> of the <node> node to <value>`, `set the instance of the instance node to the <object>` | Geometry Nodes workspace, the Add menu of the editor, wires |
| generic | `wait <dur>`, `read the <property> of the <object>`, `undo`, `look at the <object>` | nothing changes / one undo step |

Aliases map a second wording to one primitive (`shift-A`-style phrases, `subdivide the donut` → add a subdivision modifier);
procedures (`thicken the icing`, `scatter the sprinkles`, `drop the donut`) expand to primitive lists at load time and never reach the
parser. Any other sentence shape is refused with a reason and the accepted forms, exactly as in the device simulation.

### 3. UI programs (`blender/programs.py`, `config/ui_anchors.yaml`)

A primitive expands to UI steps, each lasting whole ticks: `warp(anchor)` (the cursor travels to a UI anchor: a header pulldown, a
properties tab, an outliner row, the object's projected position; 1 tick), `menu(name)` (a real pop-up; 1 tick), `op(id, args)` /
`set(path, value)` (the change; 1 tick), `hold(n)`. Anchors are relative positions inside the live `area`/`region` rectangles, so a
different window size still finds them. A step that fails in Blender (no active object, wrong mode) makes the whole action fail with
that reason: the state machine's equivalent of a refused press.

### 4. State as a scene graph (`blender/state.py`, `swsim/graph.py`)

Every tick the server serialises bpy data into the same node/attribute shape the sub-goal evaluator reads: one node per object
(type, vertex count, location, rotation, scale, mode, selected, active, modifiers in order with their key parameters, material names,
keyframe frames), per material (base colour), per node group (node types and links), plus a `ui` node (workspace, shading, current
frame, proportional editing). Sub-goals are `node / attr / min / max / equals` conditions on this graph, evaluated every tick; a
sub-goal can therefore go false again, which the coffee loop could not express (the over-steamed latte).

### 5. Tasks (`config/programs/blender_*.yaml`, `assets/*.blend`)

The four DigitalCoach Blender tasks as programs, each with the dataset's task text as `goal`, an initial file and sub-goals:

| program | initial file | sub-goals (to be pinned from the task text and the final snapshots) |
|---|---|---|
| `blender_donut_base` (0201) | the dataset's first snapshot of session C3L3 (default scene) | a torus; subdivision modifier; smooth shading; an icing object separated from the top half; solidify on the icing; sculpted drips |
| `blender_donut_materials` (0202) | first snapshot of 0202/C3L3 (donut + icing with solidify) | two materials; donut material on the donut; icing material on the icing; viewport in material preview |
| `blender_donut_fall` (0203) | first snapshot of 0203/C3L3 | keyframes at two frames; z decreases; the Animation workspace used |
| `blender_donut_sprinkles` (0204) | first snapshot of 0204/C3L3 | a sprinkle mesh; geometry nodes on the icing with distribute + instance nodes; density and scale set; instances exist |

### 6. Novice-error catalogue (`config/errors/blender.yaml`)

From the coach "Diagnosis" turns of the 17 sessions (310 turns; raw extraction in the task's plans folder): each entry has an id,
the words a coach used, the symptom on screen, the injection (`drop` a step / `replace` a step / `param` change), where in which
program it can fire, and whether it is visible in a frame. Step 1 writes the catalogue and the engine's `inject()`; scheduling and
takeover rules come with step 2.

### 7. Interfaces for step 2 (`swsim/`)

- `SoftwareEngine`: `issue(sentence) → IssueResult(text, status, feedback, sim_t0, sim_t1, ticks, steps, family)`, `idle_tick()`,
  `frame_bytes(tick)`, `state_text_completed() / state_text_planned()`, `progress()`, `graph()`, `inject(spec)`, `save()`; the same
  names as `CoffeeEngine` so `rollout.Episode` can take it with no change beyond the frame composite.
- `FakeUser` replays a program's sentences in order (one per turn) and answers with the `UserReply` contract; `FakeAssistant` returns
  an empty `AssistantReply`. Both live in `swsim/fakes.py`; the real agents are step 2.
- `record.json` / `states.jsonl` written by the same writer shape as the coffee loop (conversation, moves, injections, actions with
  t_issue / t_done / status / feedback, subgoals with first_true and last_true, outcome, ticks).
- `python -m swsim run --program blender_donut_base --fake` runs one program end to end on a MIG node and writes frames, record, mp4.

### 8. Clips and demo videos

One clip per primitive (`config/primitive_clips.yaml`: the sentence, the initial file, the ticks to show) and one demo video per task
program with a sub-goal timeline, all screenshots at 0.8 s per tick like the coffee page. Rendered by
`submit_jobs/software_use_simulation_clips.slurm` (debug QoS, MIG, array over clips).

### 9. Page (`page/content.yaml`, `page/build_site.py` → `page/software_use_simulation/`)

Sections: what this is (one paragraph, the device-simulation link) · the window the assistant sees (one annotated screenshot) ·
Action space (one entry per primitive: clip, forms, meaning; aliases; procedures) · Tasks (four programs: goal, steps, sub-goal
timeline, demo video) · What a novice gets wrong (the catalogue, with the sessions it came from) · Interfaces and the record ·
Where the tasks come from (DigitalCoach, cited) · Reproduce. Wide page, 18 px type, margin notes for secondary definitions, plain
words, no file names in the text.

### 10. Tests

CPU-only pytest on the login node: parser (every family's accept/refuse examples, every alias, every procedure's example args),
program loading, the graph mapping from saved JSON snapshots, sub-goal evaluation, the record writer, the fakes. Blender-side
checks run as `blender -b --python` unit scripts on the login node (state serialisation of the four initial files). The UI programs
are verified by the clips themselves, looked at frame by frame before publishing.

## Left to the builder

Exact anchor positions, tick budgets per step, the cursor sprite, the sculpt stroke's path, the colour names, how `frame the
<object>` moves the view, the mp4 encoder settings (copy the coffee page's), the page's words.

## Milestones

M1 spike: a screenshot of the full UI with a menu open on a MIG node · M2 server + engine + action space + parser tests + one clip per
primitive · M3 four programs + sub-goals + demo videos + error catalogue · M4 fakes, record, dry run of the four programs · M5 page,
commit, push, live check.

## Step 2 (2026-11-23, user: "把 2 个 agent 加进去"): the closed loop on the Blender engine

The coffee loop's protocol, copied as data with Blender's nouns, on `SoftwareEngine`:

- `swsim/loop/`: prompts (the coffee texts with "barista / coffee bar / two cameras" → "a person using Blender / the Blender window /
  one screenshot per tick"), cases (config/cases.yaml: one case per task with two scheduled mistakes from config/errors/blender.yaml),
  personas (the same statement bank, nouns adapted), events (Scheduler / Takeover verbatim), user_agent and assistant_agent (the same
  reply contracts and turn builders; the "in your hands" line becomes "active object and mode"), frames (1920×1080 PNG → 1280×720 JPEG),
  rollout (the coffee tick order on SoftwareEngine: no bake, no final render; the demo mp4 from the frames), cli (`episode`, `dry-run`).
- Gemini clients and the JSON parser are imported from the coffee loop (`userloop.gemini`); the key from the device sim's helper.
- Mistake classes keep the coffee loop's eight flag names for grading; each catalogue entry maps to one (omit_subgoal | mis_prep | …).
- Runs: 4 cases × 3 personas = 12 episodes, one array job on MIG (normal QoS, ≤ 40 min each); the page gets a "The loop" section.
- Out of scope, as before: metrics and judges; resume (episodes are a few minutes).
