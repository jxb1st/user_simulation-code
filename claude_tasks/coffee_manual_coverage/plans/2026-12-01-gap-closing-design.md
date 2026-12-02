# Closing the coverage gaps of the coffee station — design (2026-12-01)

## Intent

The audit (`results/coffee_manual_coverage/tables/coverage.md`) measured the coffee-station simulation of
`human_device_simulation` against one real machine, the Breville Barista Express: 318 physical steps in 21 videos and 48 manual
tasks. Before any change, 79 % of the steps in scope and 74 % of the tasks are covered (or covered by a different mechanism).
The user's goal (2026-12-01): **the simulated videos must cover every task and action of the real videos**; new actions and
assets may be added to the simulator to get there. This design says, gap by gap, what the simulator gets and how the real step
is then said in our sentences. The criterion of the minimal-actions design still binds: a new family is one verb, one target, at
most one quantity, one effect on the scene graph; everything else is a prop, an anchor, a device state or a procedure.

## Goals

- G1 Every gap of the audit except the declared non-goals is closed: after the change, re-running `coverage/report.py` on the
  updated `mapping.yaml` gives ≥ 95 % of the real steps covered or mechanism, and no manual task in scope at `gap`.
- G2 The 40 existing coffee programs still run on the CPU (40/40, 81/81 sub-goals) — old sentences keep their meaning.
- G3 Each new action has a clip spec (`config/primitive_clips.yaml`) and a test; each new prop a grasp probed by the executor.
- G4 Each real video becomes a program of our sentences (`experiments/coffee_manual_coverage/config/programs/<id>.yaml`,
  loaded by the device sim's program loader), run on the CPU step by step against the video's step list, so the side-by-side
  page can align them step for step.

## Non-goals

- Repairs (advanced grinder disassembly with socket, nut, washers and grind fan; the shower screen seal with the Allen key;
  unplugging the cord).
- A scale that moves under the group head, and its timer (ours is built into the counter).
- The sleep timer's dynamics (1 h idle) and the 8-second steam pause window; sounds (beeps become a note in the feedback and a
  caption in the video).
- Pixel likeness to the real machine.

## The gaps and what the simulator gets

| gap | real steps | what is added | how the real step is said |
|---|---|---|---|
| baskets | 7 | four basket props (`basket_single_1`, `basket_single_2`, `basket_dual_1`, `basket_dual_2`; one lathe with depth and a wall ring); an anchor `basket_seat` on the portafilter (like `tamp_on_basket`); the portafilter starts with `basket_single_2` seated, the others in the storage tray; logic: `basket` = the seated prop or none — no grind, tamp or shot without one, a dual-wall basket makes the run `regulated` (ideal pressure whatever the grind), the FILTER SIZE key stays the machine's own setting | `move the 1 cup basket into the portafilter` · `move the basket into the storage tray` (pry out) |
| razor | 5 | prop `razor` (disc with shoulders and a blade); primitive `trim the dose( with the Razor)?`: grounds tamped in the basket at the portafilter's home → the grounds are cut to the basket's nominal dose (1 cup 10 g, 2 cup 18 g), the excess into the knock box's row, flag `trimmed`; motion = the Razor onto the basket, two back-and-forth turns over the knock box | `trim the dose with the Razor` |
| funnel | 5 | prop `dosing_funnel`; anchor `funnel_seat` on the portafilter rim; with the funnel on, the basket takes up to 30 g without spilling and tamping is refused ("take the dosing funnel off first") | `move the dosing funnel onto the portafilter` · `move the dosing funnel back where it was` |
| wash | 11 | prop `cleaning_brush` (bristle brush at the sink), a tap on the sink prop with anchor `tap_under`, a `bowl` of water (exists); primitives `wash <obj>( in the sink)?` (the object carried to the basin, three brush strokes, `clean` set, loose grounds and milk film gone), `rinse <obj> under the tap` (the tap runs while the object is held under it, 3 s, `clean` set), `soak <obj> in <container>( for <dur>)?` (the object set into a container holding water, `soaking` with its start clock; it is clean once lifted after the asked time — the tablet solution counts as water with `tablet` in the row). Long waits (5 min, 20 min) are **time skips**: `wait 5 minutes` advances the clock; the bake keeps one frame per tick for the first 10 s and then one held frame with a caption "5 minutes later", so the record is faithful and the video short | `wash the drip tray in the sink` · `scrub the basket with the brush` (alias of wash) · `rinse the portafilter under the tap` · `soak the new filter cartridge in the bowl for 5 minutes` |
| filter_holder | 8 | prop `filter_holder` (a cup with a date dial) seated on `tank_filter_seat`; the cartridges seat in the holder (`holder_seat`), the holder in the tank; the holder's dial is a prop control handled by the coffee expander (`turn the date dial to <month>` / `set the date dial 2 months ahead`), state `filter_date` | `slide out the water tank` · `move the filter holder onto the counter` · `move the old filter cartridge into the sink` · `soak the new filter cartridge in the bowl for 5 minutes` · `rinse the new filter cartridge under the tap` · `move the new filter cartridge into the filter holder` (the twist = the snap) · `set the date dial 2 months ahead` · `move the filter holder into the water tank` · `slide in the water tank` |
| storage_tray | 6 | a device part `storage_tray` behind the drip tray (slides out 10 cm once the drip tray is out; refused otherwise), with home anchors for the three spare baskets, the Razor, the funnel, the cleaning tool and the cleaning disc's spare place | `slide out the drip tray` · `slide out the storage tray` · `move the Razor onto the counter` · `slide in the storage tray` |
| key_combos | 6 | primitive `press <key> and <key>( and <key>)? together( for <dur>)?` (two fingers, or both hands); logic table: 1 CUP + 2 CUP + POWER held 10 s with the power off → the cleaning cycle; 2 CUP + POWER → descale mode (then 1 CUP / the dial run the three components, as one cycle in ours); PROGRAM + POWER with the power off → temperature mode for 5 s, in which one key sets `temp_offset_f` ∈ {−4, −2, 0, +2, +4} (two beeps noted); PROGRAM held 3 s → defaults restored (three beeps); the old single-key holds stay as **our** shortcut only for the backflush | `press the 1 CUP and 2 CUP and POWER keys together for 10 seconds` · `press the PROGRAM and POWER keys together` · `press the 1 CUP key` |
| lights | 3 | device states: `heating` after POWER on (HEAT_S 30 s: the POWER LED blinks — a state effect `fx_led_power_blink`; panel keys say "the machine is heating"), the STEAM/HOT WATER LED (`fx_led_steam_on`, blinking STEAM_HEAT_S 6 s after the dial turns, solid when ready; steam and hot water flow only once ready); conditions `wait until the machine is ready`, `wait until the STEAM light stops flashing`; `read the lights` reports them; beeps as feedback notes | `turn the machine on` · `wait until the machine is ready` · `turn the steam dial to steam` · `wait until the STEAM light stops flashing` |
| empty_me | — | a device part `tray_float` ("Empty Me!") that rises when the tray holds ≥ 150 mL; readable (`read the drip tray` → "Empty Me! showing") | `read the drip tray` · `empty the drip tray into the sink` |
| wand_tip | 4 | props `wand_tip` (seated on the wand's end, `wand_tip_seat`) and `cleaning_tool` (spanner + pin, in the storage tray); primitives `unscrew the steam wand tip( with the cleaning tool)?` (tip off into the hand → set down), `screw the steam wand tip on`, `clear the steam wand tip with the pin`; state `wand_blocked` (settable at start; a blocked wand steams at a quarter rate) | `unscrew the steam wand tip with the cleaning tool` · `soak the steam wand tip in the bowl for 5 minutes` · `clear the steam wand tip with the pin` · `screw the steam wand tip on` |
| surfaces | 4 | wipe targets extended: the portafilter (its rim), the group head, the inside of a basket (dries it); `tap <container> on the counter` and `swirl <container>` for the cups and glasses; prop `spoon` and primitive `stir <container>( with the spoon)?` (mixes the contents; a mixed drink) | `wipe the portafilter` · `tap the glass on the counter` · `stir the glass with the spoon` |
| grinder_empty | 2 | a ledger row `burr_well` (≈ 4 g of grounds left after every grind); `grind` is allowed with the hopper empty while the well holds grounds ("run the grinder until empty" grinds the well out into the basket); `turn the upper burr to <1–6>` (the numbered inner adjustment, shifting the grind-size range by one step per number) | `run the grinder` · `turn the upper burr to 5` |
| tank_lid | 1 | the water tank gets a lid part (`tank_lid`, hinged; `open the water tank lid`); with it open the tank fills in place (`tank_fill` reachable without sliding the tank out) | `open the water tank lid` · `pour 500 mL of water from the water pitcher into the water tank` · `close the water tank lid` |
| jug_height | (mechanism) | `lower the jug` / `raise the jug` while steaming: the tip at the surface (default on insertion, as the manual says) stretches — foam accrues as now; raised = tip deep, foam stops, the milk only heats; the texture words keep their foam thresholds, so old programs are unchanged | `lower the jug` · `raise the jug` |

Mechanism differences that remain (said on the page): the hopper and the upper burr seat with a twist (no locking knob, no
wire handle); descaling runs as one cycle; a held 1 CUP / 2 CUP key runs for the hold (no pre-infusion while held); the
descaler is a liquid, not a sachet.

## Approach

Everything is an extension of `human_device_simulation`'s coffee station — props (`blender/build_props.py`, `config/props.yaml`,
`config/scenes/coffee_machine.yaml`), device parts and anchors (`blender/build_coffee_machine.py`, `config/devices/coffee_machine.yaml`),
families and aliases (`config/families/coffee_machine.yaml`), the expander (`device_video/semantic/coffee_families.py`), the
logic (`device_video/semantic/device_logic.py` CoffeeMachineLogic), clips (`config/primitive_clips.yaml`), tests. The props and
device meshes are rebuilt with Blender in one debug-QoS MIG job per batch (`submit_jobs/human_device_simulation_bake.slurm`
preflight path), then the CPU sessions (`Session("coffee_machine")`) see them.

Six batches, each ending with the whole test suite green and the 40 programs re-checked on the CPU:

1. the espresso cluster: storage tray, baskets, Razor, funnel (23 real steps);
2. washing: brush, tap, wash / rinse under the tap / soak, time skips (11 steps; feeds 3 and 5);
3. the water filter holder and its date dial (8 steps);
4. the machine's interface: key combinations, temperature mode, heating and the STEAM light, Empty Me!, beeps (9 steps);
5. the steam wand tip and the cleaning tool (4 steps);
6. the small ones: wipe targets, tap / swirl / stir, burr well and upper burr, tank lid, lower / raise the jug (≈ 8 steps).

Then the mapping is re-done against the new action space, the videos are written as programs, baked, rendered (one MIG job per
program for the bake, H200 for the render), and the page gains the side-by-side section.

## Open points decided by me

- Four baskets, not two: the manual and the videos distinguish wall type and size, and the dual-wall basket changes the shot's
  pressure behaviour, which a user model should be able to get wrong.
- Time skips in the bake rather than real 20-minute waits: a faithful clock, a short video; the record says `skipped: 1200 s`.
- The real cleaning-cycle and descale key combinations replace our single-key holds for those two cycles (the single-key hold
  for the backflush stays): the point of the experiment is the real interface.
