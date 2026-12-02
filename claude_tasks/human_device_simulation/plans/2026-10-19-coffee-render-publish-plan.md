# Coffee exemplar, plan 3 of 3 — sweeps, bake, visibility checks, render, pages, history squash, publish

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The 12 representative coffee tasks and 24 sweep clips are baked, pass the visibility and difference checks, are
rendered from three cameras and published: the coffee page shows the 12 task blocks and the 40-task coverage table, the sweeps
tab the eight coffee sets with their difference numbers, the Action space tab the coffee machine's own family list; the page
repository's history is squashed first; the panel card is updated and the live site verified.

**Architecture:** Config and tools only on the simulation side (`config/sweeps.yaml`, `tools/visibility_report.py`,
`tools/effect_diff.py --save`); page generators extended (`catalog.py` CPU-only task table and per-scene view labels,
`space_page.py` section for a device with its own set, `sweep_page.py` difference line); the publish helper's run list and
retired-media cleanup; a one-off `tools/squash_page_history.sh`.

**Tech Stack:** as plans 1–2, plus SLURM H200 render arrays (`tools/submit_renders.sh`), ffmpeg encode on the login node,
Playwright for live checks, git (orphan branch + force push, approved).

**Spec:** `2026-10-19-coffee-machine-exemplar-design.md` (Parts D, F, "Decided by the user": render option A ≈ 150 H200-hours
≈ $140, history squash option A). Depends on plans 1 and 2 being complete (tests green, 40/40 on the CPU).

## Global Constraints

- As plans 1–2. Renders only after every visibility row passes (nothing rendered twice). Render arrays via
  `tools/submit_renders.sh`; encode via `tools/encode_runs.sh`; publish via `tools/publish_site.sh "<msg>"` (it commits and
  pushes the page repo; the user's "做html" authorization and the design's decisions cover the push and the squash).
- GitHub Pages caches ≈ 10 min; live checks poll with `curl` and run Playwright (`PLAYWRIGHT_BROWSERS_PATH=/gpfs/scrubbed/jxb1st/ms-playwright`, `--no-sandbox`) at 1280 and 420 px.
- Panel repo `page/interactive_model_panel/experiments.json` keeps 4-space indentation; only the `human_device_simulation` entry changes.
- Cost is recorded from `sacct` (elapsed × GPUs), not estimated, in `resultlog.md`.

## Review Focus

1. A sweep set whose `before` sentence fails on the rebuilt scene (e.g. the steam set needs milk in the jug): the bake record
   marks the run failed and the page must show "not recorded yet", never a stale clip — covered by the existing
   `section_html` guard; checked in Task 2 by reading every record's status.
2. The two re-done sets (`grind_dose`, `pour_amount`): their frames from the old scene must be deleted before rendering
   (`submit_renders.sh` does it when the trajectory hash differs) — verified in Task 5 by the absence of old `render_report.json`.
3. Retired coffee runs: their media and data must leave `outputs/…/site` before the rsync (the site build never deletes
   media) — Task 6 adds the cleanup and a test on the publish script's run list.
4. The history squash must not change the live site: index.html and one media URL are compared before and after — Task 7.
5. The coverage table on the coffee page must be generated from records, never typed: a test builds the table from a
   synthetic coverage json — Task 6.

---

### Task 1: The eight coffee sweep sets

**Files:**
- Modify: `config/sweeps.yaml` — add `hot_water` (scene coffee_machine, view detail, command `dispense {v} of hot water into the glass cup`, values `["50 mL", "100 mL", "200 mL"]`, after `[move the glass cup back where it was]`), `steam_time` (view detail, before `[pour 150 mL of milk from the milk carton into the jug]`, command `steam the milk for {v}`, values `["4 seconds", "8 seconds", "12 seconds"]`), `grind_mass` (view detail, command `grind {v} into the portafilter`, values `["10 g", "14 g", "18 g"]`), `tamp_pressure` (view detail, before `[grind into the portafilter]`, command `tamp the grounds {v}`, values `["lightly", "firmly", "with 20 kg"]`); `pour_small` and `wand_angle` exist from plan 1; `grind_dose` and `pour_amount` unchanged. Each new set has a one-line `note`.
- Test: `tests/test_sweeps.py` (append)

- [ ] **Step 1: Failing test**

```python
def test_coffee_sweep_sets_are_eight():
    coffee = [s for s in load_sweeps() if s["scene"] == "coffee_machine"]
    assert sorted(s["id"] for s in coffee) == ["grind_dose", "grind_mass", "hot_water", "pour_amount", "pour_small", "steam_time", "tamp_pressure", "wand_angle"]
    assert sum(len(s["items"]) for s in coffee) == 24
    st = {s["id"]: s for s in coffee}["steam_time"]
    assert program_yaml(st, 2)["actions"] == ["pour 150 mL of milk from the milk carton into the jug", "steam the milk for 8 seconds"]
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Add the four sets; `$PY -m device_video semantic sweeps`** → prints 12 new ids (34 sweep programs in all). **Step 4: Run** `$PY -m pytest tests/test_sweeps.py tests/test_sweep_page.py -q` → PASS. **Step 5: Replay the 12 new programs on the CPU** (`semantic shell --scene coffee_machine --commands …` or `run --until compile` each) → all accepted. **Step 6: Record.**

---

### Task 2: Bake the 36 programs on MIG and read every record

- [ ] **Step 1: Submit** (repo root): `sbatch --array=0-35 --export=ALL,PROGRAMS="coffee_espresso_double coffee_bean_to_cup coffee_ristretto coffee_americano coffee_iced_americano coffee_latte coffee_cappuccino coffee_flat_white coffee_end_of_day coffee_backflush coffee_descale coffee_clean_grinder sweep_pour_small_1 … sweep_tamp_pressure_3" submit_jobs/human_device_simulation_bake.slurm` (the 24 sweep ids in set order). Record the job id.
- [ ] **Step 2: Wait** with a background `until` loop on `squeue --name=human_device_simulation_bake`; then `sacct -j <id> -X --format=JobID,State,Elapsed` → 36 COMPLETED.
- [ ] **Step 3: Read the records**: the scratchpad `check_sweep_records.py` pattern extended to the task runs — every `semantic.json` has all actions `succeeded`, `progress.success` true for the 12 tasks, frame counts printed; outcome lines of the sweeps read `jug 0 → 30 / 50 / 100 mL`, `steam_wand 0° → 20° / 40° / 55°`, `glass_cup 0 → 50 / 100 / 200 mL`, `jug foam_ml 0 → 40 / 80 / 120`, `portafilter grounds_g 0 → 10 / 14 / 18`, `portafilter tamped_kpa 0 → 5 / 15 / 20`. A failed record → fix under the owning plan's tests, re-bake that program.
- [ ] **Step 4: Record** (job id, total MIG-hours, the per-run frame counts, the sum of frames × 3).

---

### Task 3: Visibility of every continuous step (MIG), poses tuned until all pass

- [ ] **Step 1: Run** `tools/visibility_report.py <36 run ids>` inside a MIG job (≤ 40 min; it renders two Workbench frames per continuous step: ≈ 150 steps ≈ 300 frames ≈ 10 min on 2 CPUs).
- [ ] **Step 2: Read** `outputs/human_device_simulation/checks/visibility_<date>.md`: every row `ratio ≥ 0.50`. For each FAIL: change that subject's pose in `config/scenes/coffee_machine.yaml cameras.detail.poses` (never the motion), re-bake the runs that use that subject (`PROGRAMS=…` array), re-run the report for them. Keep a list of tuned subjects.
- [ ] **Step 3: Look at six PNGs** (jug pour end, glass-cup shot end, tamp end, grind end, wand at 55°, tank refill) with the Read tool — the subject is in the central third and the effect readable.
- [ ] **Step 4: Record** (rows, min ratio, tuned subjects, job ids). The table goes into `resultlog.md` in Task 8.

---

### Task 4: Difference between neighbouring values (CPU end frames)

**Files:**
- Modify: `tools/effect_diff.py` (`--save <json>` appends `{set, pair: [a, b], view, diff, threshold, ok}`), `tools/visibility_report.py` (also renders the end frame of every sweep run in the detail view at full Cycles preview? No: the Workbench "with" frame is enough for a difference test of geometry; use Cycles only if Workbench diffs are below threshold for fills that differ only in height — decide: Cycles preview end frame per sweep run, 1 frame each = 24 CPU frames ≈ 24 × 90 s inside the same MIG job)
- Test: `tests/test_visibility.py` (append: `--save` writes a row; a second call appends)

- [ ] **Step 1: Failing test** for the save format (`effect_diff.save_row(path, row)` round-trip). **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run the 16 pairs** (8 sets × 2 neighbour pairs) with `--bbox-from` each run's `visibility.json` → `outputs/human_device_simulation/checks/effect_diff.json`. Expected: 16 × `ok: true` (diff ≥ 0.0314). A failing pair is a design question (the values are too close or the effect too small): report it, do not change the threshold. **Step 5: Record** the 16 numbers.

---

### Task 5: Render, encode, cost

- [ ] **Step 1: Submit** `tools/submit_renders.sh <36 run ids>` (repo root; it deletes stale frames of the re-done sets and submits one array per run, 3 views × ceil(frames/500) chunks). Record every job id in the scratchpad (`render_jobs_coffee.txt`).
- [ ] **Step 2: Verify** no old `render_report.json` survives in `sweep_grind_dose_*` / `sweep_pour_amount_*` (`ls outputs/…/runs/sweep_grind_dose_1_seed37/frames/preview/*/render_report.json` → absent right after submission).
- [ ] **Step 3: Wait** (background loop on `--name=human_device_simulation_render`, re-armed every 10 min) — expected 6–10 h wall. **Step 4: Check**: `sacct … --name=human_device_simulation_render --starttime=<submit time> -X --format=JobID,State,Elapsed` → all COMPLETED; frames per view = `n_frames` for all 36 runs; GPU-hours = Σ elapsed × 1.
- [ ] **Step 5: Encode** `tools/encode_runs.sh <36 run ids>` (login node, ≈ 6 min) → 108 mp4s, every `ok=True`.
- [ ] **Step 6: Record** (GPU-hours, $ at 0.90/h, min / max task minutes, 108 clips, total MB).

---

### Task 6: Pages — coffee page (12 blocks + coverage table), view labels, Action space section, sweeps difference line, publish helper

**Files:**
- Modify: `device_video/catalog.py` (`VIEW_LABELS` → `view_labels(scene_cfg)`: `"detail": "effect close-up camera"` when `cameras.detail.mode == "subject"`; tasks without a run dir under a device with a family set are read from `outputs/human_device_simulation/semantic/coffee_coverage.json` (written by `tools/coffee_coverage.py --json`) into `cat["cpu_only"][device] = rows`; `_coverage_table_html(rows) -> str` (columns: task · tier · sentences · families · accepted · sub-goals · rendered); the device page places the table under the tiles; tiles: `tasks` counts task programs (50), `tasks done` from progress records incl. CPU-only (50/50), new tile `CPU-verified tasks` (28); the 9 retired programs are not in `config/programs/` any more so nothing lists them)
- Modify: `device_video/space_page.py` (`page(cat, space_runs, eps, legend)`: for a device whose `outputs/semantic/action_space/<device>.json` has `family_set` and no `space_*` run, a section from `commands_html(space)` + `vocab_html(space, goal=None)` + `matrix_html(family_matrix)` (family × task, rendered tasks marked ●, CPU ○) and no videos / feedback table; `tab_png` adds the coffee column from the set's generic families)
- Modify: `device_video/sweep_page.py` (`section_html` gains an optional `diffs` list → a `.small` line "neighbour difference (effect close-up end frames): 0.041 · 0.052" under the row; `page()` loads `checks/effect_diff.json` when present; `VIEW_WORDS` per set scene: detail → "effect close-up" for subject-mode scenes)
- Modify: `tools/publish_site.sh` (RUNS: drop the 8 retired coffee ids and `space_coffee_machine` is excluded by name; add the 12 coffee task ids; before the build `rm -rf $SITE/media/{coffee_make_espresso,coffee_steam_milk,coffee_program,coffee_setup,coffee_bean_to_cup_OLD?…}_seed37` — careful: `coffee_bean_to_cup`, `coffee_latte`, `coffee_iced_americano` are reused ids with new runs (same run dir, re-baked): only `coffee_make_espresso`, `coffee_steam_milk`, `coffee_program`, `coffee_setup`, `coffee_cleanup`, `space_coffee_machine` are deleted from `$SITE/media` and `$SITE/data`; live checks: `coffee_machine.html` videos = 36, `sweeps.html` figures = 54 (30 + 24); the curl list adds `media/coffee_latte_seed37/detail.mp4`)
- Test: `tests/test_catalog.py` (append: `_coverage_table_html` from a synthetic rows list has 2 rows and the R/C marks; `view_labels({"cameras": {"detail": {"mode": "subject"}}})["detail"] == "effect close-up camera"`), `tests/test_sweep_page.py` (append: `section_html(..., diffs=[0.041, 0.052])` contains "0.041 · 0.052"), `tests/test_action_space.py` (append: `space_page.matrix_html({"grind": ["coffee_latte"], "stop": ["coffee_program_shot"]}, rendered={"coffee_latte"})` marks ● and ○), `tests/test_publish_script.py` (new: parses `tools/publish_site.sh`'s RUNS line: contains the 12 coffee ids, none of the retired ones)

- [ ] **Step 1: Failing tests** (as listed). **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `$PY -m pytest tests -q` → green.
- [ ] **Step 5: Local build**: `$PY -m device_video site build --runs <the publish list> --out /gpfs/scrubbed/jxb1st/tmp/…/site_coffee` (≈ 3 min) → `coffee_machine.html` has 12 task blocks, a 40-row table, 36 `<video`; `sweeps.html` 54 figures (none `novid`); `space.html` has a coffee section with 45 commands and the matrix; `site check` ok. Playwright at 1280 / 420 on the local build: no overflow, no console errors, the coffee page's view buttons read "effect close-up".
- [ ] **Step 6: Record.**

---

### Task 7: Squash the page repository's history (approved: option A)

**Files:**
- Create: `tools/squash_page_history.sh` (`set -euo pipefail`; `PAGE=…/page/human_device_simulation`; refuses unless the tree is clean, the branch is `main` and `git rev-parse origin/main == HEAD`; prints `du -sh .git` and `git count-objects -vH` before; snapshots `curl -s https://jxb1st.github.io/human_device_simulation/index.html | md5sum` and the HTTP size of `media/fam_open_037_seed37/external.mp4`; `git checkout --orphan squash && git add -A && git commit -q -m "Site snapshot, history squashed on $(date +%F)" && git branch -D main && git branch -m main && git push --force origin main`; `git reflog expire --expire=now --all && git gc --prune=now --aggressive`; prints the sizes after; waits up to 10 min polling the two live checks until the md5 and size match the snapshot; exits non-zero otherwise)
- Test: `tests/test_publish_script.py` (append: `bash -n tools/squash_page_history.sh` passes and the script contains the three guards)

- [ ] **Step 1: Failing test** (file absent). **Step 2: Write the script.** **Step 3: Run it** (`bash tools/squash_page_history.sh`) — the one destructive step of the whole exemplar; it is the user's decision 2 (option A). Expected: before ≈ 807 MiB loose objects, after ≈ 530 MB in one pack, `git log --oneline | wc -l` = 1, live md5 unchanged, the panel card still links. **Step 4: Record** (sizes before / after, the new root commit).

---

### Task 8: Publish, panel, live checks, logs, cleanup

- [ ] **Step 1: Publish** `tools/publish_site.sh "Coffee station exemplar: own 45-family action space, 40 tasks (12 rendered), continuous effects with the effect close-up camera, 8 sweep sets (2026-10-xx)"` → `pushed <hash>`; live lines: `coffee_machine.html: videos=36`, `sweeps.html` 200, the media curls 200.
- [ ] **Step 2: Live checks**: `curl -s …/sweeps.html | grep -o '<figure class="sclip' | wc -l` → 54 and `grep -c 'sclip novid'` → 0; `curl -s …/coffee_machine.html | grep -o '<video' | wc -l` → 36; `space.html` contains `grind` and `clean_grinder`; Playwright (the scratchpad `shot_sweeps.py` / `tabs_live.py` pattern) at 1280 / 1366 / 1536 / 1920 / 420: no overflow, no console errors, no broken images, the view switch on `#sweep-steam_time` moves 3 clips and the buttons read external / first-person / effect close-up, play-all plays; a coffee task block's "effect close-up" video plays.
- [ ] **Step 3: Panel**: `experiments.json` entry — summary appended (one sentence per the design: own family set of 45 families, 40 real tasks all passing on the CPU, 12 rendered, continuous effects proven by 8 sweep sets, effect close-up camera, the history squash), stats recomputed from the build (`videos`, `recorded runs`, `sentences` = Σ actions over published runs, `families` = 45 on the coffee machine), `date`; `git commit` + `push`; `curl` the live manifest until it shows the new stats.
- [ ] **Step 4: Logs**: `resultlog.md` (job ids, MIG-hours, H200-hours and $, frames, the visibility table (min / median ratio, tuned subjects), the 16 differences, coverage totals 40/40, page and panel commits, the squash sizes), `readmelog.md` (commands, the publish list change, the squash helper), `paperlog.md` (one paragraph: per-asset vocabulary + continuous effects measured), `progress.md`, `README.md` status line, memory files (`parameter-sweeps-page.md`: 17 sets; `human-device-roster.md`: coffee station v2; a new `coffee-exemplar.md` if the roster line gets long), `problem.md` for anything that bit. Delete the three plans' `.superpowers` workspaces when their reviews are clean.
- [ ] **Step 5: Record**, then the final report to the user (Chinese): what changed, the URLs, cost and time actuals, rulings, deferred minors.

---

## Self-review notes

- Spec coverage: Part D rendered list and sweep sets (Tasks 1–5), Part F pages (Task 6), decisions 1–2 (Tasks 5, 7),
  verification items 3–5 (Tasks 3, 4, 8). Part A/B/C/E belong to plans 1–2.
- Interfaces consumed: `tools/visibility_report.py`, `effect_diff.py`, `visibility.report` (plan 1); `tools/coffee_coverage.py`
  json (plan 2 Task 10, add `--json` here if plan 2 wrote only markdown); `family_set` key in the space json (plan 2 Task 2).
- Review Focus 1 → Task 2 step 3; 2 → Task 5 step 2; 3 → Task 6 publish script + test; 4 → Task 7; 5 → Task 6 test.
- Cost: the user approved ≈ $140; Task 5 records the actual.
