# Coffee station: rich movable parts, a contents ledger, pour / add, four drink workflows

Design, 2026-10-18. Status: draft for approval. Scope: `experiments/human_device_simulation`, device `coffee_machine`,
scene `coffee_machine`, the semantic layer (`device_video/semantic/`), the bake / render pipeline and the published page.

## 1. Intent and why

The mentor's requirement (2026-10-18): the coffee asset's movable parts must be rich enough that diverse, complex
workflows can be reproduced in the simulation — making espresso from beans, an iced americano, a latte, cleaning up —
at the difficulty of the Interactive Visual Gym CookSim tasks (10–20 semantic commands with ordering constraints and
plausible mistakes). A reference short (Tanner Colson, "How to make good espresso") shows a single-dose grinder with a
hopper of beans, a dosing cup, a bottomless portafilter, a tamper on a mat, a scale, a double-wall glass, a lever
machine, the extraction stream and crema, and a bean bag with a roast date. The video is a reference, not a spec: we
keep our Barista-Express-style integrated machine (one device per scene, as the harness is built) and make the whole
*coffee station* rich enough that every object and step in that video, and in the other three workflows, exists here.

Everything must run through the existing chain: the user-model text block and prompt (two IVG fields), the
rule-based parser, Gemini grounding, device logic and feedback, expansion to primitives, the baker (MIG), the three
camera renders, the page.

## 2. Goals, non-goals, anti-goals

Goals
- G1. Every manipulation in the four workflows (Sec. 6) is a semantic command on a part, control, prop or place of
  the station; nothing is "assumed to have happened".
- G2. Contents are tracked: beans, grounds, water, espresso, hot water, milk (plain / foamed), ice, pucks — as a
  ledger with masses or volumes and capacities. Feedback reports them; the renders show them (fill levels, heaps,
  streams), labelled `illustrative_effect`.
- G3. Two new families, `pour` and `add`, implemented end to end (parser, grounding kinds, preconditions, ledger,
  expansion, feedback, page), without persistent holding across commands: a pour is pick up → carry → tilt over the
  target → set back, in one command, like `move … back where it was`.
- G4. Four workflow programs baked, rendered and published, plus the coverage program extended by the new families,
  plus the device page's parts diagram and props list updated. The four other scenes and their 28 programs keep
  producing byte-identical sequences. The five existing coffee programs are rewritten under the new rules (their
  scene changes anyway: new props, bottomless portafilter, three-position dial, hopper lid) and re-baked and
  re-rendered together with the new ones, so every coffee video shows the station the page describes.
- G5. Mistake affordances for later scheduled-event work: wrong grind size (shot too fast / choked), forgot to lock
  the portafilter, forgot the cup, hopper lid open while grinding, steam dial left on, empty water tank, no milk in
  the jug, tamping an empty basket — each a precondition refusal or a measurable bad outcome in the feedback.

Non-goals
- No fluid or granular simulation; levels, heaps and streams are authored visuals driven by the ledger.
- No lever machine, no standalone grinder, no second device in the scene, no manufacturer accuracy.
- No taste or quality model beyond shot time vs. grind size.
- Not the user-agent loop, not the assistant, not locomotion, not persistent held objects across commands.
- Liquids in the other scenes (kettle on the range) are out of this iteration; the ledger is designed generally.

Anti-goals (would make this a failure even if it "works")
- Parts or props no command can use. Every new part, control, prop and place appears in at least one program.
- Visuals that lie: a cup that looks full without the ledger saying so, a display that shows a number the logic did not
  compute.
- Regressions in the other devices, the pages or the 33 programs.

## 3. The station: parts, controls, places

Existing (kept): body with alcove, group head, grinder cradle, hot-water outlet, cup-warming top deck; keys POWER,
FILTER SIZE, PROGRAM, 1 CUP, 2 CUP (contact-tested); grind amount dial, grind size dial, steam dial, pressure gauge
needle (effect); steam wand (swing), drip tray (slide), water tank (lift).

New movable parts and controls on the machine
- **Hopper lid**: hinge at the back of the hopper, 0 → 100°, `open` / `close` family (open to a fraction allowed).
  Grinding with the lid open is refused ("close the hopper lid first"); adding beans needs it open.
- **Steam dial, three positions**: HOT WATER (−), OFF (0), STEAM (+). `turn`/`set … to steam | off | hot water`.
  Hot water flows from the hot-water outlet while on HOT WATER; steam from the wand while on STEAM.
- **Portafilter twist-lock**: `move the portafilter into the group head` ends with a visible 45° twist and the ledger
  flag `locked`; moving it out unlocks. No new control; the executor animates the twist. Brewing with it unlocked or
  absent is refused.
- **Tamping**: `move the tamper onto the portafilter` presses down (existing motion) and sets `tamped`; tamping an
  empty basket is refused.

New station objects (static parts of the device assembly: their anchors, keys and display use the device mechanisms)
- **Scale** on the counter at the right of the machine, inside the device assembly: a thin 150 mm pan, a 7-segment
  display (grams, one decimal) and a TARE key (a contact-tested push key like the panel keys). Place "on the scale".
  It weighs what is set on it (dry mass + contents) minus the tare. It stays where it is (not a prop), so the shot is
  judged by time and volume at the machine, not by weight under the cup.

New props (config/props.yaml + blender/build_props.py)
- **bean bag** (open top, roll-fold, a printed roast date), 250 g of beans at start.
- **dosing cup** (steel, 60 mm): can sit in the grinder cradle instead of the portafilter.
- **glass** (double-wall, 300 mL) for the americano.
- **ice bucket** with a **scoop** resting in it (ice = 25 g per scoop, 10 scoops at start).
- **milk carton** (1 L, 1000 mL at start) and a **water pitcher** (1.5 L) for the tank.
- **knock box** (a bar across a bin, 1.2 kg so it stays put): place "on the knock box" is a scene anchor on this
  prop; setting the portafilter there knocks the puck out (ledger: basket → empty, a puck lands in the box, `fx_knock`).
- the **scoop** starts on the counter beside the ice bucket (props always start on the counter).
- existing portafilter becomes bottomless (naked) with a 54 mm basket; tamper, jug (350 mL) and cup (200 mL) stay.

Places (regions, in the words a move takes)
in the grinder cradle · in the group head · under the group head · under the steam wand · under the hot-water
outlet (new) · on the scale (new) · on the knock box (new) · on the top deck (new) · on the counter (home) · back where
it was.

## 4. The ledger

One table per scene, owned by the device logic, serialised in `semantic.json` and in the state line the user model
reads (so "the cup has 60 mL of espresso" is visible as text, as the paper's state-assisted users have). The table
below is the scene's default start; a program may override rows with an `initial_state:` block (hopper beans, jug
milk, basket grounds / tamped / locked / puck, tank water, cup contents), which the session applies before the first
command, writes into `semantic.json` and the prompt, and which the page shows as "starts with …". Defaults: hopper
60 g (three doses), jug empty, basket empty, tank 1200 mL, every other container as listed.

| container | contents (unit) | capacity | starts with |
|---|---|---|---|
| hopper (device) | beans (g) | 250 g | 60 g (the bean workflow adds 120 g from the bag first) |
| portafilter basket | grounds (g), `tamped`, `locked`, `puck` | 20 g | empty |
| dosing cup | grounds (g) | 25 g | empty |
| cup | espresso / hot water / milk (mL), foam flag | 200 mL | empty |
| glass | ice (g), espresso / hot water / milk (mL) | 300 mL | empty |
| jug | milk (mL), `foamed` | 350 mL | empty |
| water tank (device) | water (mL) | 2000 mL | 1200 mL |
| drip tray (device) | water (mL) | 300 mL | 0 |
| knock box (prop) | pucks (count) | — | 0 |
| bean bag | beans (g) | 250 g | 250 g |
| milk carton | milk (mL) | 1000 mL | 1000 mL |
| water pitcher | water (mL) | 1500 mL | 1500 mL |
| ice bucket | ice (g) | 250 g | 250 g |

Rates and rules the logic applies (all authored constants, written in the rules section of the text block where the
user model needs them):
- Grinder: runs while the portafilter or the dosing cup is in the cradle, the lid is closed and the hopper has
  beans; dose = grind amount dial (8–22 g over the dial's range, default 18 g), ground at 2 g/s; `fx_grind`.
- Grind size: the dial's setting domain is a grind size 1 (finest) … 16 (coarsest), the words fine = 3, medium = 8,
  coarse = 14; angle θ = θmax · (size − 8.5) / 7.5; the dial at rest is the middle of the scale (8.5). Turning by an angle (`coffee_setup`) still
  works and the logic reads the size back from the angle.
- Shot: a cup key with a locked, tamped, non-empty basket and a cup or glass under the group and ≥ 60 mL of water in
  the tank. 1 CUP = 30 mL, 2 CUP = 60 mL; flow = 2.4 mL/s · 2^(θ/θmax) (coarse → fast, fine → slow) after 5 s of
  pre-infusion; pressing the same key again stops early. The reported shot time counts from the key press and includes
  the pre-infusion: at the rest size 8.5, 60 mL takes 30.0 s (30 mL: 17.5 s); size 8 → 31.2 s; size 7 → 33.7 s; size 14 (coarse) → 20.0 s;
  size 3 (fine) → 46.6 s.
  Bands: 2 CUP (60 mL) in range at 25–35 s, 1 CUP (30 mL) at 15–25 s; faster is "too fast — grind finer", slower
  "choked — grind coarser"; the verdict is in the feedback of the wait that ends the shot (and in the state line).
  Espresso into the cup (crema cap), tank −volume, gauge needle rises, `fx_brew`.
- Hot water: 15 mL/s from the outlet while the dial is on HOT WATER, into whatever is under the outlet (else the drip
  tray); tank −volume; `fx_hot_water`.
- Steam: with the dial on STEAM and the jug under the wand with ≥ 100 mL of milk, 6 s of steaming sets `foamed`; steam
  with no jug purges into the drip tray (+10 mL); `fx_steam`.
- Pour / add (Sec. 5) move contents by amount, capped by what the source holds and by the room in the destination
  (ACTION_SPACE.md Sec. 5): the feedback says what was poured and when the destination is full ("poured 140 mL of the
  150 mL asked; the cup is full"). "all" = everything that fits, "half" = half of the source's contents, capped the
  same way. Nothing is refused for amount except a pour from an empty source or into a full destination.
- Knock: portafilter set on the knock box with a puck → puck count +1, basket empty, `tamped`/`puck` cleared.
- Scale: displays the mass on it (sum of the props' dry masses plus their contents) minus the tare; TARE zeroes.

Visuals of the ledger (all `illustrative_effect`): each container gets a few authored fill meshes (3–4 levels, a crema
cap, a foam cap, three ice cubes, a bean heap at 2 levels, a grounds disc and a tamped puck, a water column in the
tank) as hidden children of the prop or device part, shown by *state* effect events that stay on until the next change
(a new, persistent kind of effect event: today's `fx_*` effects are shown only for the duration of one idle step and
hidden again at its end). A long wait that brews or grinds is expanded into a few idle sub-steps so the level steps up
during the wait; streams (`fx_brew`, `fx_grind`, `fx_steam`, `fx_hot_water`, `fx_pour`, `fx_knock`) remain per-step
effects.

## 5. The two new families

Signatures (ACTION_SPACE.md Sec. 3 already lists them as refused; they become available on this scene only):

- `pour <quantity | all | half> [of <substance>] from <container> into <container or place>`
  e.g. "pour 18 g of grounds from the dosing cup into the portafilter", "pour the espresso from the cup into the
  glass", "pour 150 mL of milk from the carton into the jug", "pour water from the pitcher into the water tank".
  Preconditions: source holds ≥ amount of that substance (or anything, when no substance is named); destination has
  room; destination reachable; the hopper needs its lid open; the tank's filler is at the top rear (no lid). Expansion:
  pick up the source (its grasp), carry over the destination rim, tilt for a duration proportional to the amount
  (`fx_pour` stream, the destination's fill rises, the source's falls), level, set the source back where it was.
- `add <quantity> of <substance> into <container>`: the substance names its source (beans → bean bag, ice → ice
  bucket via the scoop, milk → milk carton, water → water pitcher, grounds → dosing cup); for ice the scoop is picked,
  dipped, tipped over the glass and returned (`<quantity>` in scoops or grams). Otherwise identical to pour.

Quantities: g, mL, scoops, "all", "half". Grounding kinds: `container` = objects with a ledger row plus the device
containers (hopper, water tank, drip tray) and the knock box. Feedback: "poured 150 mL of milk from the milk carton
into the jug; the jug holds 150 mL; the carton is back on the counter".

## 6. The four workflow programs (each 10–20 commands) and the coverage program

1. `coffee_bean_to_cup` — open the hopper lid; add 120 g of beans into the hopper; close the lid; turn the grind size
   dial to fine; move the dosing cup into the grinder cradle; wait 9 s; move the dosing cup onto the scale; press TARE
   (before: tare with the empty cup) …; pour the grounds from the dosing cup into the portafilter; move the tamper onto
   the portafilter; move it back; move the portafilter into the group head; move the cup under the group head; press
   the 2 CUP key; wait 30 s; move the cup back. Feedback shows "60 mL in 24 s: in range".
2. `coffee_iced_americano` — add 3 scoops of ice into the glass; move the portafilter into the cradle; wait; tamp;
   lock in; cup under the group; 1 CUP; wait; pour the espresso from the cup into the glass; move the glass under the
   hot-water outlet; set the steam dial to hot water; wait 8 s; set it to off; move the glass back.
3. `coffee_latte` — pour 150 mL of milk from the carton into the jug; swing out the steam wand; move the jug under
   the wand; set the steam dial to steam; wait 8 s; set it to off; swing the wand back; (brew a 2 CUP shot as above:
   grind, tamp, lock, cup under the group, 2 CUP, wait); pour 120 mL of milk from the jug into the cup (60 + 120 =
   180 mL of 200 mL).
4. `coffee_cleanup` — `initial_state`: a used, locked portafilter with a puck; move the portafilter onto the knock
   box; move it back; set the steam dial to steam, wait 2 s, set it to off (purge, nothing under the wand); pull out
   the drip tray; push it back; pour 500 mL of water from the pitcher into the water tank; then (so the program shows
   the station ready again) move the portafilter into the group head.
5. `space_coffee_machine` (coverage) gains one pour and one add command.
6. The four older coffee programs are rewritten to the new rules: `coffee_make_espresso` grinds a full dose (wait
   9 s), tamps, locks, brews with the cup present and waits the shot out; `coffee_steam_milk` pours milk first and
   turns the dial to steam / off; `coffee_program` and `coffee_setup` stay as they are (no brewing).

A fifth program is not planned; a bad-outcome variant (coarse grind → "12 s: too fast") is run through the session
only (no bake) as a test and as the page's example of a measurable mistake.

## 7. What the pages show

- Coffee machine page: the new parts diagram (hopper lid, steam dial positions, knock box, scale), the props strip
  (every prop with its ledger row), the four task blocks with videos, phases, timeline and keyframes as today.
- Action space tab: `pour` and `add` rows for this device only (the other devices list them under "not on this
  device" with the reason "nothing to pour here"), the slots for `<quantity>`, `<substance>`, `<container>`.
- Overview tiles updated. Everything in words, no internal ids.

## 8. Acceptance

- Every program is accepted by the rules and by Gemini grounding (`semantic ground-eval` extended to the new
  programs; agreement reported), baked on MIG, rendered with the three cameras, and the key presses are contact-tested.
- One CPU frame per new hand–object interaction and per fill state is checked before any GPU job (project rule).
- The 33 existing programs re-expand byte-identically; 200+ tests pass; new tests cover the ledger arithmetic, the
  pour / add preconditions, the grind-size → shot-time rule, the knock, the scale display and the page rows.
- Docs: ACTION_SPACE.md (families, ledger, rules), README, the three task logs, problem.md if anything bites.

## 9. Decided here (so the builder does not have to)

- One device per scene; the station is one asset. The grinder stays integrated (cradle switch).
- Pour / add return the source to where it was in the same command; no held state across commands.
- The scale is a static station object with a device display and a contact TARE key (no prop displays, no per-frame
  transforms: the display and key mechanisms exist). The knock box is a prop with a scene `on_object` anchor. No
  tamping mat (props cannot start stacked, and it adds nothing a command can use).
- Fill levels are discrete (3–4 steps) show/hide meshes driven by persistent state-effect events; long waits are split
  into sub-steps so a level can rise during one command.
- Shot evaluation by time and volume at the machine (the scale weighs doses; it does not stop the shot).
- Units: beans and grounds in grams, liquids in mL, ice in scoops (25 g each; 1 g counts as 1 mL of room).
- Reach: the stance and the prop layout of this scene may be re-measured and moved (every coffee run is re-baked
  anyway). If the tank filler is still out of reach from the best stance, the tank refill and the pitcher are dropped
  from `coffee_cleanup` and the log says so; the tank is not made movable.
- Amounts never refuse: pours are capped (Sec. 4). Refusals are for state (lid, lock, empty basket, no cup, empty
  tank, no milk, empty source, full destination).
- Programs may carry `initial_state:`; the scene default is a station in use (60 g of beans in the hopper).

## 10. Constraints found in the code (2026-10-18 map; file:line in the experiment folder)

- Device build: a moving part is a `make_pivot` in `blender/build_coffee_machine.py` (pivots list at :231 must include
  it); `device_video/coffee_machine.py` `write_yaml` (:142-219) emits hinge/slide parts (`hinge()`/`slide()` :150-159,
  optional `open_angle_rad`), keys (`BUTTON_IDS` :22, `PANEL_CONTROLS`, `PANEL_X`), anchors (:175-194; place anchors =
  `rotation_wxyz` and no `grip_template`), `illustrative_effects`; there is no `displays:` block yet (model on
  `microwave_v2.py:251` + `emissive_image_material`; display states are 7-segment PNGs, digits only: show grams as
  `18.0`). The hopper lid is static today (:155-156). A new dial must be added to the dial tuple in
  `semantic/vocab.py:150`; new part words in `PART_NAMES` (:22-31), prop words in `PROP_NAMES` (:32-37), container ids
  at :206, region names in `REGION_NAMES` (:38-49); `INSIDE_REGION` (:50-52) has no coffee entry.
- Props: `config/props.yaml` schema (:1-75), `blender/build_props.py` (`lathe`, masses :215-217, measured grasps
  :223-232); props always start on the counter (`scene.py:95`); scene anchors with `on_object` (scene.py:112-114) make
  "on the knock box" work like `tamp_on_basket`; place-anchor `rotation_wxyz` is ignored by `act_pick_place`
  (motion.py:614).
- Move: `fam_move` families.py:458-496 (`_place_target` :411-448, occupancy :463-469, lift 0.12/0.14 m); execution
  `act_pick_place` motion.py:586-655 (phase fractions :592, attach proximity 2 cm :32, detour via the device front
  :619-637). `State.held` is never written (state.py); the compiler's `self.attached` persists within a sequence.
  A `pour` primitive is new in motion.py (pick → carry over the rim → tilt about the grasp axis → hold → set back).
- Refused families today: parser regexes families.py:81-85 (`pour`, `add`, `pick_up`, `place`), handlers :498-517,
  `UNAVAILABLE` action_space.py:47-53; tests pin the rejections on the range scene (test_semantic.py:175-191,
  `fam_rejections.yaml`) — they stay refused there ("nothing to pour here").
- Effects: only idle steps carry `effects` (motion.py:438-461); `fx_*` objects, props included, are shown for the step
  and hidden after (bake_run.py:116-127); a joint `effect_profile` ramps and resets (gauge needle). Persistent state
  effects are a new event kind in motion.py + bake_run.py. Display switching: display.py:95-152 + bake_run.py:144-178
  (materials named `*_display`).
- Dial settings: `quantities.parse_setting` (:185-198) knows off / on / time / weight; named positions (steam, hot
  water) go through `dial_target` (device_logic) and the parser.
- Chain: textures → Blender build → yaml → `build --scene` → `semantic run` (bake on MIG via
  `submit_jobs/human_device_simulation_bake.slurm`) → render array → `render --encode-only` → `site build`
  (parts diagram from every part with `joint_name`; props stills from props.yaml).

## 11. Left to the builder

Exact geometry and colours of the new parts and props (procgeo style of the existing builders), hand anchors, grips
and stand-offs (measure, then CPU-check frames), effect meshes (fill cylinders, heaps, streams), the per-second
constants of the fill animations, the order of the implementation milestones, and the SLURM job sizes.
