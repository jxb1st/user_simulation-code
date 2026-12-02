"""Checks on the kinematic hand proxies exported by blender/bake_targets.py (spec: sample times = index / rate;
the realized fingertip must follow the authored goal during holds; bounded speed)."""
import json
from pathlib import Path

import numpy as np

TIP_HOLD_TOL_M = 0.002
MAX_TIP_SPEED_M_S = 3.0


def hold_windows(events):
    """[(t0, t1, hand)] where that hand's index fingertip must sit on its goal: press holds and the settle tail of pregrasp."""
    out = []
    for e in events:
        if e.get("type") != "step":
            continue
        # only grips whose contact point IS the index fingertip can be checked against the index-tip goal
        if e.get("grip", "index_point") != "index_point":
            continue
        hand = e.get("hand") or "right"
        if e.get("action") == "press" and e.get("t_hold_start") is not None:
            out.append((float(e["t_hold_start"]), float(e["t_end"]), hand))
        elif e.get("action") == "pregrasp" and float(e.get("settle_s", 0.0)) > 0:
            out.append((round(float(e["t_end"]) - float(e["settle_s"]), 6), float(e["t_end"]), hand))
    return out


def check(data, hold_windows):
    t = np.asarray(data["t"], dtype=float)
    hz = float(data["control_hz"])
    goal = np.asarray(data["fingertip_goal"], dtype=float)
    tip = np.asarray(data["index_tip"], dtype=float)
    err = np.linalg.norm(tip - goal, axis=1)
    expected_t = np.arange(len(t)) / hz
    ts_ok = bool(np.allclose(t, expected_t, atol=1e-6))
    tips = {"right": (tip, goal)}
    if "index_tip_L" in data and "fingertip_goal_L" in data:
        tips["left"] = (np.asarray(data["index_tip_L"], dtype=float), np.asarray(data["fingertip_goal_L"], dtype=float))
    hold_mask = np.zeros(len(t), dtype=bool)
    hold_err = None
    for t0, t1, hand in hold_windows:
        if hand not in tips:
            raise KeyError(f"proxies carry no {hand}-hand fingertip record; re-bake the targets with the current bake_targets.py")
        m = (expected_t >= t0 - 1e-9) & (expected_t <= t1 + 1e-9)
        hold_mask |= m
        if m.any():
            e_hand = float(np.linalg.norm(tips[hand][0][m] - tips[hand][1][m], axis=1).max())
            hold_err = e_hand if hold_err is None else max(hold_err, e_hand)
    speed = np.linalg.norm(np.diff(tip, axis=0), axis=1) * hz
    wrist_err = float(np.linalg.norm(np.asarray(data["wrist_pos"]) - np.asarray(data["hand_target_goal"]), axis=1).max())
    if "wrist_pos_L" not in data or "hand_target_goal_L" not in data:   # left wrist (2026-10-18): a left arm at its reach limit used to go unnoticed
        raise KeyError("proxies carry no left-wrist record (wrist_pos_L / hand_target_goal_L); re-bake the targets with the current bake_targets.py")
    wrist_err_L = float(np.linalg.norm(np.asarray(data["wrist_pos_L"]) - np.asarray(data["hand_target_goal_L"]), axis=1).max())
    checks = {"timestamps_are_index_over_hz": ts_ok,
              # no hold window (a sequence without presses) means nothing to compare: the check is N/A, not a failure
              "tip_matches_goal_in_holds": hold_err is None or hold_err <= TIP_HOLD_TOL_M,
              "bounded_speed": bool(speed.max() <= MAX_TIP_SPEED_M_S),
              "wrist_tracks_target": wrist_err <= 0.005 and wrist_err_L <= 0.005}
    return {"checks": checks, "ok": all(checks.values()), "samples": int(len(t)), "control_hz": hz,
            "tip_error_mean_m": float(err.mean()), "tip_error_max_m": float(err.max()),
            "tip_error_hold_max_m": hold_err, "hold_windows": [list(w) for w in hold_windows],
            "hold_samples": int(hold_mask.sum()), "max_tip_speed_m_s": float(speed.max()),
            "wrist_error_max_m": wrist_err, "wrist_error_max_L_m": wrist_err_L, "tolerances": {"tip_hold_m": TIP_HOLD_TOL_M, "max_tip_speed_m_s": MAX_TIP_SPEED_M_S}}


def check_main(proxies_path, targets_prefix, out_json) -> int:
    data = np.load(proxies_path)
    events = json.loads(Path(targets_prefix).with_suffix(".json").read_text())["events"]
    rep = check(data, hold_windows(events))
    Path(out_json).write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: rep[k] for k in ("ok", "checks", "tip_error_hold_max_m", "tip_error_max_m", "max_tip_speed_m_s")}, indent=1))
    return 0 if rep["ok"] else 1
