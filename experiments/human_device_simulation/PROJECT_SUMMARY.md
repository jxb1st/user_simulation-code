# Human / Device Simulation: Project Summary

As of 2026-10-14. Author: Jian Xu (with Claude Code). Page: https://jxb1st.github.io/human_device_simulation/

## Overview

human_device_simulation renders a clothed, articulated human operating five household devices from three synchronized cameras, and records the hand motion, every device joint and every key contact as ground truth. It was built between 2026-10-05 and 2026-10-12 on the UW Tillicum cluster (Blender 4.5 Cycles, MuJoCo, H200 GPUs for rendering) and is published at https://jxb1st.github.io/human_device_simulation/: 5 devices, 15 tasks, 14 recorded runs, 42 preview videos.

One recorded run yields: three 960×540 videos of a 15–60 s task (external camera, first-person camera, hand close-up camera); a trajectory record at 30 fps with all 163 bone poses, the hand controls, the camera matrices, every device joint value and the right-hand fingertips; the MuJoCo state of each pressed key at 100 Hz; a manifest with the per-step mechanism label and the physics checks; and an events log of planned steps, effects and measured contacts.

The purpose is a reproducible source of human–device interaction video with exact kinematic and contact annotations for interactive and embodied models. It is not an AI benchmark, not a robot demo and not generative video. Every motion carries the label of the mechanism that produced it (kinematic body, assisted grasp, contact dynamics, device motor, illustrative effect), so a reader can tell what was simulated from what was staged.

## Assets

The scene holds one human, one device, and the props the task needs; every device is described by a generated adapter file that the whole pipeline reads.

**Human.** A MakeHuman body (CC0 meshes) assembled with MPFB 2 in Blender: 163 bones, clothes (shirt, pants, shoes), skin and eyes. An IK layer drives it: a hand target per arm (4-bone chain with a pole), a foot lock per leg, a head look target, and per-finger curl plus thumb opposition set from grip templates. Fingertip, palm and measured pinch-centre points of the rest pose are exported so the compiler can place a chosen contact point, not just the wrist.

**Devices.** One imported asset and four procedural ones, each built by a Blender script that also writes a measured JSON (bounding boxes, joint pivots and axes, key faces), from which the adapter YAML is generated with no hand-typed numbers.

| Device | Origin | Movable parts | Contact-tested keys | Hand anchors | Displays and effects |
| --- | --- | --- | --- | --- | --- |
| Microwave (RoboCasa Microwave032) | MJCF import, CC BY 4.0 | 5: door, START, STOP, timer knob, turntable | 2 | 5 | baked display, interior light |
| Printer | procedural | 2: paper tray, OK key (+ output sheet) | 1 | 6 | display colour, print cycle |
| Microwave v2 (Samsung MC28-class) | procedural, after the user's reference video | 24: door, 18 preset keys, Stop/Eco, +30s/Start, dial, Select on the dial, turntable | 21 | 25 | 7-segment display with authored text states, interior light |
| Coffee machine (Breville Barista Express-class) | procedural, after the user's reference video | 12: 5 keys, grind amount, grind size, steam dial, gauge needle, steam wand, drip tray, water tank | 5 | 15 | grind, brew and steam effects, display |
| Induction range v2 (30-inch freestanding) | procedural, after the user's reference video | 19: oven door, drawer, rack, 4 zone knobs, 12 oven keys | 12 | 24 | oven display + 4 zone displays with authored text, zone glow rings, steam, oven lamp |

Keys are tactile membrane keys: 1.5 mm slide joints with a spring (900 N/m), damping and mass, an activation point at 0.9 mm and a penetration limit of 1.0 mm. Knobs, dials and doors are hinges; trays, drawers and the rack are slides. Printed legends, key icons and 7-segment textures are generated with PIL and applied as materials.

**Props.** Nine graspable objects with named grasp points: bowl (rim pinch, side wrap), mug (handle), paper stack (front edge, right edge), portafilter (handle), tamper (knob), jug (handle), cup (handle), saucepan (handle), stockpot (handle). Each has a mass, a bounding box and a placement contact for setting it down.

**The adapter contract** (one YAML per device): `parts` with joint type, axis, pivot, range, Blender objects and the mechanism it is driven by; `anchors` with position, face normal, approach distance and grip template; a `physics` block per contact key; `displays` (material, texture size, colour, idle text); `illustrative_effects`; and a `catalog` block for the gallery stills. The compiler, the physics stage, the bake and the page all read this one file.

## Spaces

Each device lives in one scene: a plain room with a counter, the device at a fixed pose, the props at their home spots, the human at a stance chosen by a reach scan, three lights and three cameras. A scene YAML holds all of it; `build --scene` resolves it to world coordinates and assembles the Blender file.

World frame: metres, +Z up, the device front faces −Y, the person stands at negative Y facing +Y with +X on their right. Countertop devices sit on the support; the range stands on the floor with the counter beside it at cooktop height (0.94 m) so a pot can live on the cooktop.

| Scene | Device | Support | Stance (x, y from the device centre) | Props at home |
| --- | --- | --- | --- | --- |
| kitchen_microwave | RoboCasa microwave | counter, 0.90 m | 0.30, −0.22 | bowl |
| office_printer | printer | sideboard, 0.95 m | 0.10, −0.30 | paper stack |
| kitchen_microwave_v2 | microwave v2 | counter, 0.90 m | 0.30, −0.22 | bowl, mug |
| kitchen_coffee_machine | coffee machine | counter, 0.90 m | 0.06, −0.24 | portafilter, tamper, cup, jug |
| kitchen_induction_range | induction range v2 | floor; counter at 0.94 m on the left | 0.00, −0.11 | saucepan, stockpot |

The stance is the one number tuned per scene: far enough that an opening door clears the body, near enough that every anchor stays within 0.88–0.92 of the arm length with a torso lean of at most 0.45 rad, a hip shift of 12 cm and a knee bend of 13 cm. The scene can pin its usable-arm fraction so later changes to the global solver do not silently invalidate it.

**Cameras.** Three per scene, all rendered for every run: an external camera (30 mm) fixed in the room looking at the workspace; a first-person camera (22 mm) on the head bone with a small forward offset and a downward pitch, with the eyebrows, eyelashes and high-poly skin hidden for that view only; and a hand close-up camera (55 mm) that follows the active hand with a per-hand offset and look point, switching hands per step with a short fade. Lights are three area lights (key, fill, rim) plus a dim world colour; the room is a 6 m floor with two walls.

## Action trajectories

A task is a program of action sentences, each an instance of a parameterized family (below); the executor's expansion is a sequence of execution primitives, which the compiler turns into dense 100 Hz targets before Blender poses the rig, MuJoCo measures the keys and the bake records the result.

### Action space

Full definition: `ACTION_SPACE.md`. The action space is a set of **parameterized action families**, not a list of discrete actions. An action is a family applied to bound arguments,

```
a = f(θ),   f ∈ F (12 families),   θ ∈ D_f = D_1 × … × D_k,      A = ⋃_f {f} × D_f
```

and every argument domain is open: a **referring expression** in natural language that a grounder resolves against the current scene ("the top-left key", "the nearest cup", "the knob controlling the front-left zone", "the door I just opened") or a **measured quantity** with a unit and a resolution (2/5 cup, 60 %, level 5, 350 °F, 0.4 s). `open(the microwave door, 0.25)`, `open(the microwave door, 0.6)` and `open(the oven door, 0.6)` are three points of one family; `open_door_25` or `knob_fl_level_5` never exist as actions. This follows Interactive Visual Gym's human-communicable action classes (`go to <place>`, `put <obj> on/in <target>`), whose angle-bracket arguments are resolved by a grounding module, and the project rule that each action is a family over grounding phrases and proportions.

| Family | Signature (defaults omitted) | Example instances |
| --- | --- | --- |
| `go_to` | `go_to(Ref[place])` | go to the nearest counter · go to the range |
| `look_at` | `look_at(Ref)` | look at the leftmost knob |
| `press` | `press(Ref[control], hold: Dur, times: Qty)` | press Start · hold the Stop/Eco key for 2 s · press + twice |
| `turn` | `turn(Ref[control], by: Extent \| to: Setting)` | turn the dial to 2:25 · turn the left knob a quarter turn clockwise |
| `set` | `set(Ref[control], Setting)` | set the front-left zone to level 5 · set the oven to 400 °F |
| `open` / `close` | `open(Ref[part], to: Frac)` | open the microwave door · open the oven door to 60 % · pull the tray out halfway |
| `pick_up` | `pick_up(Ref[object])` | pick up the cup on my right |
| `place` | `place(Ref[held], Rel, Ref[place])` | put it on the turntable · put the jug back where it was |
| `move` | `move(Ref[object], Rel, Ref[place])` | move the saucepan onto the front-left zone |
| `pour` | `pour(Qty, from: Ref[held container], into: Ref[container])` | pour 2/5 cup of water from the kettle into the pot |
| `add` | `add(Qty, of: Ref[substance], into: Ref)` | add 1/4 cup of water to the saucepan |
| `wait` | `wait(Dur)` | wait 30 seconds |

Argument types: `Ref[T]` (a phrase from the referring-expression grammar: head noun or printed label, spatial / attributive / ordinal modifiers, relations to other entities, deictic and history references; resolved in an image, actor, device, object or history frame), `Qty[unit]` (rational × unit, normalized to SI with the project's unit conventions, e.g. 1 cup = 240 mL), `Frac` ∈ [0, 1], `Setting` (the control's own domain: integer levels, enum, time, temperature), `Dur`, `Rel`, `Extent`. An action is executable when every phrase resolves to exactly one entity of the right type, every quantity lies in the domain the target supports, and the family's precondition holds; otherwise the environment returns `ambiguous_reference`, `target_not_found`, `unsupported_value`, `precondition_failed` or `unreachable` and the world is unchanged. The grounder works on the current scene graph at request time (swapping two cups changes what "the nearest cup" means), never drops a modifier to force a match, and reports ties as ambiguous with the candidates.

Each family has a precondition, a state effect on the scene graph (opening fraction, control value, held-by, contents volume) and an **expansion** into the execution primitives below — `press` becomes reach → pregrasp → press → release, `turn` inserts a re-grip every ≤ 90°, `move` is one `pick_place`, `pour` moves the held container and updates a volume ledger. Hand choice, stand-off, press depth, grip template and pacing are executor parameters taken from the adapter; the mechanism label is whatever the executor used. Device displays and effects are derived from a per-device state machine fed by validated events (a measured key activation, a completed joint motion, elapsed time), not from the request. Status (2026-10-14): the grounder, quantity parser, expander and device state machines exist in `device_video/semantic/`; 14 programs written as English sentences were executed through the same pipeline and are shown on the page's "Action families" tab. Held-object state, the liquid ledger and locomotion are still refused with a reason (ACTION_SPACE.md, Sec. 8). 2026-10-16: the space a user model sees is generated **per device** (ACTION_SPACE.md Sec. 9; `device_video/semantic/action_space.py`): the command templates with their argument domains in that scene, the references by label / position / history, the rules (reach, hands, door before loading, measured key activation, the device's own rulebook) and the families that are unavailable there with the reason; `Session` (`semantic shell`) executes one command at a time and returns a feedback record (ok with changes, or a rejection code with a reason / candidates / the templates) and a state line, as in Interactive Visual Gym. One coverage program per device (`config/programs/space_<scene>.yaml`) issues every available family in the printed form and is baked and rendered like a task.

### Execution layer

**Execution primitives** (12), the vocabulary a family expands into — each one hand, one named anchor or part, one grip, one duration: `idle` (hold; effects may play), `look_at` (gaze, runs alongside a hand step), `reach` (hand to a stand-off in front of the anchor), `pregrasp` (close in, contact point on the anchor), `press` (fingertip `depth_m` past the key face, held `hold_s`; the key's joint track goes to physics), `release`, `retreat` (hand to its rest pose), `pull` / `push` (drive a slide or hinge to an absolute joint value `to` while the hand stays on the anchor), `rotate` (same for a hinge; the hand rotates with the part), `pick_place` (reach 32 %, grasp 12 %, lift `lift_m`, transport 38 % along way-points routed through the device front when the place point is inside the device, lower 8 %, release 10 %), `attach`. Composition rules enforced at compile time: one step per hand at a time, a pull/push/rotate only from a hand already holding the anchor within 2 cm, a contact press names its `device_part`, exactly one writer per channel per sample (the pressed key's track is NaN in the targets and filled by physics), and a target out of reach even at the maximum lean stops the compile.

**Continuous targets at 100 Hz**, what the compiler emits for every sample:

| Channel group | Dimension | Content |
| --- | --- | --- |
| hand pose ×2 | 2 × 7 | world position (3) and orientation quaternion (4) of each hand's IK target |
| fingers ×2 | 2 × 6 | curl of thumb, index, middle, ring, pinky in [0, 1] and the thumb abduction (rad) |
| gaze | 3 | world point the head looks at |
| torso | 4 | root offset (forward shift, knee-bend drop) and spine pitch, from the lean solver |
| device joints | one per jointed part | joint value (rad or m) on an authored track, or NaN when physics owns it |
| props | 7 per prop | world pose while attached, else at rest |
| derived goals | 2 × 6 | fingertip goal and contact goal per hand (used by the proxies check) |
| ownership | one code per channel | none / kinematic / assisted / physics / motor / effect |

All hand, gaze, torso and joint channels move along minimum-jerk profiles between goals (zero velocity at both ends). The human body is 33 continuous channels; a microwave v2 run adds 24 joint channels and 7 per prop.

**Grip templates** (10): open, relaxed, index_point (press a key), handle_wrap (vertical bar), bar_hook (horizontal bar, pulled), pinch and pinch_side (knobs and dials), open_palm (push), bar_grip (tool handle from above), knob_grip (tamper). A template sets the curl of each finger, the thumb opposition, the hand orientation relative to the anchor (fingers along −normal, palm down/left/toward the handle) and the contact point placed on the anchor: the index fingertip, the palm, or the measured pinch centre. Grip + anchor + stand-off therefore fully determine a hand pose; nothing in a sequence is specified in coordinates.

**Mechanism labels**, one per step and per effect, kept through to the manifest and the page:

| Label | What it means |
| --- | --- |
| kinematic | IK-driven body; no balance, muscle or human contact simulation |
| assisted_grasp | a carried prop or a pulled/rotated part follows the hand through an explicit attachment, not a frictional grasp |
| contact_dynamics | the receiving key is simulated in MuJoCo; the fingertip is a kinematic mocap proxy |
| device_motor | internal part motion (turntable) is an authored actuator track |
| illustrative_effect | lights, displays, glow rings, steam, paper output are authored visuals; nothing is heated, printed or computed |

**Display states.** A step may carry `display:` — a text, a list spread over the step (a dial sweep, a preheat ramp) or a countdown (one state per second until the next state). The state takes effect when the action has done its job: a press at full key depression, a turn at its end. Each state is rendered to a 7-segment texture and switched in the bake, so the microwave shows P100 → 0:30…2:25 → a countdown → 18:00, and the range shows 350 → 375 → 400 or the zone level 1…7 then H.

**Pipeline for one run** (`python -m device_video semantic run --program <task>`; the program's sentences are grounded and expanded first, then):

1. **Compile** — schedule the steps (overlapping look-at steps, a settle tail after reach and pregrasp, no two steps on one hand at once); for every hand step solve the smallest torso lean that brings the goal within reach, place the contact point on the anchor, and lay a minimum-jerk path for the hand position, orientation and finger curl; drive device joints along authored tracks for pull/push/rotate and motor effects; attach props to the hand for pick-and-place. Output: 100 Hz targets with an ownership code per channel (the pressed key's track is left to physics) and an events list.
2. **Bake targets** (Blender) — key the IK hand targets, the look target, the spine lean, the finger rotations, the device pivots and the props at every control sample; export the kinematic hand proxies (index and thumb tips, index direction, palm, wrist) for both hands.
3. **Proxies check** — the realized fingertip must sit within 2 mm of its goal during every press hold and settle, the wrist within 5 mm of its IK target, and the tip speed under 3 m/s; timestamps must equal index / rate.
4. **Physics** — for every contact_dynamics step, a MuJoCo model of that one key (spring-loaded slide joint in a panel) is driven by a 7 mm fingertip sphere along the recorded path, plus a negative control with the same path shifted clear of the key. Pass needs ≥ 1.0 mm travel, contact seen, return after release, penetration ≤ 1.0 mm, and no motion or contact in the control.
5. **Bake run** (Blender) — write the measured key motion onto its pivot (the single writer of that channel), add the effects (lights, glow rings, steam, paper sheet, display brightening and the display texture states), then record the trajectory at 30 fps: every bone's world position and quaternion, the three control empties, the three camera matrices, every device joint value and the right-hand fingertips.
6. **Records** — `manifest.json` (mechanisms per step, physics checks, limitations, content hashes), `events.jsonl` (planned steps and effects, measured contact start, activation, release).

## Recorded runs and renders

Fourteen runs cover 15 authored tasks (the 12 s gate sequence `microwave_press` is recorded but not published); every run passed its proxies check and every contact press its MuJoCo checks (travel 1.59 mm, penetration 0.50 mm on the 1.5 mm keys). All are rendered at the preview profile: Cycles OptiX on one H200 per array task, 960×540, 32 samples, denoised, 30 fps, about 2.7 s per frame.

| Run | Device | Length | Frames | Steps | Contact presses | Assisted-grasp steps | Props and parts used |
| --- | --- | --- | --- | --- | --- | --- | --- |
| microwave_use | microwave | 51.1 s | 1534 | 38 | 1/1 | 6 | bowl; door, timer knob |
| printer_use | printer | 35.2 s | 1057 | 29 | 1/1 | 3 | paper stack; paper tray |
| microwave_v2_cook | microwave v2 | 58.8 s | 1765 | 49 | 3/3 | 6 | bowl; door, dial |
| microwave_v2_reheat | microwave v2 | 49.9 s | 1500 | 36 | 2/2 | 5 | mug; door |
| microwave_v2_defrost | microwave v2 | 57.0 s | 1711 | 43 | 2/2 | 6 | bowl; door, dial |
| microwave_v2_set_clock | microwave v2 | 18.7 s | 562 | 23 | 3/3 | 2 | dial |
| coffee_make_espresso | coffee machine | 59.4 s | 1783 | 29 | 1/1 | 7 | portafilter, tamper, cup |
| coffee_steam_milk | coffee machine | 34.4 s | 1033 | 27 | – | 5 | jug; steam wand, steam dial |
| coffee_program | coffee machine | 19.0 s | 571 | 24 | 4/4 | 0 | panel keys |
| coffee_setup | coffee machine | 21.2 s | 637 | 22 | – | 4 | grind size, grind amount, drip tray |
| range_boil | induction range | 40.4 s | 1213 | 27 | – | 6 | saucepan; front-left knob |
| range_bake | induction range | 17.4 s | 522 | 18 | 3/3 | 0 | Bake, + keys |
| range_set_clock | induction range | 14.7 s | 442 | 20 | 4/4 | 0 | Set Clock, +, – keys |
| range_stockpot | induction range | 29.1 s | 874 | 27 | – | 6 | front-right knob |

A run folder under `outputs/human_device_simulation/runs/<task>_seed37/` holds: `targets.npz` (the compiled 100 Hz targets), `proxies.npz` and `proxies_check.json`, `physics/<step>/` (MJCF model, controls, state at 100 Hz, negative control, summary) per press, `display/` (one PNG per display state), `scene.blend` (the baked scene), `trajectory.npz` with its schema, `manifest.json`, `events.jsonl`, `frames/preview/<camera>/` and `videos/preview/<camera>.mp4` with a probe report. Content hashes tie the records together: the inputs hash refuses a re-run on changed configs without `--force`, and the trajectory-plus-display hash marks rendered frames as stale when the motion or a display state changes.

## Validation and honesty

Every stage refuses to continue on a failed check, and nothing is silently substituted: a missing anchor, grip, display or physics block raises; a scene that predates a measurement must be rebuilt; a run produced from different inputs is refused unless forced.

- **Reach** is decided at compile time: a target beyond 0.88–0.92 of the arm length even at the maximum lean stops the run with the shortfall in metres.
- **Proxies** compare what Blender's IK realized with what was authored: fingertip within 2 mm in holds, wrist within 5 mm, tip speed under 3 m/s. This caught a 2 mm shortfall of the left index on the Bake key and an 11–15 mm wrist miss on the knob turns.
- **Physics** has a positive and a negative control per press, both judged inside the press window (the whole-run numbers of the negative control are kept in the summary: when one hand does every step, it may carry a prop past the panel long before the press), with thresholds declared in the adapter; the control path is shifted per device so that it lands between keys (a sideways shift put the dial pinch onto the Stop key; a plain drop put the Microwave key onto Start).
- **Encode** checks frame count, fps, duration, dimensions and that the video actually moves.
- **CPU check frames**: before any GPU job, one frame per new hand–object interaction and one head-on frame per display are rendered on the login node. This is how the pinch gap was found: compile, proxies and physics all passed while the fist floated 9 cm in front of the knob, because pinch grips had placed the straight index tip, not the curled pinch, on the anchor.
- **Mechanism labels and limitations** travel with every run and are printed on the page: the body is kinematic, grasps are attachments, only the receiving key is simulated, turntables are actuator tracks, and lights, displays and steam are authored effects.

The test suite (139 pytest cases, CPU only) covers the geometry helpers, the sequence compiler, the proxies and physics checks, every device adapter and its MuJoCo key models, the display states, the catalogue and the site build.

## The gallery page

https://jxb1st.github.io/human_device_simulation/ is a static site generated by `site build` from the run folders (repository jxb1st/human_device_simulation, 132 MB of media; a card on the Interactive Model Panel links to it). It is visual first: videos, stills and diagrams, almost no prose.

- **Tab strip**: one rendered thumbnail per page — Overview, Pipeline, the five devices, Action families, Execution layer.
- **Pipeline**: the stage flow as a diagram (scene build · task program · semantic layer · executor's six stages · render · site; each stage's files, where it runs and what stops the chain there), then `microwave_v2_cook` followed through every stage with its real artifacts: count tiles, one row per sentence with its steps drawn on the run clock (click to seek), the display states the device logic scheduled, a key-travel chart per MuJoCo press (fingertip on the key vs the offset control, activation threshold, measured activation / release), the three cameras at the end of every sentence, and the recorded run block.
- **Overview**: count tiles, one card per device (still, origin, tasks, videos, movable parts), the human and the nine props, the five scenes.
- **Device page**: a hero still with close-ups (panel, interior, cooktop); one block per task with its sentence table (status · sentence · family · grounded target · normalized · achieved · why refused), the three videos captioned task · camera · duration, the task goal, a chip with the physics result (e.g. 3/3 key presses contact-tested), the phase chips, a step timeline whose playhead follows playback and whose bars seek all three videos, and keyframes; then the movable-parts diagram (device shown open, numbered markers on coloured parts, a table of joint type, travel and mechanism).
- **Action families**: the family table and the generalization sweeps (one family, varied arguments) with their sentence tables.
- **Execution layer**: a frame from a recorded run for each of the 12 primitives and a hand sketch for each of the 10 grip templates — what sentences expand into, not the action space.

Before every push the built site is checked for missing references, then exercised in headless Chromium at 1280 and 420 px (video counts, task blocks, timeline seeking, console errors), and after the push the live pages and media are compared byte for byte with the clone.

## Timeline and key numbers

Eight working days from an empty toolchain to five devices and 42 videos; the last day went to making controls physical and displays reactive.

| Date | Milestone |
| --- | --- |
| 2026-10-12 | Induction range v2 (knobs, membrane keys, rack), authored display states on both microwave v2 and the range, pinch contact fix, left-hand presses simulated; all 8 affected runs re-baked and re-rendered. Page relayout, tabs, redesign. |
| 2026-10-11 | Microwave v2 task set rendered (reheat, defrost, set clock). Coffee machine asset, four tasks, renders. Induction range v1 (touch panel), four tasks, renders. |
| 2026-10-09 | Microwave v2 procedural asset (21 contact-tested keys, dial, turntable, display). Contents catalogue on the page (stills, parts diagrams, timelines). |
| 2026-10-06 | First demo published: microwave_use (51 s) and printer_use (35 s) from three cameras, each with a MuJoCo key test. |
| 2026-10-05 | M0 toolchain preflight (Blender 4.5.14, MuJoCo, Cycles OptiX on H200); M1 assets and rig (MPFB human, IK, RoboCasa microwave, procedural printer); M2 pipeline (scene assembly, compiler, bake, proxies, physics, trajectory record). |

| Measure | Count |
| --- | --- |
| Devices | 5 |
| Scenes | 5 |
| Props | 9 |
| Movable parts (all devices) | 62 |
| Hand anchors | 75 |
| Action primitives | 12 |
| Grip templates | 10 |
| Authored tasks | 15 |
| Recorded runs | 14 |
| Published videos | 42 |
| Tests (pytest, CPU) | 139 |

## Known limitations and next steps

The data is honest about what it is: authored, labelled motion with simulated keys, not a full-body or full-device physics simulation.

- The human body is kinematic with fixed feet; there is no balance, no self-contact and no frictional grasp (carried objects and pulled parts follow the hand through an attachment).
- Only the pressed key is simulated; doors, knobs, trays and turntables move on authored tracks. Heating, brewing, printing and displays are staged effects.
- One seed per task (seed 37): no variation in stance, timing, prop placement or body yet.
- Preview quality only (960×540, 32 samples); no final 1080p renders.
- The range's oven door, drawer and rack have joints but no task, because the person stands too close for the door to swing open.
- The hand close-up camera shows the forearm beside the hand during right-hand presses on the lowest microwave v2 key row; the four coffee-machine videos were rendered before the pinch contact fix, so their dial turns still float.

Next steps, in the order they pay off: vary seeds, stances and prop placements to turn 14 runs into a dataset; re-render the coffee machine with the fixed pinch; final-quality renders; a door task with a step back; a palm-push contact test for trays and doors; the numerical validation module of the spec; more devices on the same adapter contract.

## Where things are

- Code: `experiments/human_device_simulation/` (`device_video/` package, `blender/` scripts, `config/` devices, scenes, programs (the tasks as sentences; `sequences_legacy/` holds the retired step lists), grips, props; `tests/`).
- Raw artifacts: `outputs/human_device_simulation/{scenes,runs,catalog_stills,site}/`; assets: `/gpfs/scrubbed/jxb1st/human_device/assets/processed/`.
- Logs: `experiments/human_device_simulation/STATUS.md`, `claude_tasks/human_device_simulation/{readmelog,resultlog,progress,task_plan,findings}.md`, `problem.md`.
- Page clone: `page/human_device_simulation/`; SLURM: `submit_jobs/human_device_simulation_render.slurm`.
