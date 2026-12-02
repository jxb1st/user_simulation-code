#!/bin/bash
# Build the gallery from the task runs (the 12 rendered coffee corpus tasks among them), the 24 coffee sweep runs and every other fam_* / space_* / sweep_*
# run (not the retired space_coffee_machine coverage run), sync it into the page clone, commit, push and check the live site.
# Usage: publish_site.sh "<commit message>"
set -euo pipefail
cd /gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation
PY=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python
export PYTHONPATH=/gpfs/projects/embodied3d/jianxu/interactive_model/experiments/human_device_simulation OPENBLAS_NUM_THREADS=2
FAM=$(ls /gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs | grep -E '^(fam|space|sweep|prim)_' | grep -vE '^(space_coffee_machine|sweep_(grind_dose|pour_amount|pour_small|wand_angle|hot_water|steam_time|grind_mass|tamp_pressure)_[0-9]+)_seed37$' | tr '\n' ',' | sed 's/,$//')
RUNS=microwave_v2_cook_seed37,microwave_v2_reheat_seed37,microwave_v2_defrost_seed37,microwave_v2_set_clock_seed37,coffee_espresso_double_seed37,coffee_bean_to_cup_seed37,coffee_ristretto_seed37,coffee_americano_seed37,coffee_iced_americano_seed37,coffee_latte_seed37,coffee_cappuccino_seed37,coffee_flat_white_seed37,coffee_end_of_day_seed37,coffee_backflush_seed37,coffee_descale_seed37,coffee_clean_grinder_seed37,range_boil_seed37,range_bake_seed37,range_set_clock_seed37,range_stockpot_seed37,microwave_use_seed37,printer_use_seed37,sweep_grind_dose_1_seed37,sweep_grind_dose_2_seed37,sweep_grind_dose_3_seed37,sweep_pour_amount_1_seed37,sweep_pour_amount_2_seed37,sweep_pour_amount_3_seed37,sweep_pour_small_1_seed37,sweep_pour_small_2_seed37,sweep_pour_small_3_seed37,sweep_wand_angle_1_seed37,sweep_wand_angle_2_seed37,sweep_wand_angle_3_seed37,sweep_hot_water_1_seed37,sweep_hot_water_2_seed37,sweep_hot_water_3_seed37,sweep_steam_time_1_seed37,sweep_steam_time_2_seed37,sweep_steam_time_3_seed37,sweep_grind_mass_1_seed37,sweep_grind_mass_2_seed37,sweep_grind_mass_3_seed37,sweep_tamp_pressure_1_seed37,sweep_tamp_pressure_2_seed37,sweep_tamp_pressure_3_seed37,$FAM
SITE=/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/site
rm -rf $SITE/media/{coffee_make_espresso,coffee_steam_milk,coffee_program,coffee_setup,coffee_cleanup,space_coffee_machine}_seed37 $SITE/data/{coffee_make_espresso,coffee_steam_milk,coffee_program,coffee_setup,coffee_cleanup,space_coffee_machine}_seed37
if [ -z "${SKIP_BUILD:-}" ]; then $PY -m device_video site build --runs $RUNS 2>&1 | tail -3; fi
PAGE=/gpfs/projects/embodied3d/jianxu/interactive_model/page/human_device_simulation
$PY -m device_video site check --site-dir $SITE | tail -1
# gate: the counts the live checks below repeat, on the local build, before anything is synced / committed / pushed
nvid=$(grep -o '<video' $SITE/coffee_machine.html | wc -l || true); nfig=$(grep -o '<figure class="sclip' $SITE/sweeps.html | wc -l || true); nnovid=$(grep -o 'sclip novid' $SITE/sweeps.html | wc -l || true)   # || true: a zero count is grep exit 1, fatal under set -e -o pipefail
nclip=$(grep -o '<figure class="sclip' $SITE/space.html | wc -l || true); nclipnovid=$(grep -o 'sclip novid' $SITE/space.html | wc -l || true)   # the 17 "one clip per primitive" figures of the coffee section
SWEEP_NOVID=${SWEEP_NOVID:-0}   # sweep figures known to be unrendered (a set rewritten after its bake shows "not recorded yet"): declare the exact number to publish anyway, e.g. SWEEP_NOVID=12 (2026-10-21: grind_mass, hot_water, steam_time, tamp_pressure)
if [ "$nvid" != "36" ] || [ "$nfig" != "48" ] || [ "$nnovid" != "$SWEEP_NOVID" ] || [ "$nclip" != "17" ] || [ "$nclipnovid" != "0" ]; then
  echo "GATE: coffee_machine.html videos=$nvid (expected 36) sweeps.html figures=$nfig (expected 48) novid=$nnovid (expected $SWEEP_NOVID) space.html clips=$nclip (expected 17) novid=$nclipnovid (expected 0) — not published"; exit 1
fi
rsync -a --delete --exclude .git "$SITE/" "$PAGE/"
cd "$PAGE"
git add -A
git commit -q -m "$1

Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>" && git push -q origin main
echo "pushed $(git rev-parse --short HEAD)"
head=$(git rev-parse HEAD)   # wait for the Pages deploy of this very commit (the Pages builds API), not for a page that may not have changed
for i in $(seq 1 18); do
  sleep 20
  st=$(gh api repos/jxb1st/human_device_simulation/pages/builds/latest --jq '"\(.commit) \(.status)"' 2>/dev/null || true)
  if [ "$st" = "$head built" ]; then echo "LIVE after $((i*20))s: Pages built $head"; break; fi
  [ "$i" = "18" ] && echo "WARNING: Pages build of $head not finished after 360 s (latest: $st) — the checks below may read the previous version"
done
for p in index pipeline microwave_v2 coffee_machine induction_range microwave printer space sweeps; do
  echo "$p.html: videos=$(curl -s https://jxb1st.github.io/human_device_simulation/$p.html | grep -o '<video' | wc -l) http=$(curl -s -o /dev/null -w '%{http_code}' https://jxb1st.github.io/human_device_simulation/$p.html)"
done
echo "coffee_machine.html: videos=$(curl -s https://jxb1st.github.io/human_device_simulation/coffee_machine.html | grep -o '<video' | wc -l) (expected 36: 12 tasks x 3)"
echo "sweeps.html: figures=$(curl -s https://jxb1st.github.io/human_device_simulation/sweeps.html | grep -o '<figure class="sclip' | wc -l) (expected 48: 15 sets, 24 non-coffee + 24 coffee clips) novid=$(curl -s https://jxb1st.github.io/human_device_simulation/sweeps.html | grep -o 'sclip novid' | wc -l) (expected 0)"
echo "space.html: clips=$(curl -s https://jxb1st.github.io/human_device_simulation/space.html | grep -o '<figure class="sclip' | wc -l) (expected 17: one per primitive) novid=$(curl -s https://jxb1st.github.io/human_device_simulation/space.html | grep -o 'sclip novid' | wc -l) (expected 0)"
echo "space.html: human clips=$(curl -s https://jxb1st.github.io/human_device_simulation/space.html | grep -o '<figure class="hclip' | wc -l) (expected 14: one per human primitive, config/human_actions.yaml) novid=$(curl -s https://jxb1st.github.io/human_device_simulation/space.html | grep -o 'hclip novid' | wc -l)"
for f in media/prim_grind_seed37/detail.mp4 media/fam_open_037_seed37/external.mp4 media/fam_press_refs_seed37/detail.mp4 media/fam_set_rr7_seed37/ego.mp4 media/coffee_latte_seed37/detail.mp4 media/sweep_dial_time_3_seed37/detail.mp4 media/sweep_zone_level_3_seed37/ego.mp4 catalog/stills/space.png catalog/stills/induction_range_parts.png; do
  echo "$f $(curl -s -o /dev/null -w '%{http_code} %{size_download}' https://jxb1st.github.io/human_device_simulation/$f)"
done
