"""CLI and SLURM scripts (Task 11)."""
import re
from pathlib import Path

from userloop import cli

ROOT = Path(__file__).resolve().parents[3]
SLURM = {"smoke": ROOT / "submit_jobs" / "coffee_user_simulation_smoke.slurm", "rollout": ROOT / "submit_jobs" / "coffee_user_simulation_rollout.slurm",
         "demo": ROOT / "submit_jobs" / "coffee_user_simulation_demo_render.slurm"}


def test_run_args_round_trip():
    a = cli.parse_args(["run", "--case", "latte_v1", "--persona", "classic_novice", "--seed", "41", "--device", "CPU", "--latency", "measured", "--resume", "--no-events"])
    assert (a.cmd, a.case, a.persona, a.seed, a.device, a.latency, a.resume, a.no_events) == ("run", "latte_v1", "classic_novice", 41, "CPU", "measured", True, True)
    d = cli.parse_args(["run", "--case", "latte_v1", "--persona", "baseline", "--dry-run", "6"])
    assert d.dry_run == 6 and d.seed == 37 and d.device == "GPU" and d.latency == "fixed" and d.out is None
    s = cli.parse_args(["smoke-render", "--run", "coffee_latte_seed37", "--view", "ego", "--frames", "10", "--device", "CPU"])
    assert (s.cmd, s.run, s.view, s.frames, s.device) == ("smoke-render", "coffee_latte_seed37", "ego", 10, "CPU")
    assert cli.parse_args(["tref", "--case", "latte_v1"]).cmd == "tref"
    assert cli.episode_id("latte_v1", "baseline", 37) == "latte_v1-baseline-s37"


def test_slurm_scripts_follow_the_cluster_rules():
    for name, p in SLURM.items():
        txt = p.read_text()
        assert "#SBATCH --output=slurm_logs/%x-%A_%a.out" in txt or "#SBATCH --output=slurm_logs/%x-%j.out" in txt, name
        assert "mkdir -p slurm_logs" in txt and "nproc" not in txt and "PYTHONPATH=" in txt and "OPENBLAS_NUM_THREADS=$SLURM_CPUS_PER_TASK" in txt, name
    assert "--partition=gpu-h200-mig" in SLURM["smoke"].read_text() and "--qos=debug" in SLURM["smoke"].read_text() and "--time=00:20:00" in SLURM["smoke"].read_text()
    r = SLURM["rollout"].read_text()
    assert "--partition=gpu-h200-mig" in r and "--qos=normal" in r and "--time=02:00:00" in r and "--gpus=1" in r and "--cpus-per-task=2" in r and "--mem=16G" in r and "EPISODES" in r and "--resume" in r
    d = SLURM["demo"].read_text()
    assert "--partition=gpu-h200" in d and "gpu-h200-mig" not in d and "--profile demo" in d and "--views external,ego" in d and "--time=03:00:00" in d and "--cpus-per-task=4" in d
