# Action Space: Parameterized Action Families

Date 2026-10-14. Status: implemented for press, turn, set, open/close, move, wait, look_at and go_to (within reach) in `device_video/semantic/`, with device logics for all five devices; the 14 device tasks and the 14 generalization sweeps on the page are programs of sentences (Sec. 7); pick_up / place across actions, pour / add and locomotion are parsed and refused with a reason (Sec. 8). 14 programs executed from sentences are on the page's "Action families" tab. Sources: the mentor's rule ("don't build a discrete action space; each action is a family: go to the <grounding> door, add <proportion> of water"), *Interactive Visual Gym* (human-communicable semantic action space, Sec. 3.1; action classes with grounder-resolved arguments, Table 16 and App. E.2), and `action_space_redisign.md`.

## 1 Definition

An action is a **family** applied to **bound arguments**:

```
a = f(θ)          f ∈ F  (a small, fixed set of families)
                  θ ∈ D_f = D_1 × … × D_k   (one domain per argument slot of f)
```

The action space is

```
A = ⋃_{f ∈ F} { f } × D_f
```

The families are finite; the action space is not. Every slot domain is either a **language** (the referring expressions a person would use: "the top-left key", "the nearest cup", "the knob for the front-left zone") or a **measured quantity** (2/5 cup, 60 %, 0.4 s, level 5, 350 °F). No family, object, position or amount is ever enumerated as its own action id: `open_door_25`, `open_door_60`, `press_start`, `knob_fl_level_5` do not exist. `open(the microwave door, 0.25)`, `open(the microwave door, 0.6)` and `open(the oven door, 0.6)` are three points of one family.

An action is executable in state `s` when (1) every referring expression resolves to exactly one entity of the slot's type under the grounding rules of Sec. 4, (2) every quantity parses and lies in the domain the target supports (Sec. 5), and (3) the family's precondition holds (Sec. 3). Otherwise the environment returns feedback (`ambiguous_reference`, `target_not_found`, `unsupported_value`, `precondition_failed`, `unreachable`) and the world does not change — as in the paper, a failed grounding or an invalid precondition never silently alters the world.

The environment loop is the paper's: `s_{t+1} = T(s_t, a_t)`, `o_{t+1} = R(s_{t+1})`, with `T` implemented as *grounding → expansion into execution primitives → 100 Hz compile → Blender/MuJoCo* and `R` the three cameras.

```
semantic action      f(θ)   "pour 2/5 cup of water from the kettle in my hand into the pot on the front-left zone"
      │  grounder G: phrases → entity ids; parser: quantities → SI + resolution check; precondition
      ▼
execution plan       expansion E_f(θ, s) → sequence of the 12 execution primitives with anchors, grips, joint targets
      │  compiler (existing): min-jerk 100 Hz targets, lean solver, single-writer channels
      ▼
control + record     Blender IK bake, MuJoCo per key, trajectory + events + achieved values → s_{t+1}, o_{t+1}
```

## 2 Argument types

| Type | Written as | Domain | Resolved to |
| --- | --- | --- | --- |
| `Ref[T]` | a referring expression (Sec. 4) | the language `L_ref` over the scene vocabulary; `T` ∈ {object, part, control, place, region, substance, held} | one entity id in the scene graph |
| `Qty[u]` | a number or fraction with a unit (Sec. 5) | `ℚ⁺ × Units`; e.g. 1/4 cup, 2/5 cup, 80 mL, two tablespoons | SI value + the target's resolution |
| `Frac` | 60 %, 0.6, halfway, a quarter, fully | `[0, 1]` | fraction of a part's travel or of a container's capacity |
| `Setting` | level 5, high, off, 350 °F, 2:30, defrost | the control's declared domain (integers, enum, time, temperature) | a control value; mapped to a joint angle or key sequence by the adapter |
| `Dur` | 0.4 s, two and a half minutes | `ℝ⁺` seconds | hold or wait time |
| `Rel` | on, in, into, under, next to, left of, right of, in front of, behind, back where it was | enum | a placement relation evaluated against a place entity |
| `Dir`, `Extent` | clockwise / counter-clockwise, left / right, a quarter turn, 90°, two clicks | enum × `Qty[angle|steps]` | signed joint displacement |

`T` on a `Ref` is a type constraint, not a vocabulary: `Ref[control]` accepts any phrase that resolves to a key, knob, dial or switch.

## 3 Families

Twelve families cover the five devices and the mentor's examples. Each row gives the signature, the precondition, the effect on the scene-graph state, and the expansion into the existing execution primitives (`reach`, `pregrasp`, `press`, `release`, `retreat`, `pull`, `push`, `rotate`, `pick_place`, `attach`, `look_at`, `idle` — see PROJECT_SUMMARY.md, "Execution layer").

| Family | Signature | Precondition | State effect | Expansion |
| --- | --- | --- | --- | --- |
| `go_to` | `go_to(Ref[place|object|part])` | a stance exists from which the target is reachable | actor pose; `facing(target)` | locomotion (not in the fixed-feet rig yet); today: choose the hand and lean |
| `look_at` | `look_at(Ref[any])` | visible from the head | gaze | `look_at` |
| `press` | `press(Ref[control], hold: Dur = 0.3 s, times: Qty[count] = 1)` | control is a key; hand free | the device state machine consumes a measured activation; display/effects follow | per press: `reach → pregrasp → press(depth, hold) → release`; then `retreat` |
| `turn` | `turn(Ref[control], by: Extent) \| turn(Ref[control], to: Setting)` | control is a knob or dial; hand free | joint angle; control value by the adapter's calibration | `reach → pregrasp(pinch) → rotate(to)`; re-grip (`release → pregrasp → rotate`) every ≤ 90°; `release → retreat` |
| `set` | `set(Ref[control], Setting)` | control's domain contains the value in its current mode | control value; display | `turn … to` for knobs/dials, a key sequence for keypads (e.g. Bake, + ×2), both from the adapter's semantics |
| `open` / `close` | `open(Ref[part], to: Frac = 1) \| close(Ref[part], to: Frac = 0)` | part has a hinge/slide with declared closed and open endpoints; body clearance | `opening(part) = q_closed + Frac·(q_open − q_closed)` | `reach → pregrasp → pull/push/rotate(to) → release → retreat` |
| `pick_up` | `pick_up(Ref[object], grasp: Ref[grasp] = default)` | object graspable, not held, reachable; hand free | `held(object, hand)`; records the object's home region | `reach(open) → pregrasp(grasp) → attach → lift` |
| `place` | `place(Ref[held], Rel, Ref[place|region|object])` | object held; relation feasible on the target | `rel(object, target)`; hand free | transport along way-points (lift, through the device front if the region is inside) → lower → `release → retreat` |
| `move` | `move(Ref[object], Rel, Ref[place])` = `pick_up` then `place` | as both | as both | `pick_place` (one primitive) |
| `pour` | `pour(Qty[volume] \| Frac of contents, from: Ref[held container], into: Ref[container])` | source held and contains ≥ qty; destination has capacity; pouring pose reachable | liquid ledger: source − qty, destination + qty; source stays held and upright | tilt trajectory over the destination rim (authored, labelled illustrative_effect for the liquid), held-object transport |
| `add` | `add(Qty, of: Ref[substance], into: Ref[container\|region])` | substance has a source container or dispenser in the scene | ledger of the destination | `pick_up(source) → pour/scoop → place(source, back where it was)` |
| `wait` | `wait(Dur)` | — | time advances; device timers, displays and effects run | `idle(effects from state)` |

Conventions: every family picks the hand itself (nearest free hand; a held object keeps its hand); motion pacing, stand-off, press depth, grip template and lift height are executor parameters set from the adapter, never model outputs; the mechanism label of each expanded primitive is whatever the executor used (contact_dynamics for a key with a physics block, assisted_grasp for a pulled part, illustrative_effect for a liquid), not a choice the action makes.

What a family is **not**: a whole procedure. `set(the oven, 400 °F)` presses Bake and + twice in the current mode; it does not open the door, load a tray and wait for preheat. "Make an espresso" is a task for the user model to decompose into actions.

## 4 Referring expressions and grounding

A referring expression is any phrase in this grammar; the grounder `G(phrase, s, frame, history)` returns one entity id, or `ambiguous_reference` / `target_not_found`:

```
REF   := [DET] MOD* HEAD POST*
HEAD  := category        (door, knob, key, dial, cup, pot, tray, zone, counter, …)
       | printed label   ("the Start key", "Power Defrost", "Bake")
       | pronoun/history ("it", "the one I just opened", "the cup from before")
MOD   := spatial  (left | right | top | bottom | front | rear | middle | centre | nearest | farthest
                   | <ordinal> from the left/right/top | upper-left …)
       | attribute (red, big, small, empty, full, open, closed, hot, steel, …)
       | ordinal   (first, second, last)
POST  := on | in | under | next to | behind | in front of | left of | right of  REF
       | "of" REF                      ("the door of the microwave")
       | "controlling" REF             ("the knob controlling the front-left zone")
       | "labeled" TEXT
       | "in my hand" | "in my left hand"
       | "nearest to me" | "on my left" | "on my right"
       | "in the <region> of the image"   (top-left, centre, …)
```

Reference frames, declared or inferred, and resolved in this order:

| Frame | Trigger words | Rule |
| --- | --- | --- |
| image | "in the top-left of the image", "on screen" | 2-D position in the first-person frame at the time of the request; camera and timestamp logged |
| actor | "on my left", "nearest to me", "in front of me" | the actor's facing and right axes; distance = ground-plane distance from the actor's root to the entity's centre, tie tolerance 2 cm → ambiguous |
| device | "the front-left zone", "the top row of keys", "the left knob" | the device's declared front/up/right axes and its panel layout (row, column) from the adapter |
| object | "the cup next to the pot", "the key below Bake" | resolve the anchor entity first, then the relation in its local frame |
| history | "it", "the one I opened", "back where it was" | the interaction log: last entity of the same type the actor acted on; home regions recorded at pick-up |

Rules that keep the space open rather than a dictionary: (1) grounding is computed on the current scene graph at request time, never looked up in a phrase → id table — swapping two cups changes what "the nearest cup" means; (2) a modifier is never dropped to force a match: "the microwave on the left" fails in a one-microwave scene instead of returning the only microwave; (3) type constraints filter first (a `Ref[control]` never resolves to a cup), spatial relations second, attributes third; (4) equal candidates are ambiguous and are reported as such, with the candidate list, so the user model can refine ("the left one"); (5) every grounding is logged with the phrase, frame, candidates and the chosen id.

Scene vocabulary each environment publishes (generated from the adapters and the scene, not hand-written): entity categories and printed labels; for controls their semantics (which zone a knob drives, which setting a key changes, the display it updates); for parts the closed/open endpoints and the direction words (pull out, push in, swing out); for regions their names and supporting surfaces (turntable, drip tray, cavity, counter, zone, tray well); for props their grasp names.

## 5 Quantities and settings

A quantity is parsed, normalized and checked against the target's resolution; both the original phrase and the normalized value are logged.

```
QTY      := NUMBER UNIT | FRACTION UNIT | FRACTION "of" (REF | "it" | "the capacity")
NUMBER   := decimal | number word ("two", "two and a half")
FRACTION := a/b | mixed ("1 1/2") | "half" | "a quarter" | "a third" | PERCENT
UNIT     := cup | tbsp | tsp | mL | L | g | kg | s | min | h | °F | °C | % | level | click | step | time(s) | ° | turn
```

| Argument | Examples | Normalization | Resolution and limits |
| --- | --- | --- | --- |
| volume | 1/4 cup, 2/5 cup, 80 mL, half a cup | 1 cup = 240 mL (project convention, recorded in config) → 60 mL, 96 mL | capped by source contents and destination capacity; "1/4 of it" = fraction of the source's current contents; "fill to 1/4" = target level, a different field |
| opening | 60 %, 0.6, halfway, fully | fraction of the part's declared travel | any real in [0, 1]; outside → `unsupported_value` |
| control setting | level 5, high, off, 350 °F, 2:30, defrost | typed by the control: integer levels, enum, temperature (5 °F steps), time (dial steps) | a value the control cannot represent (level 5.3) is rejected, or quantized **and reported** when the adapter declares a quantization policy; never silently rounded |
| angle / extent | a quarter turn, 90°, two clicks clockwise | radians, signed by direction | clamped to the joint range; the achieved angle is reported |
| duration | 0.4 s, two and a half minutes | seconds | press holds 0.1–5 s; waits any; a device's time setting is a `Setting`, not a `Dur` |
| count | twice, three times | integer | repeats of `press` |

Volume, time and level are distinct types; the parser never converts one into another.

## 6 State, feedback and observation

State `s` is a scene graph: entities (device, parts, controls, displays, regions, objects, substances, the actor's hands) with attributes (joint value and opening fraction, control value, display text, held-by, contents volume, temperature *setting*, mode, timers) and relations (on, in, held, facing). Device logic is a small state machine per device driven only by **validated** events: a measured key activation (MuJoCo), a completed joint motion, elapsed time. Displays, lights, glow rings and steam are rendered from the state, not from the request — a press that does not reach the activation threshold does not start the device.

Each action returns a record:

```yaml
status: succeeded | rejected | partial | failed
family: pour
requested: {quantity: "2/5 cup", source: "the kettle in my hand", into: "the pot on the front-left zone"}
grounded:  {source: kettle_1, into: saucepan_1}
normalized: {volume_mL: 96}
achieved:  {volume_mL: 96, source_contents_mL: 104, destination_contents_mL: 146}
state_changes: [...]
feedback: "Poured 96 mL; the kettle is still in your left hand."
trace: [primitive sequence, measured events, mechanism labels]
```

`rejected` leaves the world unchanged; `partial`/`failed` keep whatever already happened (an opened door stays open, poured water stays poured). The full record is for evaluation and reproduction; what the user model sees follows the input mode: `visual_only` gets the three rendered views plus the `feedback` line; `state_assisted` additionally gets declared state fields. Task progress is measured by predicates over the scene graph (dishwasher closed, cup on the drip tray, 96 mL in the pot), so any valid procedure counts.

## 7 The 14 device tasks as programs

Every task on the page is a program of action sentences (`config/programs/<task>.yaml`): the executor grounds each sentence, expands it into
execution primitives, runs the compile → bake → physics pipeline and reports what it achieved. No step list is written by hand any more; the
hand-authored lists that produced the first 42 videos are kept under `config/sequences_legacy/` for the record. The programs, verbatim:

- **microwave_v2_cook** (microwave_v2): open the microwave door · move the bowl into the microwave · close the microwave door · press the Microwave key · turn the dial to 2:25 · press the Start key · wait 4 seconds · press the Stop key · open the microwave door · move the bowl back where it was
- **microwave_v2_reheat** (microwave_v2): open the microwave door · move the mug into the microwave · close the microwave door · press the Start key twice · wait 4 seconds · press the Stop key · open the microwave door · move the mug back where it was
- **microwave_v2_defrost** (microwave_v2): open the microwave door · move the bowl into the microwave · close the microwave door · press the Power Defrost key · turn the dial to 300 g · press the Start key · wait 4 seconds · press the Stop key · open the microwave door · move the bowl back where it was
- **microwave_v2_set_clock** (microwave_v2): press the Clock key · turn the dial to 6:00 · press the Select key · turn the dial to 6:30 · press the Select key · wait 2 seconds
- **coffee_make_espresso** (coffee_machine): move the portafilter into the grinder cradle · wait 3 seconds · move the portafilter back where it was · move the tamper onto the portafilter · wait 1 second · move the tamper back where it was · move the portafilter into the group head · move the cup under the group head · press the 2 CUP key · wait 4 seconds · move the cup back where it was *(historical: retired 2026-10-20, now in `config/programs_retired/`; the coffee tasks are the 40-task corpus, Sec. 15)*
- **coffee_steam_milk** (coffee_machine): move the portafilter into the group head · swing out the steam wand to 60% · move the jug under the steam wand · turn the steam dial to on · wait 4 seconds · turn the steam dial to off · move the jug back where it was *(historical: retired 2026-10-20, now in `config/programs_retired/`; the coffee tasks are the 40-task corpus, Sec. 15)*
- **coffee_program** (coffee_machine): press the POWER key · wait 2 seconds · press the FILTER SIZE key · press the PROGRAM key · press the 1 CUP key · wait 3 seconds *(historical: retired 2026-10-20, now in `config/programs_retired/`; the coffee tasks are the 40-task corpus, Sec. 15)*
- **coffee_setup** (coffee_machine): turn the grind size dial 45 degrees clockwise · turn the grind amount dial 50 degrees counter-clockwise · pull out the drip tray · wait 1 second · push the drip tray back in *(historical: retired 2026-10-20, now in `config/programs_retired/`; the coffee tasks are the 40-task corpus, Sec. 15)*
- **range_boil** (induction_range): move the saucepan onto the front-left zone · set the front-left zone to level 5 · wait 4 seconds · set the front-left zone to off · move the saucepan back where it was
- **range_bake** (induction_range): set the oven to 400 °F · wait 4 seconds
- **range_set_clock** (induction_range): set the clock to 2:00 · press the minus key · wait 2 seconds
- **range_stockpot** (induction_range): set the front-right zone to level 7 · wait 4 seconds · set the knob I just turned to off
- **microwave_use** (microwave): open the microwave door to 85% · move the bowl into the microwave · close the microwave door · set the timer knob to 2 minutes · press the Start button · wait 4 seconds · open the microwave door to 85% · move the bowl back where it was
- **printer_use** (printer): pull out the paper tray · move the paper stack into the paper tray · push the paper tray back in · press the OK key · wait 4 seconds

Three executor decisions these programs exercise beyond the sweeps of the families page: *into \<device\>* resolves to the device's loading place
(the turntable centre, the paper well); *under X* names the scene's own place when one exists (the cup place below the group head, the jug place
under the wand); *onto \<prop\>* uses a place defined on that prop (`on_object:` in the scene file: the tamper on the portafilter basket) and
requires the prop to stand where that place was measured. The mechanical microwave is opened to 85 % because the handle of the fully open door
is 5 cm beyond the left arm at this stance; the executor reports the limit when asked for 100 %.

## 8 What exists and what the design adds

| Layer | Exists (recorded runs) | Added by this design |
| --- | --- | --- |
| execution primitives, compiler, IK bake, MuJoCo keys, record | yes (12 primitives, 100 Hz targets, checks, trajectory and events) | unchanged; it is the `T` of the loop |
| device adapters | parts, joints, 75 named anchors with labels, physics blocks, displays | semantic metadata generated from the same measurements: categories, panel rows/columns, device axes, control semantics (level ↔ angle, time ↔ dial), closed/open endpoints, regions and their surfaces |
| grounder | none (anchor names) | `G` of Sec. 4 over the scene graph, with frames, candidates and logging |
| quantity parser | none (numbers in YAML) | Sec. 5, with the unit conventions in config |
| expander | hand-authored step lists | `E_f` per family: inserts reach/pregrasp/release, re-grips for large turns, hand choice, grasp choice, places on props / inside devices / under parts — done; the 14 tasks are its output |
| device logic | authored `display:` and `effects:` per step | state machines for all five devices (microwave v2, range, coffee machine, printer, mechanical microwave) driven by validated events; displays and effects derived — done |
| held objects, liquids | pick_place only; no liquid | persistent `held` state; a volume ledger with capacities; a pour trajectory (liquid visuals labelled illustrative_effect) |
| locomotion | fixed feet, torso lean | `go_to` needs a stepping controller or a per-action stance; until then it selects the hand and lean |

Order of work (done on 2026-10-14 up to step 2): (1) grounder + parser + expander for `press`, `turn`/`set`, `open`/`close`, `move` on the existing scenes, the 14 tasks replayed as programs and re-recorded; (2) device state machines and derived displays; (3) `pick_up`/`place` with held state, then `pour`/`add` with the ledger and a kettle/measuring-cup prop in the range scene; (4) `go_to`. Acceptance: one family must accept a value absent from the examples (open to 0.37), a phrase absent from the examples ("the key under Bake"), and must change its binding when two candidates are swapped.

## 9 Model-facing contract: one action space per device (2026-10-16)

The families of Sec. 3 are what the executor implements. What a user model (or a person at the shell) sees is a **per-device action space** generated from the scene vocabulary and the device logic, the way Interactive Visual Gym prints one semantic action list per environment (Table 16, App. E.2) and feeds the executor's feedback back into the user's next turn (Sec. 3.2, App. J.1). Nothing in it is written per device by hand: the command templates are fixed, their argument domains, the references, the rules and the unavailable families come from the device adapter, the scene and the logic. Code: `device_video/semantic/action_space.py` (the space and its text), `device_video/semantic/session.py` (the session), `semantic space` and `semantic shell` in the CLI.

**Prompt structure (2026-10-17).** The block is printed as the two environment fields of the IVG user prompt (App. J.5), in its order: *TASK REQUIREMENTS AND ENVIRONMENT RULES* (the task sentence of the program, then the numbered rules), then *SEMANTIC ACTION VOCABULARY AND GROUNDING INSTRUCTIONS* (COMMANDS, NOT AVAILABLE HERE, REFERENCES with the referring forms). `Session.prompt(goal, persona, queue, conversation)` wraps it in the paper's sections 1–4: role and task; persona and environment; the private state (the state line, the remaining queue, every past command with its feedback, the conversation); the response contract (JSON: `utterance`, `move`, `plan_update` with `keep` / `append` / `replace` and commands in the printed forms). The persona and the conversation are left to the caller; `semantic run` writes `prompt_turn1.txt` (the program's sentences as the queue, no feedback yet) and `prompt_final.txt` (every feedback record) next to the sequence.

**Commands.** One canonical template per family, printed with the domain it has in this scene; the parser keeps accepting paraphrases, but the model is told to use these forms:

| Family | Template | Domain in the microwave scene |
| --- | --- | --- |
| press | `press <key>` · `press <key> <N> times` · `hold <key> for <seconds> s` | the 21 printed labels |
| turn | `turn <knob or dial> to <setting>` · `turn <knob or dial> by <angle> clockwise \| counter-clockwise` | dial: a time m:ss (microwave mode), a weight in g (defrost), hours then minutes (clock) |
| set | `set <control, zone or device> to <setting>` | the dial; on the range also a zone (level 0–9) and the oven (°F in 25 °F steps, off, a clock hour) |
| open / close | `open <part>` · `open <part> to <fraction>` · `close <part>` | the microwave door, swings open to 83° |
| move | `move <object> <place>` · `move <object> back where it was` | the bowl, the mug; inside the microwave, on the right side of the turntable |
| wait | `wait <seconds> seconds` | — |
| look_at | `look at <thing>` | anything listed |

A family the device cannot offer is listed under *NOT AVAILABLE HERE* with its reason, so the model never has to discover it by failing: on the range `open`/`close` (every part is blocked at this stance), on the printer `turn`/`set` (no knob), everywhere `go_to`, `pick_up`/`place`, `pour`, `add` (Sec. 8).

**References.** The grounding instructions list this scene's keys by printed label in panel rows, its knobs and dials, parts, objects with their current place, the places a move can end, and the referring forms the grounder accepts, illustrated with the scene's own labels: by position ("the key under Auto Cook", "the second key from the left in the bottom row"), by history ("the key I just pressed", "it"), with an optional hand.

**Rules.** Generated: fixed feet and reach, one object per hand and nothing carried across commands, loading or unloading a device needs its door at least half open (now a precondition of `move`, not only a sentence), the measured key activation, re-grips of a long turn; then the device's own rulebook from its logic (what Microwave, the dial, Start and Stop do; what OK needs on the printer; what the cradle and the cup keys do on the coffee machine).

**State line.** `Session.state_text()` → one line without ids: `t 23.2 s · microwave door closed · display "P100", mode microwave, cycle not running · bowl inside the microwave · mug on the counter · hands empty`.

**Feedback per command.** `Session.step(sentence)` returns one record; the world changes only on `ok`:

```json
{"status": "ok", "command": "turn the dial to 1:30", "family": "turn", "message": "turned dial from 0.00 to 0.90 rad with the left hand (1:30)",
 "changes": {"dial": "0° → 52°", "display": "\"P100\" → \"1:30\"", "cycle": "not running → 1:30 set, not started"}, "hand": "left", "elapsed_s": 2.33, "t": 20.5}
{"status": "rejected", "command": "move the bowl inside the microwave", "family": "move", "code": "precondition_failed", "message": "the microwave door is closed; open it first"}
{"status": "rejected", "command": "press the key", "family": "press", "code": "ambiguous_reference", "message": "target 'the key': ambiguous_reference", "candidates": ["Select", "Auto Cook", "…"]}
{"status": "rejected", "command": "make a latte", "family": null, "code": "unknown_command", "message": "not a command I know; use one of the listed forms", "commands": ["press <key>", "…"]}
```

Codes: `unknown_command`, `ambiguous_reference` (with the candidates by name), `target_not_found`, `unsupported_value`, `precondition_failed`, `unsupported`. `changes` are keyed by the part, control, object or device field that changed; the device fields are the logic's `state_fields()` (display, mode, cycle; zone levels and the oven display; power and activity; paper and printing; timer and cycle).

**Session = program.** A program's sentences run through the same session one by one; `Session.sequence()` yields byte-for-byte the sequence YAML `expand_program` wrote before (checked over the 28 programs: 24 identical; the 4 `fam_move_*` sequences stored on 2026-10-14 predate a later change of the look-at target and differ only there). `semantic.json` now also carries the feedback records and the path of the device's action-space files (`outputs/human_device_simulation/semantic/action_space/<device>.{md,json}`).

**Coverage programs.** `config/programs/space_<scene>.yaml`, one per device, issue every available family of that device once in the printed form and are baked and rendered like any task, so the generated action space is checked end to end: every command accepted, every press activated, three valid videos per device.

Commands: `python -m device_video semantic space --scene microwave_v2` prints the space; `python -m device_video semantic shell --scene microwave_v2 [--commands FILE] [--run]` takes commands one per line (stdin or a file), prints the feedback record and the state line after each, writes `outputs/human_device_simulation/semantic/<program-id>/{program.yaml,sequence.yaml,semantic.json}` and with `--run` bakes it.

**Slots (2026-10-17, late).** Every `<...>` of a family's forms gets exactly one line saying what fills it on this device,
in the order the placeholders appear in the forms (`families[f]["slots"]`, an ordered list `[[placeholder, text], ...]`;
`template_slots(templates)` extracts the placeholders and `device_action_space` raises when a family's slots and forms
disagree). Reference slots are filled from the scene: `<key>` the printed labels, `<knob or dial>` the knob names,
`<setting>` per control (knobs that share one setting domain are listed together), `<control, zone or device>` zones by
name / knobs / keypad targets, `<part>` the openable parts with their travel (blocked ones with the reason), `<object>` the
objects with where they are now, `<place>` the places, `<thing>` anything listed. Quantity slots come from
`QUANTITY_SLOTS`, the forms the quantity parser accepts and the executor's limits: `<N>` a count (twice, three times,
5 times); `<seconds>` of `hold` 0.05–5 s; `<angle>` a quarter turn, half a turn, 90 degrees, 45°, two clicks (a setting
outside the control's range is refused); `<fraction>` 50%, halfway, a quarter, 0.6, fully; `<seconds>` of `wait` a
duration. The text block prints the slot lines under each family's forms line (`<key> — …`, indent 10); the page's command
rows show the forms on the left and the same slots, one line each, on the right. The former "domain" lines are gone.

## 10 LLM grounding (2026-10-17)

Interactive Visual Gym resolves references with an LLM ("an LLM-based grounding module resolves contextual references, such as
'the pan on your left', into object identifiers", Sec. 3.1). `device_video/semantic/llm_grounding.py` does the same here:
`LLMGrounder.ground(phrase, state, kinds)` builds one prompt (the expression, the allowed kinds, this scene's entities one per
line with id, kind, name, printed label, panel row and column, the object's current place and its position in centimetres
relative to the person, the last five history entries, the hands) and asks the model for JSON `{"entity", "candidates",
"reason"}`; the answer is validated against the entity list (an unknown id or a non-JSON answer raises `GroundingModelError`;
nothing falls back silently). Only the reference is decided by the model: the command grammar, the quantities, the
preconditions, the device logic and the feedback stay rule-based (Sec. 4–9). Answers are cached by prompt hash under
`outputs/human_device_simulation/semantic/grounding_cache/<model>.json`.

`Session(scene, grounding=...)`: `rules` (default; the deterministic `Grounder`), `llm` (the model decides), `both` (the model
decides and the rules run alongside; `Session.grounding_record()` reports phrases, API calls, agreement and every
disagreement, written to `semantic.json["grounding"]`). CLI: `semantic run --program P --grounding both --model gemini-3.8-flash`,
`semantic shell ... --grounding llm --model …`. The key is read from `GOOGLE_API_KEY` or `~/.config/gemini/api_key`.

`semantic ground-eval --model M [--programs …] [--date D]` (`program.ground_eval`) replays programs with `both` (CPU only, no
bake) and writes, per program, `outputs/human_device_simulation/semantic/<id>/grounding_<M>.json` — one record per call with
the command it served, the phrase, the allowed kinds, the exact prompt, the raw answer, the model's and the rules' resolution
(id and display name) and `agree` — plus the totals in `outputs/…/semantic/grounding_eval/<M>.json` and the table
`results/human_device_simulation/grounding_<M>_<D>.md`. Cached answers make a replay free, so the records can be regenerated.

Measured 2026-10-17 with `gemini-3.8-flash` over all 33 programs (171 phrases): 170/171 agree with the rules, every
command ends in the same status (188/188); the one disagreement ("the clock" on the range: the Set Clock key vs the oven
display) plans the same key sequence. Table: `results/human_device_simulation/grounding_gemini-3.8-flash_2026-10-17.md`.

The prompt's spatial rule was tightened the same night. Its first wording, "under X is a lower row in the same column",
let the model read "the key under Auto Cook" as *any* lower key in that column: in a state the programs do not cover (door
already open) it answered null with six candidates, and the command was refused as ambiguous, while the rule-based
grounder (and a person) mean the adjacent key. The rule now says a directional relation on a panel means the adjacent key
only ("under X" / "below X" = the one key in the next row down, "above X" the next row up, "right of X" / "left of X" the
next key in the same row, "next to X" any adjacent key). Re-evaluated over all 33 programs with the new prompt (cache
invalidated, 132 API calls, 308 s): the same 170/171 and 188/188, and the former failure now resolves to Dough Proof
("directly under Auto Cook"); "the key above Clock" → Microwave; "the key right of Microwave" → none (Microwave is the
rightmost key), as the rules say.

The Action space page shows it: a "Grounding by a language model" block after the family matrix (model, programs, phrases,
agreement, the disagreements, the prompt template with its placeholders in bold) and, per device, "Grounding of this run's
references": one collapsible line per referring expression of the coverage run (phrase → entity, "= rules" or "≠ rules: …")
that opens to the exact prompt the model read, its raw answer and the rules' resolution (`space_page.grounding_html`,
`template_html`, `grounding_summary_html`; the page needs the `grounding_<M>.json` of every coverage program).



## 11 Contents ledger and the coffee station (2026-10-18)

Design: `claude_tasks/human_device_simulation/plans/2026-10-18-coffee-station-design.md` (approved 2026-10-18); plan and ledger of
rulings next to it. The coffee scene became a *station*: a hopper lid (hinge, 0–63°), a three-position steam dial (hot water / off /
steam), a scale beside the machine with a 7-segment display and a contact-tested TARE key, a hot-water outlet place, a top-deck
place, and eight new props (bean bag, dosing cup, double-wall glass, ice bucket + scoop, milk carton, water pitcher, knock box);
the portafilter is bottomless. Twelve props stand on the counter within the fixed stance's reach (probed by compiling every move
and pour on the CPU, `tmp/coffee_reach_probe.py`, `tmp/coffee_pour_probe.py`).

**Ledger** (`device_video/semantic/ledger.py`): one row per container (unit g or mL, capacity, contents by substance, flags), owned
by the device logic (`CoffeeMachineLogic.LEDGER_SPEC`): hopper 250 g (starts 60 g of beans), portafilter 20 g (tamped / locked /
puck), dosing cup 25 g, cup 200 mL (crema), glass 300 mL, jug 350 mL (foamed), water tank 2000 mL (1200), drip tray 300 mL, knock
box (spent pucks), bean bag 250 g, milk carton 1000 mL, water pitcher 1500 mL, ice bucket 250 g (ice in 25 g scoops). Transfers
are capped by the source and by the room in the destination and the feedback says so; an empty source or a full destination is a
refusal. The state line lists every container's contents in words; a program may start from an `initial_state` (rows and
`at: {prop: place}`), applied before the first command, written into `semantic.json`, the prompt and the page ("starts with …").

**Rules the logic applies** (authored constants, printed as rules in the text block): the grinder runs while the portafilter or the
dosing cup sits in the cradle with the lid closed and beans in the hopper, grinding the dose set on the grind amount dial (8–22 g,
18 g at rest) at 2 g/s; a shot needs the portafilter locked (a 45° twist at the end of the move into the group head), tamped
grounds and a cup or glass under the group, and ≥ the shot's volume in the tank; flow = 2.4 mL/s · 2^((size − 8.5)/7.5) after 5 s
of pre-infusion, where the grind size is 1 (finest) … 16 (coarsest), fine / medium / coarse = 3 / 8 / 14, the dial at rest 8.5;
2 CUP (60 mL) is in range at 25–35 s, 1 CUP (30 mL) at 15–25 s (at rest 30.0 s and 17.5 s; size 7 → 33.7 s; coarse 14 → 20.0 s
"too fast — grind finer"; fine 3 → 46.6 s "choked — grind coarser"); the same key stops a shot early; hot water runs 15 mL/s
into whatever stands under the outlet; steam foams ≥ 100 mL of milk in the jug under the wand after 6 s, otherwise purges 10 mL
into the drip tray; the scale shows the mass on it minus the tare; the portafilter set on the knock box drops its puck. A wait
is simulated in ≤ 5 s chunks that end exactly when a dose or a shot completes, so fill levels rise during one command.

**Families.** `pour <quantity | all | half> [of <substance>] from <container> into <container>` and `add <quantity> of <substance>
into <container>` (the substance's own container is fetched: beans → bean bag, milk → carton, water → pitcher, grounds → dosing cup,
ice → bucket with the scoop) are available on scenes whose logic has a ledger and refused elsewhere ("nothing to pour here").
One command = pick the source up, carry it so that its lip ends 4 cm above the destination's rim after a 70° tilt about the hand,
hold while a stream effect shows, tilt back, set it down exactly where it was (`motion.act_pour`). The text block lists the
containers with their contents under REFERENCES and the `<quantity>`, `<substance>`, `<container>` slots.

**Visuals.** Every container carries hidden fill meshes (`prop.<id>.fx_…`, device `fx_hopper_beans_k`, `fx_tank_fill_k`): fill
columns at 3–4 levels, a crema cap, a milk layer, foam, three ice cubes, grounds, a puck; shown by persistent *state effects*
(`device_video/fx.py`: a step's `state_fx` list → events at the step's end; a mesh stays on until the next level of its group or a
clear; bake_run keys hide/show) — streams (`fx_<prop>_pour`, `fx_hot_water`, `fx_scoop_ice`) stay per-step effects. All of it is
labelled `illustrative_effect`: no fluid or granular simulation.

**Programs** (historical, 2026-10-18; the nine below were retired on 2026-10-20 to `config/programs_retired/` and replaced by the 40-task corpus of Sec. 15; `coffee_bean_to_cup`, `coffee_iced_americano` and `coffee_latte` are now corpus ids with new contents) (`config/programs/`): `coffee_bean_to_cup` (19 commands), `coffee_iced_americano` (17), `coffee_latte` (19),
`coffee_cleanup` (9, from an `initial_state` with a spent puck and a low tank), the rewritten `coffee_make_espresso` and
`coffee_steam_milk`, and the coverage program with a pour and an add. Gemini 3.8 Flash grounding over the nine coffee programs:
117/117 phrases agree with the rules, 111/111 commands same status (2026-10-18); over all 37 programs 248/249 (the one "the clock").

## 12 Scene graph and sub-goals (2026-10-18)

Design: `claude_tasks/human_device_simulation/plans/2026-10-18-scene-graph-subgoals-design.md` (approved 2026-10-18); plan and
ledger next to it. What Sec. 6 promised ("state `s` is a scene graph … task progress is measured by predicates over the scene
graph") now exists as artifacts, the way Interactive Visual Gym represents world state (Sec. 3.1) and decomposes tasks into
sub-goals over partial graph state.

**The graph** (`device_video/semantic/scene_graph.py`, `build(graph, state, logic, t)`): rebuilt by the session after every command
(`Session.graphs`, index 0 = before the first command; `Session.changes` = one `diff` per command, empty for a refusal). Nodes: the
device (its logic's `graph_attrs()`: power, mode, `busy`, counters), parts (`joint`, `open`), controls (`joint`, `label`, `level`),
displays (`text`), regions, objects, containers that are no entity (the hopper), `left_hand` / `right_hand` (`holds`, `at`) and the
substances some container holds; every ledger row adds `unit`, `capacity`, `total` and its flags (`tamped`, `locked`, `puck`, `crema`,
`foamed`). Edges: `at` (object → region, or `home`), `held_by` (object → hand), `contains` (container → substance, `amount` in the
container's unit), `locked_in` (a locked row → its place). Counters the sub-goals need: coffee `shots_done`, `last_shot {key, mL, t_s,
verdict, stopped}`, `programmed_ml`, `steam_s_total`, `tare_g`, `scale_g`; microwaves `cycles_started`, `cycles_completed`, `clock`; range
`hot`, `heat_s` per zone, `oven_heat_s`, `clock`; printer `pages_printed`; every logic `busy`. The user prompt's state line
(`session.describe_state`) reads part openings, knob levels, object places and the hands from this graph (the two stored turn-1
prompts are byte-identical, `tests/test_action_space.py`). `semantic.json` carries `scene_graph: {initial, final}` and per action
`graph_changes`.

**Sub-goals** (`device_video/semantic/subgoals.py`): a task program lists them under `subgoals:`; each is `{id, words, when, all}` with
`when: once` (a milestone: satisfied by a false → true transition at a command index ≥ 1, so a state that already holds before the
first command is never a milestone by itself) or `when: end` (the default: must hold after the last command; the record says from
which command on it held). `all` is a conjunction of atoms in exactly two forms:

```yaml
{node: <id or "device">, attr: <name or dotted path>, is: v | not: v | min: v | max: v}
{edge: at | held_by | contains | locked_in, from: <id>, to: <id> | home | none [, min: v | max: v]}   # min/max: contains amounts
```

`load(prog, graph0)` validates every name against the initial graph (unknown node / attribute / edge / substance / key → `SubgoalError`
listing the valid names; a program without the key gets `progress: null`); `evaluate(subgoals, graphs, t_ref_s)` writes the progress
record: per sub-goal `first_true {command, t_s}`, `holds_from` (end), `true_at_end`, `satisfied`; `success`, `n_satisfied`,
`n_subgoals`, `t_ref_s` (the executor's end time = the manifest's total, the paper's reference duration for the in-time budget).
Predicates read the graph only — never the sentence, the normalized request or the feedback. String values in the YAML are quoted
(`"off"`, `"2 cup"`, `"6:30"`): PyYAML reads bare `off` as false and `6:30` as 390.

**Commands.** `python -m device_video semantic progress --all` (or `--program <id>`) replays every program on the CPU and rewrites
`outputs/semantic/<id>/semantic.json` and, for a recorded run whose steps are byte-identical to today's expansion, the run directory's
copy (achieved values re-read from `targets.npz`); a run whose steps differ is refused by name and nothing is written — today the four
`fam_move_*` runs (stored 2026-10-14, one look-at step older). It also writes `results/human_device_simulation/tables/task_progress.md`.
Pages: every task block shows its sub-goal strip (✓ / ✗, the words, `#command · time`, click seeks the videos), the sentence table
marks a satisfying sentence with ◆, the device header and the overview count tasks done; the 19 probe programs (`fam_*`, `space_*`)
say "no sub-goals (coverage program)".

**The 18 task programs** (2026-10-18, all `success: true`; `t_ref_s` in seconds): *(history: the coffee rows below are the retired programs; the corpus totals are in Sec. 15.5)*

| program | sub-goals | t_ref_s | program | sub-goals | t_ref_s |
|---|---|---|---|---|---|
| coffee_bean_to_cup (retired) | 7 | 144.43 | microwave_v2_cook | 5 | 51.45 |
| coffee_iced_americano (retired) | 4 | 129.33 | microwave_v2_reheat | 4 | 46.07 |
| coffee_latte (retired) | 5 | 148.91 | microwave_v2_defrost | 5 | 49.4 |
| coffee_cleanup (retired) | 5 | 56.67 | microwave_v2_set_clock | 2 | 19.18 |
| coffee_make_espresso (retired) | 5 | 89.35 | microwave_use | 5 | 42.29 |
| coffee_steam_milk (retired) | 5 | 36.64 | printer_use | 4 | 30.81 |
| coffee_program (retired) | 3 | 23.31 | range_boil | 3 | 31.15 |
| coffee_setup (retired) | 3 | 23.91 | range_bake | 2 | 14.72 |
| | | | range_set_clock | 2 | 18.06 |
| | | | range_stockpot | 2 | 27.16 |

Terminal sub-goals are the task's product plus the device not running (no tidy-up beyond what the program does); milestones are the
states the goal implies on the way. The four microwave tasks and the two range heating tasks stop after 4 s by design, so their
sub-goals say "cycle running" / "stopped" and "hot", never "cooked". Findings recorded, not fixed: `coffee_steam_milk` steams an empty
jug (the logic purges into the drip tray; its goal never promised foamed milk); extending the six demo cycles to completion would
need re-bakes and re-renders (≈ 50–70 H200-hours), declined by the user on 2026-10-18.

**On the page (2026-10-18, later the same day).** Each sub-goal record also lists its atoms (`all`, node ids resolved; `subgoals.atom_text`
prints one as `door.open ≤ 0.05`, `at(bowl, cavity_place)`, `contains(glass, ice) ≥ 75`), so the record is self-contained. Every task
block's strip has a collapsed "conditions over the scene graph" table (words · milestone / holds at the end · atoms) and the chip
tooltips carry the atoms. The Pipeline page draws the example run's graph before the first command and after the last one
(`pipeline_page.graph_svg`: four columns — parts · controls · displays | device | objects · containers | regions · hands · substances · home —
controls at rest fold into one box, edges are elbows through the column gap labelled by type and amount, what differs from the initial
graph is orange), then a table of what every command changed (`changes_table`: node attributes old → new, edges + − ~, ◆ where a
sub-goal became true), then the progress strip; its stage boxes name scene graph / sub-goals (stage 2) and progress record (stage 5).

## 13 Parameter sweeps (2026-10-19)

The mentor's question — "for actions like *turn the dial to 2:25*, can the number be specified arbitrarily?" — is answered by
construction and shown on a gallery tab. A number in a sentence is a free value: the quantity parser (`quantities.py`) turns
m:ss, "45 seconds", "three and a half minutes", "17 g", "375 °F", "level 7" into a number; the device logic maps it to a
continuous joint angle (the dial: 100 s per radian; the grind dose: linear in grams), a key-press plan (the oven: Bake then +
in 25 °F steps) or a ledger amount, and applies its own resolution and range (the Samsung-style panel shows 5 s steps, so 1:37
reads 1:35; the mechanical timer is exact to the second; levels are integers; out-of-range values are refused with the reason).
The bake drives the joint to that angle and the display texture is drawn from the state machine's text, so every value is a
different video. `config/sweeps.yaml` declares nine sets (dial time, timer knob, zone level, oven temperature, grind dose, pour
amount, press count, door opening fraction, move destination); `python -m device_video semantic sweeps` writes one program per
value (`sweep_<set>_<k>`, 22 programs, all baked and rendered on 2026-10-19); `device_video/sweep_page.py` builds the
**Parameter sweeps** tab: per set the template with its slot, a view switch and "play all", the clips side by side, and under
each clip the value, what the command changed in the scene graph (angle, display text, amounts) and the sentence as issued.

Found and fixed on the way: level 9 / "max" on the range knobs was refused ("0–8 levels") because the knob joint range is
written as 4.71 rad while level 9 is 4.7124 rad; `families.TURN_TOL` (half a degree) now governs both range checks and the
target is clamped into the joint range (problem.md 2026-10-19).


## 14 Continuous effects and the effect close-up camera (2026-10-19)

The second mentor requirement — a continuous argument (30 vs 50 mL, 20° vs 40°) must give a visibly different video, and the camera
must show the thing that changes — is met on the coffee station by four mechanisms (`claude_tasks/human_device_simulation/plans/
2026-10-19-coffee-continuous-effects-plan.md`):

- **Angles and lengths** are arguments of `open` / `close`: `open the hopper lid to 30°`, `pull out the drip tray to 6 cm`
  (`quantities.parse_angle` / `parse_length`; a hinge takes an angle, a slide a distance, a request past the travel is refused with
  the travel: "the hopper lid opens to 63°"). `normalized` carries `opening_rad` / `opening_m` and `opening_frac`. *(Historical for the
  lid: since 2026-10-20 the hopper lid is a lift-off prop, not a hinge (Sec. 15); the angle example on the station today is
  `swing out the steam wand to 40°`, the `wand_angle` sweep.)*
- **One scalable fill mesh per container** (`fx_<pid>_fill`, origin at the inner bottom, `blender/build_props.py::fill_column`;
  the tank and the hopper in `build_coffee_machine.py`) replaces the three or four stacked level meshes. The device logic snapshots
  the ledger before and after every pour and every wait chunk and attaches `level` entries `{id, v0, v1, capacity, height_m,
  carries}` to the step (`CoffeeMachineLogic.level_snapshot / level_entries / levels_initial`); the compiler turns them into timed
  `level` events (a pour's hold interval, a chunk's interval); `fx.level_keys` makes Z-scale keys (linear) and Z offsets for the
  caps riding on the surface (foam, crema); `bake_run.py` applies them. 30 mL and 50 mL are two heights, not one mesh.
- **The pour hold equals the amount** (`moved / POUR_RATE`, at least 0.5 s): the stream, the hold and the level rise coincide.
- **The effect close-up camera** (`config/scenes/coffee_machine.yaml: cameras.detail.mode: subject`): every emitted step names
  its `subject` (the anchor it acts on: the container poured into, the key, the part, the place) and its kind; the compiler's
  `motion.subject_track` places the camera at a per-anchor or per-kind offset from the subject, on the acting hand's own (outer)
  side — a right-hand step mirrors +x, a left-hand step −x — and an avoid box (the person's x range at the counter front) flips the
  side or pushes the lens out when that lands in the body; held over the step and blended over 0.5 s (an `overlap: true` look_at shares its start with the step after it: that step's subject wins, so a boundary never jumps); the assembler gives `cam.detail` two keyed empties instead of the
  hand-follow rigs. Other scenes keep the hand close-up (their steps carry no subject, their sequences are unchanged).
- **Empty means hidden**: a fill mesh carries `hide` keys next to its scale keys (`fx.level_keys`): hidden at frame 0 when it starts
  empty, shown over any event that holds liquid, hidden again after an emptying event — a zero-scale column would otherwise render as a disc
  of liquid colour on the container's floor. The glass and the pitcher are refraction-free clear glass (`build_props.glass_mat`: a
  Transparent BSDF with a constant 6 % glossy layer, Transparent on shadow rays — a refracting revolved glass bent every camera ray
  like a solid rod and a Fresnel coat darkened the whole glass), so a level is seen where it is and reads against the scene.
- **A fill looks like what it holds**: every level entry carries the ledger's dominant substance; at bake time the fill mesh of a container
  that starts empty takes the material of the first substance that fills it (`fx.fill_materials`: milk in the glass renders as milk, not as
  the glass's built-in americano); one material per fill per run.
- **Measured, not eyeballed**: `blender/visibility_probe.py` renders a check frame twice with flat emission materials (Cycles, 1 sample; the subject
  green; once as is, once with the rig and the hand-held props hidden; transparent containers hidden in both) and
  `device_video.visibility.report` gives the visible fraction; `tools/visibility_report.py` probes every continuous step of a run
  after lift-off (the end of the retreat that follows a pour or a part motion; a shot's consecutive wait chunks are one effect probed
  after the last) and a row passes `visibility.passes` only two-sided: ≥ 1000 unoccluded subject pixels in the 960×540 probe and
  ≥ 50 % of them visible past the body; `tools/effect_diff.py` compares the end frames of neighbouring sweep values inside the
  subject's box: at least 10 % of its pixels must move by more than 8/255 (the mean is printed too). Candidate poses are measured before the yaml changes (`tools/pose_explorer.py`, one job, ~3 s each). The proof sets are `pour_small` (30 / 50 / 100 mL into the transparent glass under the outlet) and `wand_angle` (20° / 40° / 55°) in
  `config/sweeps.yaml`.

## 15 Per-asset family sets: the coffee machine (2026-10-20)

Design: `claude_tasks/human_device_simulation/plans/2026-10-19-coffee-machine-exemplar-design.md` (Parts A, D, E); plan:
`…/2026-10-19-coffee-family-set-plan.md`; corpus: `…/2026-10-19-coffee-corpus.md`. The mentor's rule — every asset has its own action
families, with grounded arguments — is met by the coffee machine first: it has **45 family ids** (35 of its own + the generic ten as
the device's own entries) instead of the ten shared families, and 40 manual-derived tasks are written as sentences of exactly that set.
Measured on the CPU only (no new render): `results/human_device_simulation/tables/coffee_task_coverage.md`, `coffee_family_matrix.md`.

### 15.1 The mechanism

```
config/families/coffee_machine.yaml        the table: id, templates, slots (slot -> type), meaning, view, accept / refuse examples
  -> device_video/semantic/family_set.py   load_set(device_id) -> FamilySet; compile_template; parse_with(fs, text)
  -> device_video/semantic/families.py     expander_for(graph, state, logic) -> CoffeeExpander when the scene has a set, else Expander
  -> device_video/semantic/coffee_families.py   CoffeeExpander(Expander): one fam_<id> method per coffee family
  -> device_video/semantic/device_logic.py CoffeeMachineLogic: preconditions (check_*), continuous effects (plans, levels), state
```

- **Table to parser.** A template is literal words, `<slot>` (a named argument; its pattern is `family_set.SLOT_PATTERNS[slot]`, its
  type is declared under `slots`) and `(…)?` (optional words). `parse_with` normalises the sentence as `parse_action` does (case,
  final full stop, the "with my left hand" suffix), tries the coffee families in table order (first match wins) and falls back to the
  generic parser, which raises "not an action sentence I know" for anything else. The loader fails loudly: a missing yaml key, a slot
  without a pattern, a slot not declared, a duplicate id, a generic id unknown to `families.FAMILIES` are errors, not defaults.
- **Table to executor.** `Session` builds its expander with `expander_for`; for `coffee_machine` that is `CoffeeExpander`, whose
  `fam_<id>` methods build the steps from a few helpers (`_move_to`, `_set_part`, `_dial`, `_press_key`, `_run_chunks`, `_use_tool`,
  `_handle_prop`, `_pour_out`). Every method asks the logic first (`check_*` returns a reason or nothing, so a refusal says what is
  wrong), then emits steps, then reads the effect back from the logic; a refusal rolls the state back. Other devices keep `Expander`
  and are byte-identical (tests compare their expansions).
- **The printed space.** `action_space.device_action_space` prints the 45 entries in table order: the meaning line, the templates and
  one line per slot (`slot_text:` in the yaml for value slots; key, container, part, object and place slots are filled from the
  scene). `semantic space --scene coffee_machine` writes `outputs/…/semantic/action_space/coffee_machine.{md,json}`; the JSON carries
  `family_set: coffee_machine`. The page's acceptance check (`space_page.py`) iterates the space's own families.
- **Acceptance.** `tools/coffee_coverage.py` replays the 40 corpus programs and writes the two tables; the tests assert 40/40 tasks, the
  used-family set and the unused generic set.

### 15.2 The coffee families

`<slot>` names are the yaml's; "-> " separates the precondition from the effect (the yaml's `meaning`, abridged by the table generator
only in the arrow). Preconditions are checked by the logic; a failed one is a refusal with a reason.

| id | model-facing forms | argument | precondition -> effect | motion |
|---|---|---|---|---|
| `power` | `turn the machine <on_off>`; `switch the machine <on_off>` | on_off (level) | — -> power on / off; the display and the lights follow | press POWER |
| `program_shot` | `program the <key> shot to <qty>` | key (key), qty (quantity) | power on -> programmed_ml[key] = mL (20–90 mL) | press PROGRAM, the shot key, wait while it runs, press the key again |
| `select_filter` | `select the <filter> filter` | filter (level) | power on -> filter = single / double (its light comes on) | press FILTER SIZE (once or twice) |
| `preheat` | `preheat <ref>` | ref (container) | container empty -> warm; 60 mL of hot water run in, then emptied into the sink | container to the hot-water outlet, steam dial to hot water, 60 mL, dial off, pour out into the sink, carry home |
| `fill_hopper` | `fill the hopper with <qty> of beans`; `fill the hopper` | qty (quantity) | the bean bag holds ≥ g -> hopper beans + g (0–250 g, default: to full; the bean level rises) | lid off to the top deck, pour the bean bag into the hopper, lid back (lift 6 cm) |
| `set_grind_size` | `set the grind size to <size>` | size (level) | — -> grind size dial angle, grind_size (1–16 / fine 3, medium 8, coarse 14) | turn the GRIND SIZE dial |
| `set_dose` | `set the dose to <qty>` | qty (quantity) | — -> grind amount dial angle, dose_g (8–22 g) | turn the GRIND AMOUNT dial |
| `grind` | `grind <qty> into <ref>`; `grind into <ref>` | qty (quantity), ref (container) | hopper ≥ g, lid on, basket empty -> grounds + g (default: the dose dial; the heap rises) | container into the grinder cradle, grinder runs g / 2 s, container back home |
| `dose` | `dose the portafilter from the dosing cup` | none | the dosing cup holds grounds -> the grounds move into the portafilter | pour the dosing cup into the portafilter |
| `distribute` | `distribute the grounds( with the WDT tool)?` | none | grounds in the basket, not tamped -> distributed (the heap flattens) | use_tool stir: WDT tool, 3 circles of 12 mm over the basket, back home |
| `tamp` | `tamp the grounds <pressure>` | pressure (pressure) | grounds in the basket -> tamped; full-column puck height 22 − 4·kPa/15 mm, ≥ 15 mm (lightly 5, firmly 15, N kg = N kPa) | use_tool press_down: the tamper base from 3 mm over the rim down to the tamped puck's top, 0.6 s hold, back home |
| `lock` | `lock the portafilter into the group head`; `lock the portafilter in the group head` | none | portafilter held, basket not spent -> locked (handle angle 0 -> 45°) | carry the portafilter to the group head, twist in (pick_place twist 0.8 rad) |
| `unlock` | `remove the portafilter( from the group head)?`; `unlock the portafilter` | none | portafilter locked, hand empty -> unlocked and placed home (handle angle 45 -> 0°) | twist out (-0.8 rad), set down at its home |
| `purge_group` | `purge the group head for <dur>` | dur (duration) | power on, no portafilter or an empty one -> tray + 15 mL/s, group_dirty false (1–10 s) | press 1 CUP, water runs for s, press 1 CUP |
| `brew` | `pull a <shot> shot`; `brew <qty> of espresso`; `brew for <dur>` | shot (shot), qty (quantity), dur (duration) | locked, tamped, cup under -> cup espresso + flow × t (fill, crema cap), gauge needle, last_shot (single 30, double 60, ristretto 20, lungo 90 mL) | press 1 CUP or 2 CUP, the shot runs to its target, stops itself |
| `stop` | `stop the shot` | none | shot running -> stopped (the running key is pressed) | press the running shot's key |
| `weigh` | `weigh <ref>` | ref (object) | scale free -> the object on the scale, the reading shows its weight | carry the object to the scale; the reading shows its weight |
| `tare` | `tare the scale` | none | — -> the scale reads zero | press TARE |
| `knock_out` | `knock out the puck`; `knock the puck out` | none | spent puck in the basket -> puck in the knock box (count + 1) | portafilter to the knock box, handle_prop tap (2 taps, 3 cm), home |
| `steam` | `steam the milk for <dur>`; `steam the milk until <texture>`; `steam the milk to <celsius>` | dur (duration), texture (texture), celsius (level) | ≥ 50 mL milk in the jug, wand out -> foam 10 mL/s after 4 s up to 120 mL, milk_temp_c ≤ 100 °C, wand_dirty (2–20 s; velvety 8, thick foam 14; °C at 5 °C/s from 4 °C) | wand out to 0.6 of its travel, jug under it, steam dial to steam, wait, dial off, jug down at jug_down |
| `purge_wand` | `purge the steam wand( for <dur>)?` | dur (duration) | nothing under the wand -> tray + 10 mL/s, wand inside clean (1–5 s, 2 s by default) | steam dial to steam, wait, dial off |
| `wipe` | `wipe <ref>( with the cloth)?` | ref (place) | cloth in reach -> wiped; the steam wand also wand_dirty false (milk film hidden) | use_tool stroke: cloth, 3 strokes over the wand tip / tray / machine / counter, back home |
| `swirl` | `swirl the jug` | none | foamed milk -> swirled (bubbles hidden, the cap smooth) | handle_prop swirl: the jug in a 15 mm circle |
| `tap` | `tap the jug on the counter` | none | foamed milk -> tapped (bubbles hidden) | handle_prop tap: the jug lifted 3 cm and set down |
| `pour_milk` | `pour <qty> of milk slowly into <ref>`; `pour the milk for latte art` | qty (quantity), ref (container) | foamed milk, a shot with crema in the cup -> cup milk + mL (fill), rosetta decal when ≥ 80 mL | pour with tilt_deg (45 deg), at the milk rate |
| `hot_water` | `dispense <qty> of hot water into <ref>` | qty (quantity), ref (container) | power on, container under the outlet -> + mL at 15 mL/s (fill), tank − mL (20–300 mL) | container to the hot-water outlet, steam dial to hot water, wait, dial off |
| `refill_tank` | `refill the water tank`; `fill the water tank with <qty>` | qty (quantity) | the pitcher holds ≥ mL -> tank + mL (default: to full; the level shows through the translucent tank) | tank slid out, pour from the pitcher, tank slid in |
| `replace_filter` | `replace the water filter` | none | tank out -> filter_age 0; the old cartridge in the sink | tank slid out, old cartridge twisted off into the sink, new one twisted onto tank_filter_seat, tank in |
| `empty` | `empty <ref> into the sink` | ref (container) | the drip tray / knock box / water tank / jug / cup holds something -> its contents 0 (the level falls) | pour out into the sink (from under the hot water outlet when the sink is out of reach where it stands; or slide the tray / tank out and in); carry home |
| `rinse` | `rinse <ref> under the hot water outlet` | ref (container) | — -> clean (dirty false); 45 mL of water run in, then emptied into the sink | container to the hot-water outlet, hot water 3 s = 45 mL, pour out into the sink, carry home |
| `backflush` | `backflush the group head <n> times` | n (count) | blind basket in the portafilter, locked -> 1 CUP held 10 s, tray + 30 mL per cycle, group_dirty false (1–10 cycles) | cleaning disc into the basket (carries), portafilter locked, n x (hold 1 CUP, wait), unlock, disc home |
| `clean_cycle` | `run the cleaning cycle` | none | blind basket + tablet in, locked, CLEAN light on -> light off, tray + 150 mL | disc and a tablet into the basket, lock, hold 1 CUP 3 s, 25 s cycle, unlock, disc home |
| `descale` | `descale the machine` | none | tank out, 100 mL of descaler, water to 1000 mL, tank in -> DESCALE light off, tray + 300 mL | tank out, pour descaler then water, tank in, hold 2 CUP 5 s, 25 s cycle |
| `clean_grinder` | `clean the grinder` | none | hopper empty -> hopper and upper burr off, brushed, back on; grinder_clean | lid and hopper off, burr out, use_tool stroke: grinder brush at burr_seat, burr and hopper back |
| `empty_hopper` | `empty the hopper into the bean bag` | none | hopper holds beans -> the beans back in the bag (hopper level 0) | lid and hopper off, pour into the bean bag, hopper and lid back |

**The generic ten as the device's own entries.** `open`, `close`, `press`, `turn`, `set`, `move`, `pour`, `add`, `wait`, `look_at`
carry only id / meaning / view in the yaml and are parsed by `families.parse_action` exactly as for every device. `add` is in the set
because the iced drinks use `add 3 scoops of ice into the glass`. `go_to`, `pick_up` and `place` are still refused with a reason.
Of the ten, the corpus uses `move` (23 tasks), `pour` (7), `add` (2), `wait` (2) and `press` (1); `open`, `close`, `turn`, `set` and
`look_at` appear in no corpus sentence (the hopper lid is a lift-off prop, and the machine's own families set its dials and its
power) and are covered by the sweep programs of plan 3.

### 15.3 New motions

Added for this set in `device_video/motion.py` (all with min-jerk timing, lean solved for the farthest sample, tests in
`tests/test_motion_tools.py`):

| step / key | what | used by |
|---|---|---|
| `use_tool` `stroke` | back-and-forth strokes of `length_m` along an `axis` over an anchor, `strokes` times | `wipe` (cloth, 3 strokes; up and down the wand's own axis beside it), `clean_grinder` (brush tilted 45° handle-up into the throat: `tilt_rotvec`) |
| `use_tool` `stir` | horizontal circles of `radius_m`, `turns` times | `distribute` (WDT tool, 3 x 12 mm) |
| `use_tool` `press_down` | straight down `depth_m`, hold `hold_s`, up; its `level` entries run over the descent + hold | `tamp` (rim + 3 mm to the puck top, 0.6 s) |
| `use_tool` `above_m` / `shift_xy_m` / `tilt_rotvec` | the motion centre = the anchor + (shift_xy_m, above_m) (above_m defaults to 0.02 m: every coffee family passes its own, the tool's working end on its work surface); the tool tilted about its contact point at the work | `distribute`, `tamp`, `wipe`, `clean_grinder` |
| `use_tool` `twist` | yaw to `angle_rad` and back | available; a twist that stays is `pick_place twist_rad` (lock, hopper, cartridge) |
| `handle_prop` `swirl` | the held prop in a circle in place | `swirl` (the jug) |
| `handle_prop` `tap` | the held prop lifted `lift_m` and set down, `taps` times | `tap` (the jug), `knock_out` (the portafilter, 2 taps) |
| `pour` `tilt_deg` | the pouring prop tilted to a given angle | `pour_milk` (45 deg), `descale` (descaler) |
| `pick_place` `carries: [ids]` | props that move rigidly with the carrier (the cleaning disc in the portafilter's basket, a prop resting on the moved prop) | `backflush`, `clean_cycle` |

`use_tool` picks a tool at its home, carries it to a place anchor, performs the sub-motion with the tool's working end (the prop
origin, bottom centre) at the anchor, and sets it back home: one step, `TOOL_PHASES` reach 1.2 + grasp 0.4 + carry 1.2 + back 1.2 +
place 0.4 + release 0.5 s around the motion. Each of these steps names its `subject` so the effect close-up camera (Sec. 14) frames
it. A step that raises `motion.OutOfReach` fails the compile; the corpus compiles 40/40 without one.

### 15.4 State and corpus attributes

The coffee logic gained the state the families need (field -> scene-graph attribute): device `power` (**starts on**; "turn the machine
on / off" in the state it already has is accepted as a no-op saying "already on / off"), `filter`, `programmed_ml` per key, `group_dirty`,
`wand_dirty`, `clean_light`, `descale_light`, `grinder_clean`, `filter_age`, `backflush_cycles`, `hopper_on`, `burr_on`, `locked`
(read from the portafilter's ledger flag), `last_shot`, `busy`; ledger-derived `tray_ml` (tray capacity 500 mL), `knock_box_pucks`,
`tank_ml`, `hopper.beans_g`, `water_tank.cartridge` (`new` / `old` / none); portafilter `grounds_g` (capacity 22 g), `tamped_kpa`,
`distributed`, `puck`; jug `milk_ml`, `foam_ml`, `milk_temp_c`, `swirled`, `tapped`; per vessel (cup, glass_cup, glass) `espresso_ml`,
`milk_ml`, `water_ml`, `ice_scoops`, `crema`, `rosetta`, `warm`, `clean`. `tamped_kpa` is the single knob for tamping (setting it sets
the ledger flag; a ledger `tamped` flag alone raises). Derived attributes are never set directly: asking for them raises and names where
to set them.

**Start states.** A program may carry `start_state: {device: {…}, ledger: {<container>: {contents, flags}}, at: {<prop>: <place>}}`
(`program.initial_state_of`; the older `initial_state` is still read, both together raise). `CoffeeMachineLogic.apply_start_state`
accepts only the listed device fields (an unknown key is a KeyError listing the valid ones), then the ledger rows, then `at`, then the
start-state effects (lights, wand film) are put in the settle step; the prompt's state line says the non-default conditions ("CLEAN
light on; steam wand dirty; …"). Sub-goals are conditions over these attributes (Sec. 12) and are **two-sided** for amounts (value
+/- 0.5), so a double shot does not satisfy a ristretto; texture classes stay one-sided (cappuccino `foam_ml >= 100`, latte 80 to 100,
flat white `foam_ml <= 60`).

**Layout and the sink.** The station has 25 props (the twelve of Sec. 11 + cloth, cleaning_disc, tablet_tub, descaler, wdt_tool,
filter_cartridge, filter_cartridge_new, grinder_brush, glass_cup, sink, hopper, hopper_lid, burr). Props whose home is not on the
counter use generated device anchors: cloth on `top_shelf` (machine top, front right), cleaning disc on `deck_end_left`, the seated
hopper on `hopper_seat`, the burr on `burr_seat`, the old filter cartridge on `tank_filter_seat`. The sink (a basin without grasps,
at (-0.40, 0.32)) has two anchors, `sink_in` and `sink_edge` (the basin's near-right corner): right-hand props pour over the edge;
where even that is out of reach a liquid vessel is first set under the hot water outlet (one pick_place in the same command; the
basin is reachable from there) and poured into the sink, then carried home; the message says so (whole-plan review: the drip-tray
fallback is gone; pucks the sink cannot take are refused). The hopper lid lifts 6 cm (12 cm was 2.2 cm past reach, job 373376).

### 15.5 The corpus (40 tasks) and the retirement

`config/programs/coffee_<id>.yaml`, 40 files: 15 drinks (espresso_single, espresso_double, bean_to_cup, ristretto, lungo, americano,
long_black, iced_americano, latte, cappuccino, flat_white, cortado, macchiato, iced_latte, hot_water_tea), 7 preparation tasks
(grind_dial_dose, dosing_cup, weigh_tare, distribute_tamp, program_shot, double_wall, preheat), 18 maintenance tasks (purge_group,
purge_wipe_wand, knock_out_rinse, empty_tray, empty_knock_box, refill_tank, replace_filter, backflush, clean_cycle, descale,
clean_grinder, empty_hopper, wipe_machine, rinse_jug, rinse_cup, start_of_day, end_of_day, weekly). Each file has a header comment,
`corpus: {row, tier, rendered}`, an optional `start_state`, `actions` and `subgoals`. 12 are marked rendered (espresso_double,
bean_to_cup, ristretto, americano, iced_americano, latte, cappuccino, flat_white, backflush, descale, clean_grinder, end_of_day), the
other 28 are CPU-only tasks.

Totals (2026-10-20): 40/40 tasks succeed, 232/232 sentences accepted, 81/81 sub-goals satisfied, 40 of the 45 families used (all 35
coffee ones; unused: open, close, turn, set, look_at), run length 3339.3 s in all; all 40 compile with no `OutOfReach`.

The nine earlier coffee programs (coffee_bean_to_cup, coffee_iced_americano, coffee_latte, coffee_cleanup, coffee_make_espresso,
coffee_steam_milk, coffee_program, coffee_setup, space_coffee_machine) are **retired** to `config/programs_retired/`; the catalog,
`progress --all` and the tests glob only `config/programs/`. Three corpus ids reuse retired ids (bean_to_cup, iced_americano,
latte); their old runs were moved to `outputs/human_device_simulation/retired/` (README there). Sec. 7, 11 and 12 describe those
retired programs and are kept as history.

## 10 Three layers: primitives, aliases, procedures (2026-10-21)

Date 2026-10-21 (minimal-actions design, `claude_tasks/human_device_simulation/plans/2026-10-21-minimal-actions-design.md`). The coffee
machine's 45-family set of 2026-10-19 covered the device but compressed whole procedures into single sentences (`descale the machine`,
`backflush … 5 times`), so 6 families carried the 40-task corpus and 27 appeared in ≤ 2 tasks. The set was re-cut on one criterion:

> A family is **minimal** when a sentence of it is the smallest instruction one person gives another — one verb, one target object or
> control, at most one quantity — and has exactly one effect on the scene graph. Grip, lift, path and timing stay inside the expander.

| Layer | What it is | Where | Count (coffee machine) |
| --- | --- | --- | --- |
| primitives | the families: parsed, grounded, checked, executed; the only things a user model says | `config/families/coffee_machine.yaml` `families:` | 17 = 10 generic-role (look_at, read, wait, press, turn, open, close, move, pour, add) + 7 coffee (grind, distribute, tamp, knock, swirl, tap, wipe) |
| aliases | another way to say exactly one primitive sentence: static `args` with `{slot}` substitution, or `computed: true` (the expander builds the request from the state: power, select_filter, stop, unlock, latte_art) | the same file, `aliases:` | 12 |
| procedures | a named list of primitive / alias sentences with `{param}` substitution, included by a program as `{proc: id, args: {…}, times: n}` and expanded when the program is loaded; never said by the user model | `config/procedures/coffee_machine.yaml` | 27 |

New primitive forms: `wait until <condition>( for at most <dur>)?` (seven condition forms; the wait ends exactly at the condition's crossing,
is refused at once when nothing running can bring it about, and after the cap), `read <ref>` (the scale, the gauge, the lights, any
container), `pour <everything | half | up to <level> | qty> … ( slowly)?`, `grind` (the push: the dial dose runs by itself) / `grind <qty>`
(the manual hold), `knock out the puck`, `brush the grinder throat`. The device logic became **state-driven**: a 1 CUP / 2 CUP press runs
whatever the basket allows (espresso, an untamped shot, water through a spent puck, a dump behind the blind disc, water through the open
group head), a held key is the manual run, a hold of a cycle's length with the matching state starts that cycle, the steam dial foams what
is under the wand or purges into the tray, hot water warms (60 mL) and rinses (45 mL, then emptied) what receives it. The corpus of 40
tasks is `2026-10-21-coffee-corpus-v2.md`; its diversity is measured by `tools/coffee_coverage.py` (`results/human_device_simulation/tables/
coffee_diversity.md`): primitive usage entropy, tasks per primitive, slot value spread, primitive × object pairs, the long tail, the tasks
that interleave a running process with other work.

**One clip per primitive (2026-10-21).** `config/primitive_clips.yaml` gives every primitive of the coffee set one short program — the
primitive's own sentence or two after the least setup that makes them possible (a `start_state`, or one sentence issued before: `press the
1 CUP key` before `wait until the shot stops`, `open the drip tray` before `close the drip tray`) — and `python -m device_video semantic clips`
writes them as `config/programs/prim_<primitive>.yaml` (`device_video/primitive_clips.py`: every primitive exactly once, every clip
sentence parsed by its primitive). Baked and rendered like any run (17 runs, 200 s in all), they appear on the Action space page under the
primitives (`space_page.clips_html`: the clip in the view that shows its effect best, the primitive, what the sentence changed, the sentence,
the setup in grey; a view switch and "play all" as on the sweeps page), so each family has a video of its own instead of a span inside a task.
