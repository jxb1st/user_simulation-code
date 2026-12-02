# Minimal actions: the coffee machine's family set re-cut into primitives, aliases and procedures — design (2026-10-21)

## Intent

The coffee machine's 45-family set (design 2026-10-19, plans 2 and 3) covers the device but is not diverse: 6 families
carry the whole 40-task corpus, 27 of 45 appear in ≤ 2 tasks, 5 generic ones in none, and 232 corpus sentences contain only
86 distinct ones. The cause is granularity: `descale the machine`, `preheat the cup`, `backflush … 5 times` are whole
procedures compressed into one sentence, so the steps a long task would recombine (take the tank out, put the blind basket
in, brush the burrs, wait for the shot while steaming) do not exist as actions.

User decision (2026-10-21): **the action families must be the smallest actions that cannot be decomposed further, so that
long tasks can be composed from them in many ways.** Rendering of long tasks is explicitly deferred; this round builds and
verifies the action space on the CPU only.

## The criterion for "minimal"

A family is minimal when a sentence of it is **the smallest instruction one person gives another: one verb, one target
object or control, at most one quantity, and exactly one effect on the scene graph** (one object's place, one joint, one
ledger flow, one flag). Grip, lift, path, re-grip and timing stay inside the expander; they are not actions (the mentor's
rule against a discrete primitive-level action space stands). Anything whose expansion touches two targets or produces two
effects is not a family: it is either an **alias** (one surface form of one primitive) or a **procedure** (a named list of
primitive sentences that lives in the corpus, not in the action space).

Three layers, in one config file each:

| Layer | What it is | Where the user model sees it | Count |
|---|---|---|---|
| primitives | the families: parsed, grounded, checked, executed | the action-space text block and the Action space page | 17 (10 generic + 7 coffee) |
| aliases | another way to say exactly one primitive sentence, possibly with the arguments fixed or computed from the state | listed under their primitive in the text block (accepted as sentences) | 12 |
| procedures | a parametrised list of primitive sentences the corpus can include by name | not in the action space; the coffee page shows each one expanded | ≈ 20 |

**Decided by me (open question of 2026-10-21, user said "do as you said"):** procedures are corpus-only. The user model
speaks primitives (and aliases); it cannot say "descale the machine". The device logic and the expander therefore see
primitives only, which keeps their interface to one level.

## Goals

- G1 A primitive family set of 17 families in `config/families/coffee_machine.yaml`, with ≥ 3 surface templates per
  primitive, the 12 aliases and their guards, every family with accept and refuse examples; the generic parser extended where
  a primitive needs it (wait until, read, pour manners and levels, press holds up to 10 s).
- G2 The device logic is **state-driven**: every effect is caused by a primitive and the state it finds, never by a family
  arming the logic. Pressing 1 CUP runs water or espresso according to what is locked in; holding a key starts the cycle
  the state allows; the steam dial steams, purges or foams according to what stands under the wand. "Refuse only when the
  body cannot do it; when the machine can do it, it happens and the ledger records it."
- G3 A procedure library `config/procedures/coffee_machine.yaml` (≈ 20 entries) and `proc:` steps in programs, expanded to
  primitive sentences at load time with their provenance kept in the record.
- G4 The 40-task corpus rewritten in primitives and procedures (same task ids, tiers, goals, sub-goals, the same 12 marked
  `rendered: true`): 40/40 accepted and sub-goals satisfied on the CPU, plus the corpus rules of "Corpus" below.
- G5 Diversity measured, not counted: `results/human_device_simulation/tables/coffee_diversity.md` with the metrics of
  "Diversity metrics" below, and the targets there met.
- G6 The Action space page shows the three layers, the primitive × task and procedure × task matrices and the metrics; the
  coffee page's corpus table counts primitive sentences and procedures. Built and checked locally (Playwright); **not
  published**: the 12 recorded runs and the 24 sweep clips are stale against the new programs and are re-baked and
  re-rendered in a later plan.

## Non-goals

- No bake, no render, no publish, no SLURM job in this round (CPU sessions only; `tools/coffee_coverage.py` runs the 40
  programs in ≈ 15 s on the login node).
- The other four devices keep their generic families; nothing in their programs or pages changes except what the shared
  parser gains (they must still expand byte-identically: `test_other_scenes_programs_expand_byte_identically`).
- No new props, meshes, anchors or cameras. No locomotion, no holding across actions (rule 2 stays), no two-handed actions.
- No LLM paraphrase generation: the surface templates are authored in the family table; LLM grounding of references stays
  as it is.
- **Device time advances only inside wait steps**, as today (`wait_plan` chunks): a move, pour or dial turn takes motion time
  but a running shot, grinder, steam or hot-water flow does not progress during it. Interleaving (R4) is therefore logical
  (the shot progresses during the steam procedure's wait), and the visible freeze of a stream while the jug is carried is a
  render-time artefact that the later render plan addresses by letting motion steps carry device time. Sub-goal amounts that
  depend on this (tray water from purges) stay valid because of it.
- No change to the 81 sub-goals' numbers except where a procedure changes an amount by construction (then the window moves
  with it in the same task and the corpus doc says why); the diversity targets are met with different tasks, objects and
  surface forms, not by changing drink amounts.

## Anti-goals

- A family whose expansion secretly moves a second object or runs a second effect (the macro pattern coming back).
- A primitive so low that it names a grip, a joint value or an anchor id (the discrete action space the mentor rejected).
- A corpus that is the old 40 programs with each macro sentence mechanically replaced by its expansion and nothing else:
  the point is recombination (interleaving, different objects, different values, different surface forms).
- Metrics that only count ("40/45 families used"): every metric below is a distribution or a ratio.

## Constraints

- Code conventions as in the 2026-10-19 design: families in `config/families/`, programs in `config/programs/`, sweeps in
  `config/sweeps.yaml`, device logic `device_video/semantic/device_logic.py`, expansion `device_video/semantic/families.py`
  (generic) and `coffee_families.py` (coffee), parser `family_set.py`, programs `program.py`, coverage `tools/coffee_coverage.py`,
  pages `catalog.py` / `space_page.py`; tests `pytest tests -q` from the experiment folder stay green (949 today).
- A task's expansion may run up to 300 s (the test bound rises from 200 s: procedures written out add ≈ 5 s per move);
  the corpus' total run length is reported as a metric (today 3,328 s over 40 tasks) so the later render plan can budget it.
- Tillicum: nothing heavier than a pytest run or a 15 s coverage run on the login node, pinned to two cores
  (`taskset -c 0-1`, `OPENBLAS_NUM_THREADS=2`).
- The published page (683d797) stays as it is until the later render plan; `tools/publish_site.sh` is not run.
- The pinned physical numbers do not change: grind 2 g/s; dose dial 8–22 g (18 at rest); espresso flow by grind size,
  pre-infusion 5 s, 1 CUP 30 mL, 2 CUP 60 mL; program mode 2 mL/s, 20–90 mL; hot water 15 mL/s; steam: foam = 10·s mL once
  s ≥ 4, cap 120 and the jug's room, milk warms 5 °C/s from 4 °C to at most 100; wand purge 10 mL/s; water through the open
  group head 15 mL/s; cycles: backflush 1 CUP held 10 s, 30 mL per cycle; clean 1 CUP held 3 s, 25 s, 150 mL; descale 2 CUP
  held 5 s, 25 s, 300 mL, 100 mL of descaler, tank to 1000 mL; preheat 4 s of hot water = 60 mL; rinse 3 s = 45 mL; tamp
  puck height 22 − 4·kPa/15 mm, floor 15 (lightly 5, firmly 15, N kg = N kPa); milk poured slowly 20 mL/s at 45°, rosetta
  when the jug holds ≥ 80 mL of foam; the wand swings out 0.6 of its travel for steaming.

## Part A — the primitives

Ten generic families (shared with the other devices; the coffee set lists each with its coffee meaning) and seven coffee
families. Signature → precondition (refusal) → effect → expansion (the existing helper).

| # | Family | Sentence forms (≥ 3 each in the table; the main one here) | Refuses when | Effect | Expansion |
|---|---|---|---|---|---|
| 1 | `look_at` | look at <ref> | not visible | gaze | `look_at` |
| 2 | `read` **(new)** | read <ref> · check <ref> · what does <ref> say | <ref> is not readable (below) | none; the feedback states the reading | `look_at` 0.8 s + `idle` 0.6 s (fam_weigh's tail) |
| 3 | `wait` | wait <dur> · **wait until <condition>( for at most <dur>)?** (new) | the condition is false and nothing running can change it; or not true within the cap (default 60 s) → refused, world unchanged | time passes; every running process accrues (wait_plan) | idle chunks |
| 4 | `press` | press <key>( <times>)?( for <dur>)? · hold <key> for <dur> | machine off (the press happens, nothing follows); a cycle is running | the device consumes the activation (below) | `_press_entity`; hold up to **10 s** (today 5) |
| 5 | `turn` | turn <dial> to <setting> · turn <dial> by <extent> | out of the dial's domain | joint + setting (dose g, grind size, steam position) | `_turn_to` |
| 6 | `open` / `close` | open / swing out / slide out <part>( to <frac|angle|cm>)? and the closing forms | blocked part | joint (steam wand 0–57°, drip tray 0–12 cm, water tank 0–10 cm) | `_open_close` |
| 7 | `move` | move <obj> <rel> <place> · move <obj> back where it was · put / set <obj> … | occupied place, out of reach, the logic's `check_move` (e.g. the hopper with its lid on) | the object's place; the device reacts on landing (scale reading, `locked`, hopper / burr / cartridge seated) | `_move_prop`; the **twist comes from the anchor** (group head ±0.8, hopper seat ±0.5, filter seat ±0.5: one table in the coffee adapter replaces the per-family `twist_rad` arguments) |
| 8 | `pour` | pour <qty|everything|half|**up to <qty>**> of <substance> from <src> into <dst>( **slowly**)? | nothing to pour; the destination cannot take it; the source is not in hand's reach | ledger flow; "up to" fills the destination to that level; "slowly" = 20 mL/s at 45° and a rosetta when the destination holds a crema shot and the jug ≥ 80 mL foam | `_pour` |
| 9 | `add` | add <qty> of <substance> into <dst> | as today | the substance's own container is fetched, poured, set back (ice scoops, a tablet) | `fam_add` |
| 10 | `wait` is 3; `turn`/`press` cover `set` and `stop` as aliases — `set` and `go_to` leave the coffee set | | | | |
| 11 | `grind` | grind · grind <qty> · run the grinder( for <qty>)? | the cradle is empty ("set the portafilter or the dosing cup in the grinder cradle first"); hopper empty or its lid off, burr out; basket tamped or spent | **without an amount**: one push of the basket against the cradle switch (0.5 s) starts the dial's dose, which the machine grinds by itself in the following waits (hands free: the cup can be preheated meanwhile); **with an amount**: the manual push-and-hold for qty / 2 g/s seconds, the grounds accruing during the hold (the hand is busy). A basket merely set in the cradle does **not** grind (today's auto-start on the move goes: the real machine grinds on the push, not on the rest) | `grind_plan` + `_run_chunks` for the hold; the push alone arms `grinding` (the container is **not** moved) |
| 12 | `distribute` | distribute the grounds( with the WDT tool)? · stir the grounds | no grounds in the basket; tamped; the portafilter not at home | distributed (heap flattens) | `_use_tool` stir |
| 13 | `tamp` | tamp the grounds <pressure> · press the grounds down <pressure> | no grounds; the portafilter not at home | tamped, puck height by kPa | `_use_tool` press_down |
| 14 | `knock` | knock out the puck · knock the puck out · bang the portafilter on the knock box | the portafilter is not on the knock box bar ("set it on the knock box first"); no puck | puck → knock box (+1) | `_handle_prop` tap ×2 (the portafilter is **not** moved) |
| 15 | `swirl` | swirl the jug · give the jug a swirl | no milk in the jug | foam smooth (bubbles hidden) | `_handle_prop` swirl |
| 16 | `tap` | tap the jug on the counter · knock the jug on the counter | no milk | big bubbles gone | `_handle_prop` tap |
| 17 | `wipe` | wipe <surface>( with the cloth)? · brush the grinder throat( with the grinder brush)? | the wand is swung out ("swing the steam wand in first"); the burr is in for the throat | wiped / film gone / burr dust gone | `_use_tool` stroke (cloth or brush by the surface) |

Readable targets for `read`: the scale (g), the pressure gauge, the lights (power, CLEAN, DESCALE, filter single / double),
the water tank, the hopper, the drip tray, the knock box, the jug (milk, foam, °C), any cup (contents, crema, warm). The
feedback is the reading in words; `normalized` carries the numbers.

`wait until` conditions (one grammar, each mapped to a logic reading; the chunk ends exactly at the crossing when the
process is linear in time, as the shot's end is today):

| Condition | True when |
|---|---|
| <container> holds <qty>( of <substance>)? | ledger amount ≥ qty |
| the shot stops / has stopped / ends | the shot is done |
| the grinder stops · the cycle ends · the cleaning / descaling cycle ends | the armed dose is ground · the cycle ended |
| the scale reads <qty> | scale reading within 0.05 g |
| the milk is <texture> · the milk reaches <celsius> | jug foam ≥ the texture's foam (**microfoam 50, velvety 80, thick foam 120** mL; the same words set `steam_until`'s target) · milk temperature ≥ °C. A target the jug's room cannot reach (thick foam needs room for 120 mL: ≤ 230 mL of milk) is refused at once with that reason |
| the CLEAN / DESCALE light goes off | the flag |
| the <key> key has run <qty> | the recording (program mode) or the run has passed qty |

## Part B — the aliases (12)

Each is one primitive sentence under another name; the record keeps `alias: <id>` and counts the primitive.

| Alias form | Primitive sentence | Guard / computation |
|---|---|---|
| turn / switch the machine on \| off | press the POWER key | no-op with feedback "already on / off" when it is (ruling of plan 2 stands) |
| select the single \| double (wall) filter | press the FILTER SIZE key | 0 or 1 press (a two-state toggle) |
| tare the scale | press the TARE key | — |
| stop the shot | press the <running> key | refused when no shot runs |
| set the dose to <qty> | turn the grind amount dial to <qty> | — |
| set the grind size to <size> | turn the grind size dial to <size> | — |
| lock the portafilter in(to) the group head | move the portafilter into the group head | the twist is the anchor's |
| remove / unlock the portafilter | move the portafilter back where it was | refused unless locked |
| dose the portafilter from the dosing cup | pour everything from the dosing cup into the portafilter | — |
| empty <prop> into the sink | pour everything from <prop> into the sink | props only; the tray and the tank are procedures (they must be slid out) |
| swing out the steam wand (no angle) | open the steam wand to 0.6 | the steaming position |
| pour the milk for latte art | pour everything from the jug into <the cup with crema> slowly | the destination is the one cup holding a crema shot (logic.latte_art_cup); refused otherwise |

## Part C — the procedure library

`config/procedures/coffee_machine.yaml`: `id`, `params` (name → slot type), `words` (the sentence the corpus doc prints),
`steps` (primitive or alias sentences with `{param}` substitution, verbatim, no arithmetic). A program step is a sentence,
`{proc: <id>, args: {…}}` or `{proc: <id>, args: {…}, times: n}` (the repeat written out at load). `program.load_program`
expands procs to sentences before the session; each expanded sentence carries `proc: <id>` and `proc_step: k/n` into
`semantic.json` and the coverage json. Procedures do not nest.

| Procedure | Steps (primitives / aliases) |
|---|---|
| pull_shot {key} | press the {key} key · wait until the shot stops |
| brew_for {key, dur} | press the {key} key · wait {dur} · press the {key} key |
| brew_to {key, cup, qty} | press the {key} key · wait until {cup} holds {qty} of espresso · press the {key} key |
| program_shot {key, qty} | press the PROGRAM key · press the {key} key · wait until the {key} key has run {qty} · press the {key} key |
| hot_water {cup, qty} | move {cup} under the hot water outlet · turn the steam dial to hot water · wait until {cup} holds {qty} of hot water · turn the steam dial to off |
| preheat {cup} | move {cup} under the hot water outlet · turn the steam dial to hot water · wait 4 seconds · turn the steam dial to off · pour everything from {cup} into the sink · move {cup} back where it was |
| rinse {container} | the same with 3 seconds |
| rinse_portafilter | move the portafilter under the hot water outlet · turn … hot water · wait 3 seconds · turn … off · move the portafilter back where it was (the basket drains into the tray) |
| purge_group {dur} | press the 1 CUP key · wait {dur} · press the 1 CUP key |
| steam {dur} / steam_until {texture} / steam_to {celsius} | swing out the steam wand · move the jug under the steam wand · turn the steam dial to steam · wait {dur} \| wait until the milk is {texture} \| wait until the milk reaches {celsius} · turn the steam dial to off · move the jug beside the machine |
| purge_wand {dur} | turn the steam dial to steam · wait {dur} · turn the steam dial to off |
| wipe_wand | swing the steam wand in · wipe the steam wand with the cloth |
| weigh {obj} | move {obj} onto the scale · read the scale |
| knock_out | move the portafilter onto the knock box · knock out the puck · move the portafilter back where it was |
| fill_hopper {qty} | move the hopper lid onto the top deck · pour {qty} of beans from the bean bag into the hopper · move the hopper lid back where it was |
| empty_hopper | move the hopper lid onto the top deck · move the hopper onto the scale · pour everything from the hopper into the bean bag · move the hopper back where it was · move the hopper lid back where it was |
| refill_tank {qty} | slide out the water tank · pour {qty} of water from the water pitcher into the water tank · slide in the water tank |
| empty_tray / empty_tank | slide out the drip tray \| the water tank · pour everything from it into the sink · slide it in |
| replace_filter | slide out the water tank · move the filter cartridge into the sink · move the new filter cartridge onto the filter seat · slide in the water tank |
| backflush_cycle (× n) | hold the 1 CUP key for 10 seconds · wait until the cycle ends |
| blind_basket_in / blind_basket_out | move the cleaning disc into the portafilter basket · lock the portafilter into the group head / unlock the portafilter · move the cleaning disc back where it was |
| clean_cycle | blind_basket_in's steps with `add 1 tablet into the portafilter` before the lock · hold the 1 CUP key for 3 seconds · wait until the cleaning cycle ends · blind_basket_out's steps |
| descale | slide out the water tank · pour 100 mL of descaler from the descaler bottle into the water tank · pour up to 1000 mL of water from the water pitcher into the water tank · slide in the water tank · hold the 2 CUP key for 5 seconds · wait until the descaling cycle ends |
| clean_grinder | move the hopper lid onto the top deck · move the hopper onto the scale · move the burr onto the drip tray grate · brush the grinder throat with the grinder brush · move the burr back where it was · move the hopper back where it was · move the hopper lid back where it was |

The builder may merge or split entries in this table where the corpus reads better, as long as every step is a primitive or
alias sentence and every former family's behaviour is reachable.

## Part D — the device logic becomes state-driven

What changes in `CoffeeMachineLogic` (the numbers above stay):

1. **Key runs.** A 1 CUP / 2 CUP press with the power on starts a run whatever the basket holds; the same key stops it.
   A short press runs the key's programmed volume; **a held key runs for the hold (manual mode, ≤ 10 s)** and stops when it
   is released (this is how `purge the group head for 3 s` = `hold the 1 CUP key for 3 seconds` → 45 mL). What comes out
   is decided by the state the run finds (the builder-check answers, settled by me from how the real machine behaves):
   - locked portafilter with tamped, unspent grounds → **espresso** at the grind size's flow after 5 s of pre-infusion: crema,
     puck, the shot record and verdict as today;
   - locked portafilter with **untamped** grounds → espresso at the coarsest grind's flow (`flow_mls(16)`), no crema, the
     basket spent, verdict "under-extracted: the grounds were not tamped";
   - locked portafilter with a **spent puck** → water at 15 mL/s into the vessel under the group, the puck stays, note
     "only water came through the spent puck";
   - the **cleaning disc** locked in → nothing reaches the cup: the run's water is dumped into the drip tray by the solenoid
     at the run's end (the backflush's 30 mL per 10 s hold when started by the cycle hold; a short press dumps its programmed
     volume and cleans nothing);
   - **no portafilter, or an empty basket** → water at 15 mL/s into what stands under the group head, else the drip tray;
     a water run of ≥ 1 s through the open / empty group head clears `group_dirty` when it ends.
   `purge`, `begin_purge`, the `_shot_reason` refusals on a press and `check_press`'s purge / cycle cases go. A press while
   a cycle runs is still refused (nothing else can refuse a key: a dead panel takes the press and does nothing).
2. **Cycles from held keys.** A hold of ≥ the cycle's `hold_s` starts the cycle the state allows: 1 CUP with the cleaning
   disc in the locked basket → backflush (no tablet) or the cleaning cycle (a tablet in); 2 CUP with descaler in the tank →
   descale. A hold that matches no state is a press. `begin_cycle` goes; `cycle_plan` runs inside `wait_plan` as today.
3. **Steam dial.** Position `steam` with ≥ 50 mL of milk in the jug under the wand foams and warms it (as today); with
   anything else under, or nothing, it blows condensate at 10 mL/s into the tray and marks the wand's inside clean after 1 s.
   Leaving `steam` after any foaming puts the milk film on the wand (the fx on the dial-off step, from `on_knob`).
   `begin_wand_purge` / `end_wand_purge` / `on_steamed` go.
4. **Hot water** as today (what is under the outlet, else the tray). A cup is **warm** once ≥ 60 mL of hot water ran into
   it since it was last emptied; a container is **clean** once ≥ 45 mL ran into or through it (the basket drains) and it was
   emptied afterwards (the basket needs no emptying). `check_preheat`, `on_preheated`, `check_rinse`, `on_rinsed` go.
5. **Grinding.** `grind` (the push) arms the dial's dose, which accrues in the following waits; `grind <qty>` is the manual
   hold and accrues within it (Part A row 11). Setting a basket in the cradle no longer starts the grinder (`on_move` keeps
   only the "basket lifted out stops the grinder" rule); `check_move` into the cradle keeps the basket-type check, the
   hopper / lid / burr / beans reasons move to the two grind forms (`check_grind`).
6. **Moves** carry the remaining state changes they already cause (`on_move`: scale, cradle, locked, hopper and lid, burr,
   knock box via `knock`, the cartridge: `on_filter_replaced` moves to the new cartridge landing on `tank_filter_seat`).
7. **Preconditions** of the seven coffee families as in Part A; everything else happens and is recorded.
8. `wait_until(condition, cap_s)` beside `wait_plan`: chunks end at the predicted crossing (volume, grams, foam, temperature,
   cycle time are linear in t), else every 1 s; a condition nothing running can change is refused at once.
9. `read(entity)` → the reading (words + numbers).

The macro families' `fam_*` methods, `_hot_rinse`, `_hopper_off/_on`, `_blind_basket_in/_out`, `_cycle` leave
`coffee_families.py`; `_move_to`, `_set_part`, `_dial`, `_press_key`, `_run_chunks`, `_use_tool`, `_handle_prop`, `_pour_out`
stay as the primitives' expansions.

## Part E — the corpus

The 40 tasks keep their ids, tiers, goals, sub-goals and `rendered` marks (`2026-10-19-coffee-corpus.md` is superseded by
`2026-10-21-coffee-corpus-v2.md`, the same 40 rows written in primitives and procedures). Rules the corpus must satisfy
(each a test):

- R1 every primitive in ≥ 3 tasks; every alias form in ≥ 1 task; every procedure in ≥ 1 task;
- R2 every prop (25) referenced by ≥ 2 corpus sentences;
- R3 ≥ 2 distinct surface templates of every primitive used across the corpus;
- R4 ≥ 5 tasks interleave: a `wait until` that the old corpus would have spent idle is replaced by useful work (the milk is
  steamed while the shot runs; the cup is preheated while the grinder runs);
- R5 ≥ 5 tasks act on an object the old corpus never used in that family (`move` the dosing cup, `pour` into the glass,
  `read` the hopper, …);
- R6 40/40 accepted, 81+/81+ sub-goals satisfied, every task succeeds (as today).

## Diversity metrics (results/human_device_simulation/tables/coffee_diversity.md + the coverage json)

| Metric | Definition | Target |
|---|---|---|
| primitive usage entropy | H(primitive counts over all corpus sentences) / log₂ 17 | ≥ 0.75 |
| tasks per primitive | min / median / max over the 17 | min ≥ 3 |
| distinct sentences | distinct / total corpus sentences (procedures expanded) | reported, no target (procedures repeat by design) |
| slot value spread | per slot (qty g, qty mL, dur, kPa, angle, size, texture, key, place): distinct values and range | ≥ 3 distinct values per slot |
| primitive × object pairs | (primitive, grounded target) pairs exercised, with the matrix | ≥ 60 pairs |
| long tail | primitives in ≤ 2 tasks; props in ≤ 1 sentence; aliases / procedures unused | all three lists empty |
| interleaving | tasks whose wait-until is overlapped by another action | ≥ 5 |

The old numbers (6 carrying families, 29 ≤ 2, 86/232) are reported beside the new ones in `resultlog.md`.

## Part F — pages and tools (local only)

- `tools/coffee_coverage.py`: rows gain `procedures` and `n_primitives`; the matrix becomes primitives × tasks plus a
  procedures × tasks matrix; `--json` adds the metrics; `coffee_family_matrix.md` and `coffee_diversity.md` written.
- `space_page.py`: the coffee section lists primitives (slots, forms), aliases under their primitive, the procedure library
  expanded, both matrices and the metrics table; the lead counts primitives, aliases and procedures.
- `catalog.py`: the corpus table columns are task · tier · sentences · procedures · primitives · accepted · sub-goals · R/C;
  `_coverage_doc` checks the expanded sentence count.
- `config/sweeps.yaml`: the coffee sets written in primitive sentences (the steam and hot-water sets vary the `wait`
  sentence between set-up and tail sentences: `sweeps.py` gains a tail list if it lacks one); expansion verified on the CPU.
- Site build + `p3_site_check.py` locally; the stale-run messages and the publish gate failing are expected and recorded.
- Docs: `ACTION_SPACE.md` (a "three layers" section), `experiments/human_device_simulation/README.md`, the three task logs,
  `problem.md` if something bites, memory `coffee-exemplar.md`.

## What is left to the builder

- The exact regexes and slot patterns; the YAML schema details of aliases (`alias_of`, `args`, `guard`) and procedures.
- Which five tasks interleave and which objects R5 picks; the wording of the ≥ 3 templates per primitive.
- Where the anchor-twist table lives (the coffee adapter beside `hopper_seat`'s `twist_rad`, or `motion.LOCK_TWIST_RAD`).
- How `wait_until`'s crossing prediction is organised (one predictor per running process is the obvious shape).
- The order of tasks in the plan; the TDD cycle for each.

## Builder check (2026-10-21) — settled

Six questions came back; none needs the user. My calls, each marked in the body above:

1. Time during motion: this round keeps "only waits accrue" (Non-goals); the render plan takes device time during motion.
2. `grind`: the push (`grind`) starts the dial's dose, which accrues in waits; `grind <qty>` is the manual hold that takes its
   own time; a basket merely set in the cradle does not grind (Part A row 11, Part D 5).
3. What a key run does in every basket state, and that a held key is the manual run (Part D 1).
4. Sub-goals stay, numbers included; a procedure that changes an amount by construction moves that task's window with a
   note (Non-goals).
5. Textures: microfoam 50 mL, velvety 80, thick foam 120; an unreachable target is refused at once with the reason.
6. Task length bound 300 s; total run length is a reported metric; the render budget is the user's later decision.
