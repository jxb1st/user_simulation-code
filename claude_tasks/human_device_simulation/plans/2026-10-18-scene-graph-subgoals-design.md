# Scene graph and sub-goal predicates — design (2026-10-18)

**Status:** draft for the user's approval. Written after the coffee station shipped (2026-10-18, page commit a83c114).
**Scope decided with the user:** the simulation side only. The simulated-user agent, the assistant agent, event scheduling,
the LLM judge and the in-time budget are the next project and are *not* built here. What the user wants to see first: on the
web page, every task shows whether it was accomplished and which command satisfied which sub-goal.

## 1 Intent and why

Interactive Visual Gym (`interactive_visual_gym.pdf`, Sec. 3.1, App. E.2) represents world state as a **scene graph** — nodes are
objects with attributes (a dishwasher's open/closed state), edges are containment and support relations — and decomposes every
task into **sub-goals defined as conditions over partial graph state** ("the designated dishes are inside the dishwasher"), so
progress and success are measured from the state, independent of the procedure the user chose. The same graph feeds the
simulated user's textual state readout and, later, the judge's evidence.

Our semantic layer (ACTION_SPACE.md Sec. 6 already *says* "state `s` is a scene graph" and "task progress is measured by
predicates over the scene graph") carries the same information, but as separate dictionaries (`State.joints / positions / held /
obj_at`, the device logic's snapshot, the ledger), never as one graph artifact, and no program has sub-goals: a run is a list of
accepted commands with no statement of whether the task was done. This design closes that gap.

## 2 Goals

1. **One explicit scene graph** per scene, rebuilt from the session state after every command: nodes, edges, attributes, exported as
   JSON (initial, final, and the changes per command) in `semantic.json`; the user prompt's state line is generated from it, so the
   graph and the readout cannot drift apart.
2. **Sub-goals per task program**, hand-written in the program YAML as conditions over the graph (a small closed predicate language),
   validated at load time against the scene, evaluated after every command; a **progress record** (which command first satisfied
   each sub-goal, at what time, whether it holds at the end), a **success verdict**, and the run's duration recorded as `t_ref_s`
   (the paper's error-free reference duration, for the in-time budget later).
3. **Pages:** each task block shows its sub-goal checklist with the satisfying command number and time (click seeks the videos),
   the sentence table marks the row that satisfied a sub-goal, the device header and the overview count tasks done.
4. CPU-only tests for the graph, the predicate language, the progress record and the page.

## 3 Non-goals

- No user agent, assistant, scheduled events, judge, or budget computation (only `t_ref_s` is recorded).
- No re-bake and no re-render: graph and sub-goals are derived from the semantic layer's state, which is replayed on the CPU for
  every program; the executor's input (`sequence.yaml` steps) must stay byte-identical. Videos stay as published.
- No change to any device rule or any program's commands. (Two program *findings* are reported to the user, Sec. 9, not fixed here.)
- The graph is not drawn as a diagram on the page; the page shows sub-goals and a state line, the JSON holds the graph.

## 4 Anti-goals (would make this a failure even if it ran)

- A verdict the *request* can influence. Predicates read the graph only; the sentence, the normalized request and the feedback text
  are never inputs.
- Silent defaults. An unknown node, attribute, edge, substance, place or key in a sub-goal is an error when the program is loaded,
  with the valid names in the message. A program without a `subgoals` key gets `progress: null` and the page says so; it never gets
  an invented verdict.
- Sub-goals that paraphrase the command list ("the Start key was pressed"). A sub-goal names a *state* (the cycle is running with
  2:25 set), never an action.

## 5 Constraints

- Login node, CPU only; the full test suite stays under a few minutes; the graph replay of all 37 programs is seconds.
- The program YAML stays the single source of a task: `program_id, scene, seed, goal, initial_state, actions, subgoals`.
- Page rules: mentor-facing, visual, minimal words, no blue/teal text, extend the generators (never hand-edit HTML).
- `sequence.yaml` of every existing program expands byte-identically (`tests/test_coffee_programs.py` already guards this), with the
  one standing exemption: the four `fam_move_*` runs were stored on 2026-10-14 before a look-at change and differ in one 0.6 s look-at
  step (ACTION_SPACE.md Sec. 9, resultlog 2026-10-16). They keep that exemption here: `semantic progress` refuses to rewrite them and
  reports them by name; they have no sub-goals anyway, so nothing on the page depends on them.

## 6 The scene graph

Module `device_video/semantic/scene_graph.py`, one function `build(graph: SceneGraph, state: State, logic: DeviceLogic, t: float)
-> dict` and one `diff(before, after) -> dict`. Pure functions of the session state; nothing is stored in them.

**Nodes** (`id`, `kind`, `attrs`):

| kind | one node per | attributes |
|---|---|---|
| `device` | the scene's device | the logic's structured snapshot (below), plus `busy: bool` |
| `part` | movable part with a joint (doors, lids, trays, wand, tank) | `joint` (rad or m), `open` (0–1 fraction of its range) |
| `control` | key, knob, dial | `joint` (rad), `setting` (words the logic gives: "hot water", level 5, "2:25"), `label` |
| `display` | display | `text` |
| `region` | place (cup_place, zone_fl, hopper_fill …) | none |
| `object` | prop | `held_by: left / right / null`; containers: `unit`, `capacity`, flags (`tamped`, `locked`, `puck`, `crema`, `foamed`) |
| `hand` | `left_hand`, `right_hand` | `holds: object id / null`, `at: anchor / null` |
| `substance` | each substance a container holds | none (the amount lives on the edge) |

**Edges** (`type`, `from`, `to`, `attrs`):

| type | meaning | source today |
|---|---|---|
| `at` | object → region, or object → `home` (its counter spot) | `State.obj_at` (`prop_home.<id>` → `home`; a place anchor → the region that owns it) |
| `held_by` | object → hand | `State.held` |
| `contains` | container (object, or the device's hopper / tank / drip tray as `object` nodes) → substance, `amount`, `unit` | `Ledger.contents` |
| `locked_in` | portafilter → group head region | ledger flag `locked` (kept as a flag attribute too; the edge is the graph form) |

**Device attributes.** `DeviceLogic.graph_attrs()` returns the structured logical state (today's `snapshot()` is kept for
feedback; `graph_attrs` is its superset with stable names). Counters that the sub-goals need and that no logic exposes today are
added to the logics — each is a single integer or flag set where the state already changes:

| logic | new attribute | set when |
|---|---|---|
| all | `busy` | grinding, shot running, steaming, hot water running, programming, microwave running, printing |
| coffee | `shots_done` (count), `last_shot` as a dict `{key, mL, t_s, verdict, stopped}` (today a sentence), `programmed` (key whose dose was stored, or null), `steam_s_total` | `_finish_shot`, the 1 CUP / 2 CUP press in program mode, each steam chunk |
| microwave_v2, microwave (RoboCasa) | `cycles_started`, `cycles_completed` | Start press; `tick` reaching 0 |
| microwave_v2 | `clock` (text, "6:30") | the second Select |
| induction range | `heat_s` per zone and `oven_heat_s` | each wait chunk while a zone level > 0 / mode is bake |
| printer | `pages_printed` | a wait that ran while printing |

**State line.** `session.describe_state` is rewritten to walk the graph (same wording as today). Proof: the regenerated
`prompt_turn1.txt` of `coffee_iced_americano` and `microwave_v2_cook` are byte-identical to the stored ones.

**Export** in `semantic.json`: `scene_graph: {"initial": <graph>, "final": <graph>}` and per action `graph_changes: {"nodes": {id:
{attr: [before, after]}}, "edges": {"added": [...], "removed": [...]}}`. A rejected command has empty changes.

## 7 Sub-goals

### 7.1 In the program YAML

```yaml
subgoals:
- id: ice_in_glass
  words: 3 scoops of ice in the glass
  when: once                       # once = satisfied at some command boundary (latched); end = must hold at the end (default)
  all:
  - {edge: contains, from: glass, to: ice, min: 75}
- id: shot_pulled
  words: a single shot pulled into the cup
  when: once
  all:
  - {node: device, attr: last_shot.key, is: 1 cup}
  - {node: device, attr: last_shot.stopped, is: false}
- id: americano
  words: espresso and hot water over the ice, glass back on the counter
  all:
  - {edge: contains, from: glass, to: espresso, min: 25}
  - {edge: contains, from: glass, to: hot_water, min: 60}
  - {edge: at, from: glass, to: home}
- id: idle
  words: nothing running, steam dial off
  all:
  - {node: device, attr: busy, is: false}
  - {node: device, attr: steam, is: off}
```

Two atom forms only, both fail loudly on unknown names:

- node atom `{node: <id or "device">, attr: <name or dotted path>, is: v | not: v | min: v | max: v}`
- edge atom `{edge: at | held_by | contains | locked_in, from: <id>, to: <id> | none, [min: v | max: v]}` — `to: none` means "no such
  edge from this node"; `min`/`max` apply to `contains` amounts.

`all:` is the only connective (a sub-goal is a conjunction; a disjunction is two sub-goals). No arithmetic, no time predicates: a
quantity of time is a counter attribute set by the logic (`oven_heat_s`), so "preheated for 4 s" is `{node: device, attr:
oven_heat_s, min: 4}`.

### 7.2 Evaluation

`device_video/semantic/subgoals.py`: `load(prog, graph0)` validates every atom against the initial graph's node ids, edge types,
attribute names (dotted paths resolved on the initial device attrs) and substance names; `evaluate(subgoals, graphs)` takes the
list of graphs at the command boundaries (index 0 = after `initial_state`, before the first command; index k = after command k)
and returns the progress record:

```json
"progress": {"subgoals": [{"id": "ice_in_glass", "words": "...", "when": "once", "first_true": {"command": 1, "t_s": 12.2},
                           "true_at_end": true, "satisfied": true},
                          {"id": "americano", "when": "end", "first_true": {"command": 12, "t_s": 95.8}, "holds_from": {"command": 15, "t_s": 112.0},
                           "true_at_end": true, "satisfied": true}, ...],
             "success": true, "n_satisfied": 4, "n_subgoals": 4, "t_ref_s": 118.9}
```

Semantics (my call, after the builder check):

- `once` (milestone): satisfied by a **false → true transition at a command index ≥ 1**. A state that already holds at index 0
  (the door starts closed; the steam dial starts off) is not a milestone — it belongs as an atom inside the sub-goal whose other
  atoms change ("bowl inside with the door closed"). `first_true` is that transition's index and time; it is what the chip shows.
- `end` (terminal): satisfied iff true at the last index. The record carries `holds_from`: the command after which it became true
  and stayed true to the end (the start of the final true streak; `0` means it held from the start and never flipped). The chip shows
  `holds_from` — for the cleanup's "portafilter locked in" (true at 0, false after command 1, true again after command 8) that is #8.
- `satisfied` = `first_true` exists (once) or `true_at_end` (end). `success` = every sub-goal satisfied. Rejected commands produce no
  graph change, so they can never satisfy anything. `t_ref_s` = the sequence's end time (`Session.ex.t`); for a recorded run the manifest's duration is the same number.

The record is written by `expand_and_write` into `outputs/semantic/<program>/semantic.json`; `run_program` copies it into the run
directory as today. A new CLI `semantic progress [--program <id> | --all]` re-expands a program on the CPU and rewrites both
`semantic.json` files **only if** the regenerated `sequence.yaml` steps are byte-identical to the run's; otherwise it refuses and
names the run (that run would need a re-bake, which this design never does silently).

### 7.3 The sub-goals of the 18 task programs (my calls; atoms are fixed in the plan)

Principle: terminal sub-goals = the task's product + the device not running; milestones (`once`) = the states the goal sentence
implies on the way. In the table a semicolon separates *sub-goals*; a state that already holds at the start (door closed, dial off,
not busy, tray closed) is never a sub-goal of its own but an atom of the sub-goal next to it, so every `once` chip points at a real
command (Sec. 7.2). No tidy-up beyond what the program does. Where a program is a demo that stops a cycle early (the four microwave
tasks run 4 s of a 2:25 cycle; the range tasks heat for 4 s), the sub-goals say what the state shows — "cycle running with 2:25
set", "cycle stopped" — never "cooked for 2:25".

| program | once (milestones) | end (terminal) |
|---|---|---|
| coffee_bean_to_cup | beans added from the bag (hopper ≥ 150 g); dosing cup tared on the scale (tare > 0); ≥ 17 g of grounds in the portafilter; tamped; locked in the group head; a 2 CUP shot ran, not stopped, in range | cup holds ≥ 55 mL espresso with crema; cup back on the counter; not busy |
| coffee_iced_americano | 3 scoops of ice in the glass; 1 CUP shot ran, not stopped | glass holds ≥ 25 mL espresso and ≥ 60 mL hot water; glass on the counter; not busy; steam dial off |
| coffee_latte | ≥ 150 mL milk in the jug; milk foamed; 2 CUP shot ran, not stopped | cup holds ≥ 55 mL espresso and ≥ 100 mL milk; cup on the counter; steam dial off; wand back (open ≤ 0.05); not busy |
| coffee_cleanup | puck in the knock box (≥ 1); wand purged (drip tray ≥ 10 mL water); drip tray pulled out (open ≥ 0.5) | portafilter holds no puck; drip tray closed; tank ≥ 750 mL; portafilter locked in the group head; steam dial off; not busy |
| coffee_make_espresso | ≥ 17 g grounds; tamped; locked in; 2 CUP shot ran, not stopped | cup ≥ 55 mL espresso with crema; cup on the counter; not busy |
| coffee_steam_milk | portafilter locked in; wand out (open ≥ 0.5); jug under the wand; steam ran (`steam_s_total` ≥ 4) | steam dial off; jug beside the machine (`jug_down`); not busy |
| coffee_program | — | power on; `programmed` = 1 cup; not busy |
| coffee_setup | drip tray pulled out (open ≥ 0.5) | grind size ≥ 11 (45° cw from 8.5); dose ≤ 15 g (50° ccw from 18 g); drip tray closed |
| microwave_v2_cook | bowl in the microwave (`at` turntable place); door closed; mode microwave with 2:25 set; cycle running | cycle stopped (not running, display cleared); bowl on the counter |
| microwave_v2_reheat | mug inside; door closed; cycle running with 1:00 (two +30 s) | stopped; mug on the counter |
| microwave_v2_defrost | bowl inside; door closed; defrost mode with 300 g set; cycle running | stopped; bowl on the counter |
| microwave_v2_set_clock | — | clock "6:30"; not in clock mode; not running |
| microwave_use | bowl inside; door closed; 2:00 set; cycle running | not running; bowl on the counter |
| printer_use | tray open (≥ 0.5); paper in the tray | tray closed; paper loaded; ≥ 1 page printed; not busy |
| range_boil | saucepan on the front-left zone; zone at level 5; zone hot | zone off; saucepan on the counter; no zone on |
| range_bake | — | oven mode bake; 400 °F; `oven_heat_s` ≥ 4 |
| range_set_clock | oven display "2:00" | clock "1:00" |
| range_stockpot | front-right zone at level 7; zone hot | zone off; no zone on |

The 19 probe programs (`fam_*`, `space_*`) have no `subgoals` key: their goal is coverage, not a product.

## 8 Pages

- **Task block** (`catalog._task_block`): under the goal line, a `subgoals` strip — one chip per sub-goal: a check or a cross,
  the words, and `#k · 12.2 s` for the first satisfying command (click seeks the three videos to that time, like the timeline bars);
  terminal sub-goals that stopped holding get the cross. The task header gets `done` / `not done` and `4/4 sub-goals` in words, in the
  existing muted palette (no new colours).
- **Sentence table** (device page, `catalog._action_table`): the row of a command that first satisfied a sub-goal gets a small
  marker with the sub-goal's words in its title.
- **Device header line and overview tiles**: `4 tasks · 4 done`; a new tile `tasks done 18/18` (or whatever the truth is).
- **Pipeline page**: the example task's stages gain one row "progress record" (its sub-goal strip), since that page follows one task
  through every stage.
- Probe programs' blocks: `no sub-goals (coverage program)` in the small style.

## 9 Findings to report (not fixed here)

- `coffee_steam_milk` steams an **empty jug**: the logic purges into the drip tray and no milk is foamed (feedback: "steam: no milk in
  jug under the wand"). The goal sentence never promised foamed milk, so the sub-goals above are met; a program that pours milk
  first would need a re-bake and re-render of that run (≈ 3 GPU-hours). The user decides.
- The four microwave tasks and the two range heating tasks stop after 4 s by design; the sub-goal words say so (Sec. 7.3).

## 10 Outputs, docs, tests

- `semantic.json` fields `scene_graph`, per-action `graph_changes`, `progress` (Sec. 6–7); all 37 programs regenerated on the CPU.
- `results/human_device_simulation/tables/task_progress.md`: 18 rows (task, sub-goals, satisfied, success, t_ref_s).
- Docs: ACTION_SPACE.md gains Sec. 12 (graph and sub-goals, the atom forms, the table above); README / STATUS / resultlog /
  readmelog / paperlog entries; the page's method text is a short paragraph plus the strip.
- Tests (CPU): graph nodes/edges for the coffee initial state and after a move, a pour and a lock; state line byte-identical for two
  programs; loader refuses an unknown node / attribute / edge / substance / key; `once` and `end` semantics and `first_true` indices on
  a hand-built graph list; every one of the 18 programs reaches `success: true` (a failure here is a finding, never an xfail);
  `sequence.yaml` byte-identical for the 33 non-exempt programs and the four `fam_move_*` named as exempt; the built site contains the strip and `site check` passes.

## 11 Left to the builder

Exact atom values and the atom grouping per program (Sec. 7.3 fixes the words and the thresholds' intent), the chip markup and CSS,
where `graph_attrs` reads each logic's fields, the CLI flag names, the order of the 18 rows in the results table. Settled during the
builder check, for the record: `drip_tray` and `water_tank` are one `part` node each carrying both the joint attributes and the
container attributes (and `contains` edges); `last_shot` has a fixed shape with null fields at index 0 so dotted paths validate on the
initial graph; `semantic progress` re-runs `achieved_values` from the run directory's `targets.npz` when it rewrites a run's
`semantic.json`, so the page's achieved column is kept; `--all` iterates `config/programs/*.yaml`, never the extra directories under
`outputs/semantic/` (shell_demo_coffee, test_init_state, probe_*).
