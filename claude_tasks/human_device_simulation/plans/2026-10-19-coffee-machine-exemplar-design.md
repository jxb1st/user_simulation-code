# Coffee machine as the exemplar asset — design (2026-10-19)

## Intent

Two requirements (user, 2026-10-19), to be met first on the coffee machine so the other assets can follow the same pattern:

1. **Every asset gets its own action family set**, rich enough to cover every real-world task on that asset. The five
   devices are too different to share one vocabulary. The coffee machine's set will not be small.
2. **Continuous arguments must change the video**: pour 30 mL vs 50 mL, open the lid to 30° vs 60°, must give clips that differ,
   and **the camera must clearly show the changing effect** (the fill rising, the lid angle, the heap of grounds), not the hand.

Real-world coffee tasks were collected from the Breville Barista Express instruction book, home-barista drink guides and
maintenance schedules (daily / weekly / monthly): drinks (espresso, ristretto, lungo, americano hot and iced, latte, cappuccino,
flat white, cortado, macchiato, hot water for tea), preparation (fill the hopper, grind by dose and size, dose, distribute, tamp,
lock, purge, preheat, weigh / tare, program the shot volume, choose the filter), milk (pour, purge the wand, steam to a texture,
wipe, swirl, tap, pour for latte art) and maintenance (knock out, rinse, empty the drip tray / knock box / tank, refill, replace
the water filter, backflush, cleaning cycle, descale, clean the grinder, empty the hopper, wipe the machine).

## Current state and why both requirements fail today

- The coffee machine exposes the **10 generic families** (press, turn, set, open, close, move, pour, add, wait, look_at) with
  coffee arguments (`outputs/human_device_simulation/semantic/action_space/coffee_machine.md`). Distribute, tamp with pressure,
  lock / unlock, purge, wipe, rinse, empty, backflush, cleaning cycle, descale, replace the filter, clean the grinder, preheat,
  brew by volume or time, steam to a texture, latte-art pouring cannot be written; tamping is "move the tamper onto the
  portafilter", locking is "move the portafilter into the group head".
- **Fill levels are quantized** (`device_logic.py::CoffeeMachineLogic.state_fx_for`: cup 4 steps of 200 mL, glass 4 of 300,
  jug 3 of 350, tank 3 of 2000, pitcher 3 of 1500; hidden meshes `fx_<pid>_fill_k` shown / hidden by `fx.py::state_fx_keys`).
  30 mL and 50 mL in the jug show the same mesh; the clips differ by 0.33 s of pour time. `open` takes a fraction, not an angle.
- The **detail camera follows the right hand** (`config/scenes/coffee_machine.yaml: cameras.detail.follow: IK_hand.R`), so it
  frames the hand, and the forearm covers the object acted on (known on the microwave scene too).

## Goals

- G1 A coffee-machine family set of 41 families (34 coffee-specific + the 7 generic ones kept as its own entries),
  declared in one config file, parsed, grounded, checked, executed and printed as the coffee machine's model-facing action space.
  Every family appears in at least one corpus task (rendered or CPU-only), and every prop is used by at least one family.
- G2 A corpus of 40 real-world coffee tasks as sentence programs with sub-goals; **40/40 accepted and sub-goals satisfied on the
  CPU** (`semantic progress --all`); a coverage table under `results/`.
- G3 Continuous effects: every quantity in a sentence drives a per-frame visible change (fill height, heap height, foam height,
  puck height, lid / wand angle, tray / tank travel, dial angle, scale reading, gauge needle); two values 20 mL / 10° / 2 g / 4 s
  apart give measurably different end frames.
- G4 An effect close-up camera that frames the subject of each step from the side away from the acting hand, with the effect
  mesh ≥ 50 % visible at the end of every continuous step (measured, not eyeballed).
- G5 12 representative tasks and 6 sweep sets (18 clips) baked, checked and rendered from three cameras; the other 28 tasks
  verified on the CPU only (user's decision 2026-10-19).
- G6 Page: the coffee page rebuilt from the new runs, the sweeps tab with the six continuous sets, the Action space tab showing
  the coffee machine's own family list; published with the panel card.

## Non-goals

- The other four devices keep their generic families and pages unchanged (they get their own sets later, by the same mechanism).
- No fluid simulation, no cloth simulation, no locomotion (feet stay fixed; everything is within reach), no LLM grounding changes.
- No two-handed coordination: the portafilter rests in the grinder cradle or on the counter while it is dosed, distributed and
  tamped; lock / unlock, wipe, swirl are one-handed. Nothing is carried from one command to the next (rule 2 stays).
- No sugar, syrups, chocolate (no mocha), no ice cream (no affogato). No sensors: temperature and pressure are derived readouts.

## Anti-goals (what would make this a failure even if it ran)

- Anything authored per value: every clip must come from the sentence's number through the same code path.
- A camera that shows the hand while the fill, heap or foam is hidden behind it.
- Quantized effects that make nearby values look identical.
- Hand-written HTML or a page that lists tasks the simulator did not actually run.

## Constraints

- Tillicum: bakes and check frames on MIG, renders on H200 in arrays via the existing helpers (`tools/submit_renders.sh`,
  `tools/encode_runs.sh`, `tools/publish_site.sh`); never compute on the login node. Rendering cost (builder check,
  2026-10-19, from the 2026-10-18 coffee runs of 57–149 s and 3.6 s/frame end to end): the 12 tasks run ≈ 1,300 s and the
  18 sweep clips ≈ 400 s including their set-up sentences (a steam sweep needs the milk pour, wand out and jug under first),
  i.e. ≈ 51 k frames per view. Three views ≈ 153 k frames ≈ 150 H200-hours ≈ $140 (approved, see "Decided by the user").
- The page repository `page/human_device_simulation` is at 808 MB of git history (474 MB of media); this re-render crosses
  1 GB, so the history is squashed first (approved, see "Decided by the user").
- Existing conventions: programs in `config/programs/*.yaml` (actions + subgoals), sweeps in `config/sweeps.yaml`, props in
  `config/props.yaml` + `blender/build_props.py`, grips in `config/grips.yaml`, device logic in `device_video/semantic/
  device_logic.py`, expansion in `device_video/semantic/families.py`, hand motion in `device_video/motion.py` (`_Compiler`),
  effects in `device_video/fx.py` applied by `blender/bake_run.py`, pages generated by `device_video/catalog.py` and friends.
- Tests: `pytest tests -q` from the experiment folder stays green; every family gets an accept and a refuse test; every pure
  function (level keys, camera track, coverage table) a unit test.

## Part A — the coffee machine's own family set

### Mechanism

- `config/families/coffee_machine.yaml`: the set. One entry per family: `id`, `templates` (the model-facing forms with
  `<slots>`), `slots` (slot → type: key | dial | part | object | place | container | substance | quantity | duration | angle |
  level | shot | texture | pressure | count), `meaning` (one line), `pre` (named preconditions), `effect` (named state effects),
  `motion` (named motion template + parameters), `view` (default sweep view). Synonyms per template are listed in the entry.
- `device_video/semantic/coffee_families.py`: `CoffeeExpander(Expander)` with one `fam_<id>` per coffee family; the parser
  is built from the yaml templates (`build_parser(set) → [(family, regex)]`); `session.py` / `program.py` pick the expander by
  the scene's device id (`coffee_machine` → `CoffeeExpander`, else the generic `Expander`). The generic `FAMILIES` /
  `parse_action` in `families.py` stay for the other devices.
- `device_video/semantic/action_space.py`: `device_action_space(graph, logic)` prints the device's own set when
  `config/families/<device>.yaml` exists, else the generic `COMMANDS`. The coffee listing is the coffee set only, with the same
  REFERENCES block (keys, dials, parts, places, objects, containers with contents) as today.
- New motion primitives in `motion.py::_Compiler` (each reuses `move_hand`, `_attach_prop`, `_follow_props`; ≤ 60 lines):
  `stroke` (n back-and-forth passes along a segment at an anchor: wipe, brush), `stir` (small circles inside a container:
  distribute), `press_down` (vertical push with a hold; depth from the pressure word: tamp), `twist` (a held object rotated about
  the vertical axis at an anchor: lock / unlock the portafilter, the filter cartridge, the hopper and burr collars), `swirl`
  (circular translation of a held container), `tap` (two short vertical taps of a held container on the counter or the knock
  box bar), `pour_slow` (the existing `pour` with a 45° tilt and a hold of `mL / 20` s: latte-art pouring). Every primitive takes
  its subject anchor so the effect camera (Part C) can frame it.

### The set (34 coffee-specific families + 7 generic)

| # | family | model-facing form(s) | argument(s) | precondition → state effect | motion |
|---|---|---|---|---|---|
| 1 | power | turn the machine on / off | — | — → `power`; display / lights | press POWER |
| 2 | program_shot | program the 1 CUP / 2 CUP shot to ⟨mL⟩ | 20–90 mL | power on → `programmed_ml[key]` | PROGRAM, key, wait mL/2 s, key |
| 3 | select_filter | select the single / double wall filter | — | power on → `filter` (light) | press FILTER SIZE until lit |
| 4 | preheat | preheat the cup / glass | container | empty → `warm`; +60 mL hot water then emptied into the sink | move under outlet, dial hot water 4 s, off, empty |
| 5 | fill_hopper | fill the hopper (with ⟨g⟩ of beans) | 0–250 g (default: to full) | bean bag holds ≥ g → hopper beans + g (bean level) | open lid if closed, pour from the bag, close |
| 6 | set_grind_size | set the grind size to ⟨1–16 / fine / medium / coarse⟩ | size | — → dial angle, `grind_size` | turn the grind size dial |
| 7 | set_dose | set the dose to ⟨8–22 g⟩ | g | — → dial angle, `dose_g` | turn the grind amount dial |
| 8 | grind | grind (⟨g⟩) into the portafilter / the dosing cup | g (default: the dial) | hopper ≥ g, lid closed, basket empty → grounds + g (heap height) | place in the cradle, wait g / 2 s, take out |
| 9 | dose | dose the portafilter from the dosing cup | — | dosing cup holds grounds → transfer | pour (existing) |
| 10 | distribute | distribute the grounds (with the WDT tool) | — | grounds in the basket, not tamped → `distributed` (heap flattens) | stir with the tool, put it back |
| 11 | tamp | tamp the grounds lightly / firmly / with ⟨N⟩ kg | pressure (light 5, firm 15, N kg) | grounds in the basket → `tamped`, puck height 22 → 18 mm by pressure | press_down with the tamper |
| 12 | — | (trim with the razor dropped: Breville-specific, needs a prop no other family uses) | | | |
| 13 | lock / unlock | lock the portafilter into the group head; remove the portafilter | — | held empty hand; basket not spent for lock → `locked` (handle angle 0 → 45°) | place + twist / twist + pick + place home |
| 14 | purge_group | purge the group head for ⟨s⟩ | 1–10 s | power on, no portafilter or empty one → tray + 15 mL/s, `group_dirty` false | press 1 CUP, wait, press |
| 15 | brew | pull a single / double / ristretto / lungo shot; brew ⟨mL⟩ of espresso; brew for ⟨s⟩ | shot word, mL (15–90), s | locked, tamped, cup under → cup espresso + flow × t (fill, crema cap), gauge needle, `last_shot` | press key, wait, stop at the target |
| 16 | stop | stop the shot | — | shot running → stopped | press the running key |
| 17 | weigh / tare | weigh the portafilter / the cup; tare the scale | object | scale free → reading (per frame) / zero | move onto the scale, look; press TARE |
| 18 | knock_out | knock out the puck | — | spent puck in the basket → puck in the knock box (count) | move onto the box, two taps, back |
| 19 | pour | pour ⟨mL / g / scoops⟩ of ⟨substance⟩ from ⟨container⟩ into ⟨container⟩ | continuous | as today; fill rises during the hold | pour (existing, continuous fill) |
| 20 | steam | steam the milk for ⟨s⟩ / until velvety / until thick foam / to ⟨°C⟩ | 2–20 s (velvety 8, thick 14; °C → s at 5 °C/s from 4 °C) | ≥ 100 mL milk in the jug, wand out → foam height ∝ s (saturating at 20 s), `milk_temp_c`, `wand_dirty` | wand out if needed, jug under, dial steam, wait, off |
| 21 | purge_wand | purge the steam wand (for ⟨s⟩) | 1–5 s | nothing under the wand → tray + 10 mL/s, wand inside clean | dial steam, wait, off |
| 22 | wipe | wipe the steam wand / the drip tray / the machine / the counter (with the cloth) | target | cloth in reach → `wand_dirty` false (milk film hidden), `wiped` | pick the cloth, stroke ×3, put back |
| 23 | swirl | swirl the jug | — | foamed milk → `swirled` (bubbles hidden, cap smooth) | swirl ×2 |
| 24 | tap | tap the jug on the counter | — | foamed → bubbles hidden | tap ×2 |
| 25 | pour_milk | pour ⟨mL⟩ of milk slowly into the cup; pour the milk for latte art | mL | foamed milk, shot with crema in the cup → cup milk + mL (fill), rosetta decal when ≥ 80 mL | pour_slow |
| 26 | hot_water | dispense ⟨mL⟩ of hot water into the cup / glass | 20–300 mL | power on, container under the outlet → + mL at 15 mL/s (fill), tank − mL | move under outlet, dial hot water, wait mL/15 s, off |
| 27 | refill_tank | refill the water tank; fill the water tank with ⟨mL⟩ | mL (default: to full) | pitcher holds ≥ mL → tank + mL (level through the translucent tank) | slide out, pour from the pitcher, slide in |
| 28 | replace_filter | replace the water filter | — | tank out → `filter_age` 0; old cartridge in the sink | tank out, twist old out → sink, twist new in, tank in |
| 29 | empty | empty the drip tray / the knock box / the water tank / the jug / the cup into the sink | container | holds something → contents 0 (level falls) | slide out or pick, pour into the sink, back |
| 30 | rinse | rinse the portafilter / the jug / the cup / the dosing cup under the hot water outlet | container | — → `dirty` false; + 50 mL water then emptied | move under outlet, dial hot water 3 s, off, empty into the sink |
| 31 | backflush | backflush the group head ⟨N⟩ times | 1–10 | blind basket in the portafilter, locked → tray + 30 mL per cycle, `group_dirty` false | insert disc, lock, hold 1 CUP 10 s × N, unlock, remove disc |
| 32 | clean_cycle | run the cleaning cycle | — | blind basket + tablet in, locked, CLEAN light on → light off, tray + 150 mL | insert disc + tablet, lock, hold 1 CUP + 2 CUP + POWER 3 s, wait 25 s |
| 33 | descale | descale the machine | — | tank out, descaler + water in, tank in → DESCALE light off, tray + 300 mL | tank out, pour descaler then water, tank in, hold 2 CUP + POWER 5 s, wait 25 s |
| 34 | clean_grinder | clean the grinder | — | hopper empty → hopper and upper burr off, brushed, back; `grinder_clean` | twist hopper off, lift burr, stroke with the brush, replace both |
| 35 | empty_hopper | empty the hopper into the bean bag | — | hopper holds beans → beans back in the bag (level 0) | twist hopper off, pour into the bag, twist on |
| — | open / close | open ⟨part⟩ (to ⟨fraction / degrees / cm⟩); close ⟨part⟩ | hopper lid 0–63°, wand 0–57°, tray 0–12 cm, tank 0–10 cm | as today, plus angle / distance arguments | pull / push / rotate (existing) |
| — | press, turn, set, move, wait, look_at | as today | as today | as today | existing |

Shot words: single = 30 mL, double = 60 mL, ristretto = 20 mL, lungo = 90 mL; flow from the grind size as today
(`CoffeeMachineLogic.flow_mls`); the shot stops itself at the target volume, `stop` ends it early. All numbers above are the
defaults for the plan; the builder may tune durations, never remove an argument.

### New state (device logic)

`CoffeeMachineLogic` gains: `power`, `filter` (single / double), `programmed_ml {1 cup, 2 cup}`, `group_dirty`, `wand_dirty`,
`tray_ml`, `knock_box_pucks`, `tank_ml` (continuous), `filter_age`, `clean_light`, `descale_light`, `grinder_clean`,
`hopper_on`, `burr_on`, `locked` (portafilter), `tamped_kpa`, `distributed`, `milk_temp_c`, `foam_ml`, `cup_warm`, `shot
{target_ml, elapsed_s, ml, gauge_bar}`. Every field is in the scene graph (`graph_attrs`) so sub-goals can test it. The CLEAN /
DESCALE lights come on after 20 shots / 60 shots of the counter (set from the program's start state so a task can start with the
light on).

## Part B — continuous effects

- **One fill mesh per container, scaled per frame.** `build_props.py` replaces the stacked `fx_<pid>_fill_k` columns by one
  `fx_<pid>_fill` column of full height with its origin at the container bottom; caps (`fx_cup_crema`, `fx_jug_foam`,
  `fx_cup_milk`, a new `fx_cup_rosetta` decal, `fx_jug_bubbles`) sit on top of the fill. The water tank and the hopper become
  translucent so their levels are visible; the drip tray gets a water fill visible when slid out.
- **Level events.** The executor emits `{"type": "level", "id": "fx_jug_fill", "t0", "t1", "v0", "v1", "capacity"}` for every
  continuous change (pour hold, brew, hot water, steam foam, grinding heap, tamping puck height, emptying, refilling); linear
  between `t0` and `t1`. `fx.py::level_keys(events, fps) → {object: [(frame, scale_z, z_offset)]}` (pure Python, tested);
  `bake_run.py` keyframes the fill's Z scale (and the cap's Z location) from it, beside the existing hide / show keys.
- **Streams.** The existing stream meshes stay; their shown interval equals the level event's interval, so the stream lasts
  `mL / POUR_RATE` and the fill rises at the same rate.
- **Angles and distances.** `open ⟨part⟩ to 30°` / `to 6 cm` are parsed (`quantities.py`: `parse_angle`, `parse_length`) and
  mapped to the part's joint exactly as fractions are today.
- **Readouts.** The scale display is redrawn per frame during a level event on something standing on it (display keyframes at
  10 Hz); the pressure gauge needle is a joint driven by `shot.gauge_bar` per frame during a brew; dial angles are continuous
  already.
- **Difference test.** `tools/effect_diff.py A B --view effect --bbox subject`: the mean absolute pixel difference between the
  end frames of two clips inside the subject's projected box (from the check-frame report) must be ≥ 8/255; run on every
  neighbouring pair of each sweep set.

## Part C — the effect close-up camera

- The coffee scene's third camera is no longer the hand-following close-up. It is an **effect close-up** that frames the
  **subject of the current step**: every expanded step carries `subject` (the anchor of the container being filled, the
  control being turned, the part being opened, the tool's target). `config/scenes/coffee_machine.yaml: cameras.detail` becomes
  `{mode: subject, poses: {<anchor or kind>: {offset_m, look_offset_m, lens_mm}}}`: per subject kind a default (containers:
  0.45 m away, 40° above the rim; dials and keys: front, 0.35 m; tray / tank: front-left, low; the wand: front-right) and per
  anchor an override. *(As built, plan 1: the x offset is on the acting hand's own side — +x right, −x left — and an avoid box flips
  it or pushes it out of the person; measured on check frames, see the plan-1 ledger ruling.)* The pose is mirrored to the side **opposite the acting hand** (left hand → camera on the right) so the
  forearm never sits between the lens and the subject.
- The bake writes a camera track (`camera_detail.npz`: position and look-at per frame; 0.5 s min-jerk blend at step
  boundaries, held during a step); `render_run.py` plays it as it plays the follow camera today. External and first-person
  cameras unchanged. Page view names on the coffee pages: external / first-person / effect close-up.
- **Visibility test.** `tools/check_frames.py` gains `--visibility <fx object>`: the MIG check frame is rendered twice with
  an object index pass, once as is and once with the human and any hand-held tool hidden; visibility = effect-mesh pixels in
  the first ÷ effect-mesh pixels in the second. So the container's own wall, the device and the cradle never count against
  the camera (they are in both renders); only the body and the tool do. The frame is taken **after the hand or tool has
  lifted off** (the end of the step's retreat): the tamp is judged with the tamper lifted, the grind with the portafilter out
  of the cradle, a pour with the source back in place. Acceptance: ≥ 50 % at the end of every continuous step of the 12 tasks
  and 24 sweep clips. A failure is fixed by moving that subject's pose in the scene config, never by editing the motion.
- **Which vessel.** The ceramic cup is opaque: only its free surface and crema cap can ever be seen, from above. Every drink
  that is **rendered** is made in the transparent **glass cup** (or the existing glass for iced drinks) so the fill column is
  visible from the side; the ceramic cup stays in the scene for CPU-only tasks and as an alternative target.

## Part D — the task corpus and CPU verification

- `config/programs/coffee_<task>.yaml`, 40 tasks with sub-goals (scene-graph conditions, as the existing programs), in three
  tiers. **Drinks (14):** espresso single, espresso double, ristretto, lungo, americano, long black, iced americano, latte,
  cappuccino, flat white, cortado, macchiato, iced latte, hot water for tea. **Preparation (8):** fill the hopper, grind at the
  dial dose, grind 15 g into the dosing cup and dose, weigh and tare, distribute and tamp firmly, program the 2 CUP shot to
  45 mL, select the double-wall filter and brew, preheat two cups. **Maintenance (18):** purge the group head, purge and wipe
  the wand, knock out and rinse the portafilter, empty the drip tray, empty the knock box, refill the tank, replace the water
  filter, backflush five times, cleaning cycle, descale, clean the grinder, empty the hopper, wipe the machine, rinse the jug,
  rinse the cup, start-of-day routine (power, purge, preheat), end-of-day routine (purge, wipe, knock out, rinse, empty, refill),
  weekly routine (backflush, empty, wipe, refill).
- The nine existing coffee programs are **retired**: their goals are covered by corpus tasks with the same names (espresso,
  latte, iced americano, bean-to-cup, cleanup, setup, program, steam milk, coverage). Their run folders stay under `outputs/`,
  their clips leave the page.
- `python -m device_video semantic progress --all --scene coffee_machine` must report 40/40 accepted, every sub-goal satisfied.
  `results/human_device_simulation/tables/coffee_task_coverage.md`: per task — sentences, families used, accepted, sub-goals,
  rendered (yes / CPU only), run length.
- **Every family in at least one task.** stop (program the 2 CUP shot, stopped early), tap and swirl (latte, cappuccino),
  weigh / tare (espresso double: the dose weighed), select_filter (the double-wall task), power (start-of-day) are folded into
  the tasks above; the coverage table shows the family × task matrix.
- **Rendered (12):** espresso double, ristretto, americano, iced americano, latte (with the latte-art pour), cappuccino, flat
  white, bean-to-cup (fill the hopper, grind, distribute, tamp, lock, brew), end-of-day routine, backflush, descale, clean the
  grinder — the drinks in the glass cup (see Part C).
- **Sweep sets (`config/sweeps.yaml`, view effect close-up):** six new sets of three — pour milk into the jug 30 / 50 /
  100 mL; dispense hot water into the glass 50 / 100 / 200 mL; steam the milk 4 / 8 / 12 s; grind 10 / 14 / 18 g into the
  portafilter; swing out the steam wand to 20° / 40° / 55°; tamp lightly / firmly / with 20 kg — plus the two existing coffee sets
  (grind dose 8 / 15 / 22 g, pour 50 / 150 / 300 mL) **re-baked and re-rendered on the rebuilt scene** so the tab does not mix
  two versions of the station: 24 sweep clips. The seven sets on the other devices are untouched.

## Part E — assets

- **New props** (`build_props.py`, `config/props.yaml`, grips in `config/grips.yaml`), each used by at least one family:
  cloth (folded, 12 × 12 cm; `palm_wrap` grip; wipe), blind basket (cleaning disc) and a tub of cleaning tablets (`pinch`;
  backflush, clean_cycle), descaler bottle (`handle_wrap`; descale), WDT tool (`pinch`; distribute), water filter cartridge ×2
  old / new (`pinch_side`; replace_filter), grinder brush (`bar_grip`; clean_grinder), a second cup: a tall **glass** cup,
  transparent (brew, hot_water, pour_milk), and a **sink basin** (the place "the sink": what is poured into it disappears; no
  plumbing). No spoon, no razor, no spare baskets: nothing in the set uses them.
- **Sink placement.** The stance is fixed and the usable reach is ≈ 0.49 m from the left shoulder; the left-side props already
  sit near that limit. The sink goes at x ≈ −0.40 m (within reach) and the ice bucket, scoop, bean bag and knock box are
  re-spaced around it; every coffee run is re-baked anyway, so no recorded run is invalidated by the shuffle. The stance and
  the external framing do not move.
- **Device changes** (`blender/build_coffee_machine.py` geometry, `device_video/coffee_machine.py` yaml): the water tank is
  already translucent (transmission 0.6) and the hopper clear plastic; the pressure gauge needle driven per frame; a milk-film
  mesh on the wand (`fx_wand_milk`); CLEAN / DESCALE lights on the panel; the group head drips into the tray (stream) while
  purging. **Hopper, hopper lid and upper burr become props, not parts** (ruling after the code survey, 2026-10-19: a device
  part stays attached to the device and can never be set down on the counter, while removing the hopper and the burr is what
  "clean the grinder" and "empty the hopper" are): the hopper (clear body with its bean fill) seats on the grinder with a
  twist (`pick_place` with `twist_rad`, as the portafilter locks today), its lid is a lift-off lid (a prop whose home is on the
  hopper), the burr sits in the grinder throat under the hopper and is reachable only when the hopper is off. `fill_hopper`
  lifts the lid, pours, sets the lid back; the generic `open` / `close` keep the steam wand, drip tray and water tank. The
  continuous-angle sweep therefore uses the steam wand (20° / 40° / 55°) instead of the lid.
- Existing props stay (portafilter, tamper, dosing cup, cup, glass, jug, milk carton, water pitcher, ice bucket, scoop, bean bag,
  knock box).

## Part F — pages and publishing

- Coffee page: task blocks (existing generator) for the 12 rendered tasks with their sub-goal strips; a table of the 40 tasks
  (sentence count, ✓ accepted, ✓ sub-goals, rendered / CPU) generated from the coverage table; views external / first-person /
  effect close-up.
- Sweeps tab: the six continuous sets, each with the difference measure under the row (mean abs diff between neighbours).
- Action space tab: the coffee machine shows its own family list (the generated `coffee_machine.md`) and a **family × task
  coverage matrix** (which of the 40 tasks used each family; rendered or CPU) in place of the coverage run and its three
  videos: no new coverage run is recorded (`space_coffee_machine` is retired with the other coffee runs, its clips leave the
  page; `space_page._space_of` accepts a device that has its own set). Other devices keep their coverage runs unchanged.
- Panel manifest: summary appended, stats (videos, runs, sentences, families) recomputed. `tools/publish_site.sh` as today.

## Steps and estimates (agent working time; queue and render wall time apart)

| # | step | deliverable | estimate |
|---|---|---|---|
| 1 | corpus and gap audit | 40 programs written against the current space; the list of steps that cannot be expressed | 1–2 h |
| 2 | family set | `config/families/coffee_machine.yaml`, `coffee_families.py`, parser, 7 motion primitives, tests | 12–16 h |
| 3 | state machine | new fields, lights, shot by volume, foam / temperature, dirt flags, scene-graph attrs | 4–6 h |
| 4 | assets | 11 props + sink, device parts (translucent tank / hopper, burr, gauge, lights, milk film), grips | 4–6 h |
| 5 | continuous effects + camera | level events, `level_keys`, bake keys, angle / length parsing, subject camera track, visibility and difference tools, MIG check frames | 6–8 h |
| 6 | CPU verification | 40/40 programs with sub-goals pass; coverage table | 4–6 h |
| 7 | bake + check frames | 12 tasks + 18 sweep clips on MIG; visibility ≥ 50 % everywhere | 1–2 h |
| 8 | render + encode | 3 views: ≈ 153 k frames, ≈ 150 H200-hours ≈ $140 (user: option A); 6–10 h wall | 1 h of attention |
| 9 | pages + publish | history squash of the page repo (user: option A), coffee page, sweeps sets, action-space listing, panel, live checks | 3–4 h |

Total ≈ 36–50 h of working time; about four to five working days with the render in between. Step 2 is the risk: every
new primitive has to read as the real gesture in the clip.

## Verification (acceptance)

1. `pytest tests -q` green; one accept and one refuse test per family; unit tests for `build_parser`, `level_keys`, the camera
   track, the coverage table.
2. 40/40 corpus programs accepted, all sub-goals satisfied on the CPU.
3. Visibility ≥ 50 % of the effect mesh in the effect close-up at the end of every continuous step (12 tasks + 24 clips),
   measured as defined in Part C (with ÷ without the body and the held tool, after lift-off).
4. Every neighbouring pair in each sweep set: end-frame difference ≥ 8/255 inside the subject box, in the effect view.
5. Live page checks as for the sweeps tab (counts, Playwright at 1280 / 420 px, view switch, play all, no console errors).

## Decisions made in this design (the user can overturn any of them)

- The coffee set **includes the 7 generic families as its own entries** (open / close with angles, press, turn, set, move,
  wait, look at); the other devices keep the generic set untouched.
- **Three views stay; the coffee scene's third view becomes the effect close-up** (subject framing) instead of the hand
  close-up. Other scenes keep the hand close-up.
- A **sink basin** prop is the place for emptying and rinsing.
- The coffee scene is **rebuilt in place** (same scene id); the nine old coffee programs are retired and their clips leave the
  page, replaced by the corpus tasks.
- Steam texture is a function of time (velvety 8 s, thick 14 s; °C derived at 5 °C/s from 4 °C); tamp pressure words map to
  puck height; latte art is a decal that appears when ≥ 80 mL of foamed milk is poured slowly on a shot with crema.
- Shot words: single 30, double 60, ristretto 20, lungo 90 mL; the shot stops itself at the target.
- The CLEAN / DESCALE lights are set from the program's start state (shot counter), not from real usage history.
- No sugar / syrups; no bimanual actions; nothing carried across commands.
- After the builder check (2026-10-19): `trim` and the razor dropped; no spoon and no spare baskets (nothing uses them);
  every family must appear in a corpus task; visibility is measured with ÷ without the body and the tool, after lift-off;
  rendered drinks use the transparent glass cup; no new coverage run (family list + coverage matrix instead); the two old
  coffee sweep sets are re-baked and re-rendered on the rebuilt scene; the sink sits within reach at x ≈ −0.40 m and the
  left-side props are re-spaced.

## Decided by the user (2026-10-19)

1. **Render budget: option A.** All 12 tasks and 24 sweep clips are rendered in three views (external, first-person, effect
   close-up): ≈ 153 k frames ≈ 150 H200-hours ≈ $140 at $0.90/h. The arrays are submitted only after every check frame passes
   the visibility test, so nothing is rendered twice.
2. **Page repository history: option A, squash.** Before the publish of step 9, `page/human_device_simulation` is rewritten
   to a single commit on an orphan branch holding the current site (`git checkout --orphan`, commit, `git branch -M main`,
   `git push --force origin main`), the clone's objects pruned (`git reflog expire --expire=now --all && git gc --prune=now`),
   and the live site verified unchanged before the new build is committed on top. The old clips' history is lost on purpose;
   the published site never changes by this step. `tools/publish_site.sh` is not changed; the squash is a one-off step with its
   own helper (`tools/squash_page_history.sh`) and a before / after size line in the result log.

## Left to the builder

Exact regexes and synonyms per template; prop dimensions and colours; the per-subject camera poses (within the rule: subject in
the central third, lens on the free side, 40° above a rim); durations and depths of the new primitives; render chunking and
job sizes; test names; the order of the 40 programs; wording of refusal reasons.
