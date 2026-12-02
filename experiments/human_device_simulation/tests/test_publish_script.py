"""tools/publish_site.sh (plan 3 Task 6): the run list publishes the 12 rendered coffee corpus tasks and the 24 coffee sweep clips, none of
the retired coffee programs, never the retired coffee coverage run, and clears only the retired runs' media / data before the build."""
import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "publish_site.sh"
CORPUS = ["coffee_espresso_double", "coffee_bean_to_cup", "coffee_ristretto", "coffee_americano", "coffee_iced_americano", "coffee_latte", "coffee_cappuccino",
          "coffee_flat_white", "coffee_end_of_day", "coffee_backflush", "coffee_descale", "coffee_clean_grinder"]
SWEEPS = [f"sweep_{s}_{k}" for s in ("grind_dose", "pour_amount", "pour_small", "wand_angle", "hot_water", "steam_time", "grind_mass", "tamp_pressure") for k in (1, 2, 3)]
RETIRED = ["coffee_make_espresso", "coffee_steam_milk", "coffee_program", "coffee_setup", "coffee_cleanup", "space_coffee_machine"]


def _line(name):
    lines = [l for l in SCRIPT.read_text().splitlines() if l.startswith(name)]
    assert len(lines) == 1, (name, lines)
    return lines[0]


def test_runs_list_the_coffee_corpus_and_sweeps_and_no_retired_program():
    runs = _line("RUNS=").removeprefix("RUNS=").split(",")
    assert runs[-1] == "$FAM" and len(runs) == len(set(runs))
    ids = [r.removesuffix("_seed37") for r in runs[:-1]]
    assert all(r.endswith("_seed37") for r in runs[:-1])
    assert set(CORPUS) <= set(ids) and set(SWEEPS) <= set(ids) and not set(RETIRED) & set(ids)
    assert [i for i in ids if i.startswith("coffee_")] == CORPUS                 # corpus order, nothing else of the coffee machine
    for keep in ("microwave_v2_cook", "range_boil", "microwave_use", "printer_use"):
        assert keep in ids


def test_fam_glob_excludes_the_retired_coverage_run_and_the_listed_sweeps():
    fam = _line("FAM=")
    assert "space_coffee_machine" in fam and "grep -v" in fam
    excl = re.search(r"grep -vE '([^']+)'", fam).group(1)
    for rid in ["space_coffee_machine_seed37"] + [f"{s}_seed37" for s in SWEEPS]:
        assert re.search(excl, rid), rid                                          # listed explicitly in RUNS, so not twice
    for rid in ("space_microwave_v2_seed37", "fam_open_037_seed37", "sweep_dial_time_1_seed37", "sweep_zone_level_3_seed37"):
        assert not re.search(excl, rid), rid


def test_only_the_retired_dirs_are_removed_before_the_build():
    rm = _line("rm -rf")
    dirs = re.findall(r"\{([^}]*)\}", rm)
    assert len(dirs) == 2 and all(d.split(",") == RETIRED for d in dirs)          # media and data, the same six; never a reused id
    assert rm.split() == ["rm", "-rf", "$SITE/media/{" + dirs[0] + "}_seed37", "$SITE/data/{" + dirs[1] + "}_seed37"]
    text = SCRIPT.read_text()
    assert text.index("rm -rf") < text.index("site build")


def test_live_checks_count_the_coffee_page_and_sweeps():
    text = SCRIPT.read_text()
    assert "media/space_coffee_machine_seed37/detail.mp4" not in text and "media/coffee_latte_seed37/detail.mp4" in text
    assert re.search(r"coffee_machine\.html.*36", text) and re.search(r"sweeps\.html.*48", text) and re.search(r"space\.html.*17", text)


def test_local_counts_gate_the_rsync():
    """The 36 / 48 / novid=0 counts are checked on the local build before anything is synced, committed or pushed (plan 3 Task 6 deferred
    minor): a short build must stop the publish, not be reported after it."""
    text = SCRIPT.read_text()
    gate = text[text.index("site check"):text.index("rsync")]
    assert "exit 1" in gate
    assert "$SITE/coffee_machine.html" in gate and "$SITE/sweeps.html" in gate and "$SITE/space.html" in gate
    assert "36" in gate and "48" in gate and "17" in gate and "novid" in gate and "54" not in gate      # 15 sets: 24 non-coffee + 24 coffee clips; 17 primitive clips


def _gate(site, env=None):
    """Run the script's gate lines (from `# gate:` to the rsync) under the script's own shell options against a site dir."""
    import os
    import subprocess
    text = SCRIPT.read_text()
    gate = text[text.index("# gate:"):text.index("rsync -a")]
    return subprocess.run(["bash", "-c", f"set -euo pipefail\nSITE={site}\n{gate}\necho GATE_PASSED"], capture_output=True, text=True, env={**os.environ, **(env or {})})


def test_gate_accepts_a_declared_number_of_unrendered_sweep_figures_only_when_told(tmp_path):
    """SWEEP_NOVID=<n> declares how many sweep figures are known to be unrendered (sets rewritten after their bake): the gate passes with
    exactly that many, and still stops without the declaration or with a different count."""
    (tmp_path / "coffee_machine.html").write_text("<video" * 36)
    (tmp_path / "space.html").write_text('<figure class="sclip">' * 17)
    (tmp_path / "sweeps.html").write_text('<figure class="sclip">' * 36 + '<figure class="sclip novid">' * 12)
    r = _gate(tmp_path)
    assert r.returncode == 1 and "novid=12 (expected 0)" in r.stdout
    r = _gate(tmp_path, {"SWEEP_NOVID": "12"})
    assert r.returncode == 0 and "GATE_PASSED" in r.stdout, r.stdout + r.stderr
    r = _gate(tmp_path, {"SWEEP_NOVID": "11"})
    assert r.returncode == 1 and "novid=12 (expected 11)" in r.stdout


def test_gate_passes_a_complete_build_and_stops_a_short_one(tmp_path):
    """A build with 36 coffee videos, 48 sweep figures, 17 primitive clips and no novid figure passes the gate (a zero grep count must not
    kill the script under `set -e -o pipefail`); one video short stops it before the rsync, so does one primitive clip not rendered."""
    (tmp_path / "coffee_machine.html").write_text("<video" * 36)
    (tmp_path / "sweeps.html").write_text('<figure class="sclip">' * 48)
    (tmp_path / "space.html").write_text('<figure class="sclip">' * 17)
    r = _gate(tmp_path)
    assert r.returncode == 0 and "GATE_PASSED" in r.stdout, r.stdout + r.stderr
    (tmp_path / "coffee_machine.html").write_text("<video" * 35)
    r = _gate(tmp_path)
    assert r.returncode == 1 and "GATE_PASSED" not in r.stdout and "videos=35" in r.stdout
    (tmp_path / "coffee_machine.html").write_text("<video" * 36)
    (tmp_path / "sweeps.html").write_text('<figure class="sclip">' * 47 + '<figure class="sclip novid">')
    r = _gate(tmp_path)
    assert r.returncode == 1 and "novid=1" in r.stdout
    (tmp_path / "sweeps.html").write_text('<figure class="sclip">' * 48)
    (tmp_path / "space.html").write_text('<figure class="sclip">' * 16 + '<figure class="sclip novid">')
    r = _gate(tmp_path)
    assert r.returncode == 1 and "clips=17" in r.stdout and "novid=1 (expected 0) — not published" in r.stdout


SQUASH = Path(__file__).resolve().parents[1] / "tools" / "squash_page_history.sh"


def test_squash_script_syntax_guards_and_dry_run():
    """tools/squash_page_history.sh (plan 3 Task 7): valid bash, the three guards, the destructive steps only after the dry-run exit, and
    --dry-run on the real page clone is read-only and reports guards + before-sizes + live snapshot."""
    import subprocess
    assert SQUASH.exists()
    assert subprocess.run(["bash", "-n", str(SQUASH)]).returncode == 0
    text = SQUASH.read_text()
    assert "set -euo pipefail" in text
    assert "status --porcelain" in text and "--abbrev-ref HEAD" in text and "rev-parse origin/main" in text and "fetch" in text
    for cmd in ("checkout --orphan squash", "branch -D main", "branch -m main", "push --force origin main", "gc --prune=now --aggressive"):
        assert cmd in text
    assert "--dry-run" in text
    out = subprocess.run(["bash", str(SQUASH), "--dry-run"], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    for key in ("GUARD clean tree", "GUARD branch main", "GUARD origin/main == HEAD", "BEFORE .git", "count-objects", "LIVE index.html md5", "LIVE external.mp4 content-length", "DRY-RUN"):
        assert key in out.stdout, key
