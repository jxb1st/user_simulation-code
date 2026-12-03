# coffee_sim_realism — implementation plan (2026-12-02)

> Executed inline (superpowers:executing-plans), TDD per task; the spec is `2026-12-02-realism-design.md` (approved by the user).

**Goal:** the first-person coffee-station footage looks closer to the real how-to videos (effects, drinks, a served ending, asset
variety, finger closure) with no change to the action space, the logic's rules or the rollout cost; a separate experiment + site
shows before / after / real per step and a vision-model judge's numbers.

**Architecture:** every visual change is a Blender material or small mesh keyed from state the logic already tracks (`state_fx`,
level entries, the ledger's composition), plus two compile-side changes (serve anchor, finger curl by grasp radius). Realism
programs are copies of the 21 re-enactment programs for 6 videos (`realism_<slug>`, their own run ids, so the coverage page's
runs stay untouched). Renders: ego only.

**Global constraints:** Tillicum policy (CPU pinned, bakes MIG, renders H200 by the user); no volumetrics; no edits to a script a
running job uses; corpus rules (R1–R3, entropy ≥ 0.75) and the golden prompt regenerated after any rules-text change; never name
IVG on a page; the coverage page's `real_<slug>_seed37` runs are not re-baked.

**Review focus:** (1) an americano's fill rendering as water (first-substance material); (2) the serve spot occupied or out of reach
at the end of a long program; (3) a variant cup with a different height breaking a pour's rim height; (4) steam shown while the
wand is not steaming; (5) finger curl exceeding the rig's curl_max on a thin handle.

## Task 0 — scaffolding and the "before" snapshot
Create `experiments/coffee_sim_realism/README.md` (What / When / Status), `config/videos.yaml` (6 slugs → youtube ids, from
coffee_manual_coverage), `claude_tasks/coffee_sim_realism/{readmelog,resultlog,paperlog}.md`. Copy the 6 current ego videos to
`outputs/coffee_sim_realism/before/<slug>_ego.mp4` and their semantic.json to `before/<slug>_semantic.json` (the step timings of the
before footage). Test: the 6 files exist and `ffprobe` reads them.

## Task 1 — drinks look like drinks (fill colour by mixture, caps per drink)
Files: `device_video/semantic/device_logic.py` (level_entry gains `mix`: {espresso, milk, water, foam} fractions of the fill),
`device_video/fx.py` (fill materials: one shared "liquid" material with an object attribute `mix_*` instead of per-substance
materials), `blender/build_props.py` (fill_column material → `liquid_mix_material()`: Attribute(object) nodes → colour = lerp of
espresso / americano / latte / water / descaler by the fractions; foam caps with height from the foam amount), `blender/bake_run.py`
(key the object properties `mix_espresso`, `mix_milk`, `mix_water` at each level event). Tests (tests/test_fx_mix.py): level entries
of an americano run carry mix water ≈ 0.6 / espresso ≈ 0.4; a latte's cup after the pour has milk > espresso; `fill_materials`
returns the shared material. Check frames (CPU `check` profile, ego camera) of: espresso, americano, latte, cappuccino in the cup
and the glass cup. Commit.

## Task 2 — steam
Files: `blender/build_coffee_machine.py` (fx_steam_cone → `fx_steam`: a 3-plane fan of alpha-noise "wisps" at the tip, each plane
with a TRACK_TO the active camera is not available at build time → use two crossed planes; material: Noise Texture → ColorRamp →
alpha, Mapping offset driven by `frame` (a driver), emission off, no volume), bake_run keeps the show/hide keying by effect id.
Test (tests/test_fx_steam.py, no Blender): the device yaml's illustrative_effects still name fx_steam objects; the Session's
steam actions emit the fx id as before. Check frames during "wait until the milk is velvety" and the wand purge. Commit.

## Task 3 — milk: foam surface and the poured layer
Files: `blender/build_props.py` (jug foam cap: noise bump + off-white, height scaled by the foamed state; cup / glass_cup milk cap
split into a milk layer + a thin foam cap whose height comes from the ledger's foam → per-drink caps: latte thin, cappuccino
thick, flat white thinner, macchiato a dot), `device_logic.state_fx_for` (foam cap ids by the foam amount thresholds). Tests
(tests/test_fx_milk.py): after a cappuccino pour the cup shows `fx_cup_foam_thick`, after a latte `fx_cup_foam_thin`. Check
frames. Commit.

## Task 4 — espresso streams, crema, water flow and splash
Files: `blender/build_coffee_machine.py` (brew streams: tapered, slightly twisted; a crema-coloured first 8 mm; hot water stream:
wavy profile + a splash disc `fx_hot_water_splash` on the grid), `blender/build_props.py` (pour streams of the cups: taper), keying
unchanged. Check frames of a shot and a hot-water fill. Commit.

## Task 5 — served: the drink ends on the counter
Files: `config/scenes/coffee_machine.yaml` (anchor `serve_spot` on the counter front within reach, found with tools/scan_reach.py;
a static saucer mesh there in build_props or the scene builder), `device_video/semantic/vocab.py` (words: "the serving spot",
"the counter in front", "serve"), `device_logic.check_move` (nothing new), tests (tests/test_coffee_serve.py): "move the cup to the
serving spot" accepted after a latte; the spot is free at the start of every corpus drink program; reach probe through
`semantic run --until proxies` on a 3-sentence program. Corpus: the 15 drink programs end with the serve move (R1–R3 still hold,
coffee_coverage.py numbers updated, golden prompt regenerated only if the rules text changed). Commit.

## Task 6 — asset variants: cups and beans
Files: `blender/build_props.py` (mug(), takeaway_cup(); bean roast as a material attribute `roast` on the bag label and the hopper
beans), `config/props.yaml` (entries + grasps), `config/scenes/coffee_machine.yaml` (`variants: {cup: [cup, mug, takeaway_cup]}`
sharing the cup's home; `bean_roast: [medium, dark, light]`), `device_video/scene.py` + `semantic/scene_graph.py` (only the chosen
variant of a group is present; `start_state.variants`), `blender/bake_run.py` (hide the absent variants, key `roast`),
`device_video/semantic/vocab.py` (mug / takeaway cup words map to the present cup). Tests (tests/test_variants.py): a program with
`variants: {cup: mug}` grounds "the mug" and "the cup" to the mug; the default scene is unchanged (all existing tests). Check
frames. Commit.

## Task 7 — hands, tier 1
Files: `device_video/motion.py` (`grip_curl(name, grasp)`: for wrap-type grips the curl per finger comes from the grasp's radius
(props.yaml grasps gain `radius_m`; default = the template's curl), clamped to the rig's curl_max; `move_hand` already blends
curl over the reach → keep), `config/props.yaml` (radius_m per handle / body grasp). Tests (tests/test_grip_curl.py): a thin
handle (r 8 mm) curls more than the jug body (r 36 mm); templates without a radius are unchanged. Check frames: tamper, jug, cup.
Commit.

## Task 8 — the six realism programs, bake and render (ego)
`experiments/coffee_sim_realism/coverage/programs.py build`: from `coffee_manual_coverage/config/programs/real_<slug>.yaml` →
`experiments/coffee_sim_realism/config/programs/realism_<slug>.yaml` (program_id realism_<slug>; + the serve ending for the
drinks; + `variants` where the video uses a mug / glass). Session run (all accepted), compile probes on the CPU, then
`submit_jobs/coffee_sim_realism_bake.slurm` (MIG array, the user submits) and `submit_jobs/coffee_sim_realism_render.slurm`
(H200, VIEWS=ego, the user submits). Encode to the site's assets.

## Task 9 — the judge
`experiments/coffee_sim_realism/judge/judge.py`: per real step of the 6 videos, Gemini gets the YouTube URL + the step's timestamp
and one simulated frame (before, then after, at the step's sim time) and answers JSON {same_action, same_object, realism_1to5,
note}; cached per (video, step, variant). Tables under results/coffee_sim_realism/tables/. Test: the prompt builder and the cache
key; one live call on one step.

## Task 10 — the website
`experiments/coffee_sim_realism/page/build_site.py` + `content.yaml` (generator, like coffee_manual_coverage's): per video a row of
three (real embed · before · after) with the step list under it, both simulated videos driven by the step clicks; the judge's
before/after table; the effects shown as paired check frames; repository `jxb1st/coffee_sim_realism`, panel card. check_page, push.

## Task 11 — records
README status, the three logs, memory, code export; the coverage page untouched.
