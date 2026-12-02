# Parameter sweeps page — design (2026-10-19)

## Intent

The mentor's question: "for actions like turn the dial to 2:25, can the number be specified arbitrarily?" — and, more
generally, how large the action space is: does the *same family* with a *different argument* produce a *different video*?
A new gallery tab answers it visually: one sentence template per set, the clips of its values side by side, under each clip
the value and what it did (angle, display text, amount, what the bake achieved). Minimal text (mentor-facing pages are visual).

Also fixes the bug found while answering: `turn the front-left knob to level 9` / `to max` is refused ("outside the knob's
0–8 levels") although the printed scale, LEVEL_WORDS and the published action-space text all say 0–9. Cause: the knob joint
range is written as `[0, 4.71]` (blender/build_induction_range.py) while level 9 = 270° = 4.7124 rad; the two range checks in
`families.py` use a 1e-6 tolerance.

## Goals

- A tab **Parameter sweeps** (`sweeps.html`) with nine sets: seven new (22 new programs, baked and rendered) and two reusing
  rendered runs (door opening fraction `fam_open_*`, move destination `fam_move_*`).
- Every set is declared in one config file; the programs are generated from it, never hand-written; the page is generated
  from the config plus the run records (no hand-edited HTML).
- Level 9 reachable; the refusal message counts levels consistently with the published domain.

## Non-goals

- No new families, no new devices, no re-bake of existing runs, no change to the microwave/range demo lengths.
- No Gemini calls (rules grounding, as for every bake).

## The sets (config/sweeps.yaml)

| id | scene | view | before | command (`{v}` = the slot) | values | after |
|---|---|---|---|---|---|---|
| dial_time | microwave_v2 | detail | press the Microwave key | turn the dial to {v} | 0:30, 1:37, 2:25, 7:00 | wait 1 second |
| timer_knob | microwave | detail | — | turn the timer knob to {v} | 0:45, 3:21, 8:40 | wait 1 second |
| zone_level | induction_range | detail | — | turn the front-left knob to level {v} | 2, 5, 9 | wait 2 seconds |
| oven_temp | induction_range | detail | — | set the oven to {v} | 350 °F, 400 °F, 450 °F | wait 1 second |
| grind_dose | coffee_machine | detail | — | turn the grind amount dial to {v} | 8 g, 15 g, 22 g | wait 1 second |
| pour_amount | coffee_machine | external | — | pour {v} of milk from the milk carton into the jug | 50 mL, 150 mL, 300 mL | — |
| press_count | microwave_v2 | detail | — | press the Start key {v} | once, twice, three times | wait 1 second |
| open_fraction | microwave_v2 | external | — | open the microwave door to {v} | 25%, 37%, 60%, 100% (programs fam_open_025/037/060/100) | — |
| move_place | induction_range | external | — | move the pot to {v} (as written in each program) | fam_move_fl, fam_move_rl, fam_move_nearme, fam_move_pot_fl | — |

Every new sentence was accepted by the semantic shell on 2026-10-19 (level 9 after the fix). The jug holds 350 mL, so
300 mL is the largest pour into an empty jug. 1:37 shows as 1:35 on the Samsung-style panel (5 s steps): kept on purpose,
it shows the device's resolution; the caption shows both the asked value and the display.

Generated program ids: `sweep_<id>_<k>`, k = 1-based position in `values` (e.g. `sweep_dial_time_3` = 2:25). A generated
program yaml carries `program_id, scene, seed: 37, goal: <the command>, sweep: {set, value}, actions: before + [command] + after`
and a header comment saying it is generated. Reused sets list `programs: {program_id: value}` instead of `values`.

## The page

- Lead: two sentences (one family, one template, only the argument changes; what the captions show).
- Per set: `<h2>` = the template with the slot in a highlighted chip; the sentence of the first program under it in mono; a
  view switch (external / first-person / hand close-up; default = the set's `view`) and a "play all" button; then the clips
  in one row (`grid-template-columns: repeat(N, minmax(220px, 1fr))`, horizontally scrollable on phones); each clip =
  `<video controls preload="none" playsinline>` with the poster, caption: the value in bold, then the outcome lines:
  what the varied command changed (control angle in degrees, display text, amount; from the record's normalized / achieved /
  graph_changes fields), and the executor's achieved value (`pipeline_page.achieved_short`).
- A value whose run is not among the built runs shows a `novid` placeholder ("not recorded yet") so the page can be
  previewed while renders are running.
- Tab thumbnail: the poster of the first clip of the first set in its default view.
- Colours: the existing palette (no blue/teal text); CSS appended to the site's CSS like the other page modules.

## Pipeline / publishing

- `python -m device_video semantic sweeps` writes the 22 program yamls and prints the ids (the PROGRAMS list for the bake).
- Bake: the existing MIG array; render: `tools/submit_renders.sh`; encode: `tools/encode_runs.sh`;
  `tools/publish_site.sh` includes `sweep_*` runs in its run list (grep `^(fam|space|sweep)_`).
- Before the GPU render: one CPU check frame at the end of the three largest turns (level 9, 8:40, 8 g) on a MIG task.
- Cost: 22 clips × ~10 s × 30 fps × 3 views × ~3.5 s/frame ≈ 20 H200-hours.

## Bug fix

`families.py`: `TURN_TOL = math.radians(0.5)`; `_setting_to_angle` accepts `q <= range_rad[1] + TURN_TOL` and counts levels
with the same tolerance in its message; `_turn_to` accepts `lo - TURN_TOL <= q_to <= hi + TURN_TOL` and clamps `q_to` into
`[lo, hi]` so the physics target stays inside the joint limit. `problem.md` records the cause.

## Left to the builder

Exact CSS values, the JS of the view switch / play-all (a few lines, inline in the page module), the wording of the lead.
