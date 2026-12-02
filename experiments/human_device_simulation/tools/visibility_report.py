"""visibility_report.py <run_id> ... [--out report.md]
For every baked run: every step that carries a `level` event (a fill rising / falling) or moves a part (pull / push / rotate) is
probed at its end (frac 1.0) in the effect close-up view with tools/check_frames.py --visibility <subject>, where the subject is
the level event's fill mesh or the part's objects; the rows go to outputs/human_device_simulation/checks/visibility_<date>.md
(run · step · subject · px · ratio · ok / FAIL: ≥ MIN_PX unoccluded pixels and ≥ BAR of them visible). Run inside a MIG job (Blender CPU renders).
A level event that changes nothing (the settle step's start levels) is skipped."""
import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP))
from device_video.visibility import BAR, MIN_PX, passes  # noqa: E402
RUNS = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/runs")
CHECKS = Path("/gpfs/projects/embodied3d/jianxu/interactive_model/outputs/human_device_simulation/checks")
PY = "/gpfs/projects/embodied3d/jianxu/conda/envs/human_device/bin/python"
PART_OBJECTS = {"steam_wand": "steam_wand.", "drip_tray": "drip_tray.", "water_tank": "water_tank.body",     # the hopper lid is a prop since plan 2 Task 4
                "gauge_needle": "gauge_needle."}                 # plan 3 polish: dev.coffee_machine.gauge_needle.{needle,hub} (the backflush effect)
EFFECT_SUBJECT = {"gauge_needle": "gauge_face"}                  # a part moved by an `effect` event (no hand): probed where the camera frames it


HANDS_OFF = ("pull", "push", "rotate", "pour", "pick_place", "use_tool", "handle_prop")   # the hand is still on the subject at the step's end
FILL_OWNER = {"fx_jug_fill": "jug", "fx_cup_fill": "cup", "fx_glass_fill": "glass", "fx_water_pitcher_fill": "water_pitcher",
              "fx_tank_fill": "water_tank", "fx_hopper_fill": "hopper",
              "fx_glass_cup_fill": "glass_cup", "fx_portafilter_grounds": "portafilter",                                          # plan 2 Task 4
              "fx_dosing_cup_grounds": "dosing_cup"}                                                                              # plan 3 polish
PLACES_OF = {"cup": ("cup_place", "hot_water_place", "jug_place", "scale_place"), "glass": ("cup_place", "hot_water_place", "jug_place", "scale_place", "deck_place"),
             "portafilter": ("cradle_rest", "tamp_on_basket"),                            # plan 3: the grind at the grinder cradle, the tamp on the basket at home
             "glass_cup": ("cup_place", "hot_water_place", "jug_place", "scale_place"),
             "jug": ("jug_place", "hot_water_place", "scale_place"),
             "water_tank": ("tank_fill", "tank_handle"), "hopper": ("hopper_fill", "hopper_seat"), "water_pitcher": (),
             "dosing_cup": ("scale_place",)}                                # plan 3 polish ruling: the grind at the cradle is enclosed by the grinder housing — probed on the scale only


def riders_shown(events, carries, frame, fps):
    """The caps a fill carries (`carries`: the jug's foam, a cup's crema / milk / rosetta) that are shown at `frame`, by the
    state_fx events up to it (device_video.fx.state_fx_keys: shown from its event's frame until the next event of its group or a
    clear). The visible effect of a level is the column with its cap: the foam covers the steamed milk seen from above."""
    from device_video.fx import group_of
    ev = sorted((e for e in events if e.get("type") == "state_fx" and int(round(float(e["t"]) * fps)) <= frame),
                key=lambda e: (float(e["t"]), 0 if "clear" in e else 1))
    shown = {}
    for e in ev:
        if "clear" in e:
            if shown.get(group_of(e["clear"])) == e["clear"]:
                del shown[group_of(e["clear"])]
        else:
            shown[e.get("group") or group_of(e["id"])] = e["id"]
    return [c for c in carries if shown.get(group_of(c)) == c]


def fill_is_subject(fill_id, subject):
    """A level event is probed only when the step's camera subject is that container (its home or a place it can stand at):
    the tank draining during a shot or the hopper emptying while the camera watches the cradle are not visible effects of that step."""
    owner = FILL_OWNER.get(fill_id)
    if owner is None or not subject:
        return False
    return subject == f"prop_home.{owner}" or subject in PLACES_OF.get(owner, ())


def effect_is_subject(effect_id, subject):
    """An `effect` event that moves a part (the pressure needle) is probed only when the step's camera subject frames that part:
    the needle rising during a shot framed at the cup is not that step's visible effect; backflush's idle chunks at the gauge are."""
    return effect_id in EFFECT_SUBJECT and subject == EFFECT_SUBJECT[effect_id]


def probe_step(steps, i):
    """The step whose end is "after lift-off" for steps[i]: the next retreat of the same hand, else its next release, else itself.
    When the hand goes on to another subject before it retreats (the grind-size dial, then straight to the grind-amount dial; the
    tank pushed in, then the brew button), the camera has left steps[i]'s subject by that retreat: the probe is the release
    before that next action. A re-grip of the same subject (a two-turn dial) keeps looking for the retreat. With no release before the
    next subject the hand is still on steps[i]'s subject at its end: the after-lift-off search (the next retreat, else the next release)."""
    s = steps[i]
    if s["action"] not in HANDS_OFF:
        return s["id"]
    last_release = None
    for n in steps[i + 1:]:
        if n.get("hand") != s.get("hand"):
            continue
        if n["action"] == "retreat":
            return n["id"]
        if n["action"] == "release":
            last_release = n["id"]
            continue
        if n.get("subject") != s.get("subject"):
            if last_release:
                return last_release
            break
    for n in steps[i + 1:]:
        if n["action"] == "retreat" and n.get("hand") == s.get("hand"):
            return n["id"]
    for n in steps[i + 1:]:
        if n["action"] == "release" and n.get("hand") == s.get("hand"):
            return n["id"]
    return s["id"]


def probes_for(run_id):
    """[(step id, probe step id, subject substring, kind)] — one probe per continuous step of the run, taken at the end of the
    step where the hand has lifted off (the retreat / release that follows a pour or a part motion)."""
    meta = json.loads((RUNS / run_id / "targets.json").read_text())
    steps = [e for e in meta["events"] if e.get("type") == "step"]
    fps = json.loads((RUNS / run_id / "manifest.json").read_text())["timing"]["fps"]
    seq_path = RUNS / run_id / "sequence.yaml"                      # subjects live on the sequence's steps (older bakes lack them on the events)
    if seq_path.exists():
        import yaml
        subjects = {st["id"]: (st.get("subject"), st.get("subject_kind")) for st in yaml.safe_load(seq_path.read_text())["steps"]}
        for e in steps:
            if not e.get("subject") and subjects.get(e["id"], (None,))[0]:
                e["subject"], e["subject_kind"] = subjects[e["id"]]
    levels = [e for e in meta["events"] if e.get("type") == "level" and float(e["t1"]) > float(e["t0"]) + 1e-9 and abs(float(e["v1"]) - float(e["v0"])) > 1e-9]
    out = []
    for i, s in enumerate(steps):
        if s["action"] in ("pull", "push", "rotate") and s.get("part"):
            part = s["part"]
            out.append((s["id"], probe_step(steps, i), PART_OBJECTS.get(part, part + "."), "part"))
        inside = [lv for lv in levels if s["t_start"] - 1e-6 <= lv["t0"] and lv["t1"] <= s["t_end"] + 1e-6]
        for lv in inside:
            if fill_is_subject(lv["id"], s.get("subject")):
                psid = probe_step(steps, i)
                pframe = int(round(float(next(e for e in steps if e["id"] == psid)["t_end"]) * fps))
                riders = riders_shown(meta["events"], lv.get("carries") or [], pframe, fps)
                out.append((s["id"], psid, "+".join([lv["id"], *riders]), "level"))
        for ef in meta["events"]:
            if (ef.get("type") == "effect" and effect_is_subject(ef["id"], s.get("subject"))
                    and s["t_start"] - 1e-6 <= float(ef["t_start"]) and float(ef["t_end"]) <= s["t_end"] + 1e-6):
                out.append((s["id"], probe_step(steps, i), PART_OBJECTS[ef["id"]], "effect"))
    seen, uniq = set(), []
    for row in out:
        if (row[0], row[2]) not in seen:
            uniq.append(row); seen.add((row[0], row[2]))
    return collapse_runs(uniq)


def collapse_runs(rows):
    """Consecutive `level` rows of one fill (an espresso shot's wait chunks, each with its own level event) are one effect, probed
    once at the end of the last chunk — as a pour is probed after its hold, not at an intermediate level; so are consecutive
    `effect` chunks of one part (backflush's needle at the gauge). Any other row in between (another subject, a part motion)
    ends the run. Rows are (step id, probe step id, subject, kind)."""
    out = []
    for row in rows:
        chunk = row[3] in ("level", "effect") and row[1] == row[0]                       # a wait chunk is probed at its own end
        prev_chunk = bool(out) and out[-1][3] == row[3] and out[-1][1] == out[-1][0].split(" … ")[-1]
        if chunk and prev_chunk and out[-1][2].split("+")[0] == row[2].split("+")[0]:     # one fill (its caps may appear on the way: the last chunk's count)
            out[-1] = (f"{out[-1][0].split(' … ')[0]} … {row[0]}", row[1], row[2], row[3])
        else:
            out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out")
    ap.add_argument("--view", default="detail")
    a = ap.parse_args()
    date = datetime.date.today().isoformat()
    out = Path(a.out) if a.out else CHECKS / f"visibility_{date}.md"
    rows = []
    for run_id in a.runs:
        probes = probes_for(run_id)
        if not probes:
            print(f"{run_id}: no continuous step", flush=True)
            continue
        for sid, psid, subject, kind in probes:
            cmd = [PY, str(EXP / "tools" / "check_frames.py"), run_id, "--visibility", subject, f"{psid}:{a.view}:1.0"]
            res = subprocess.run(cmd, cwd=EXP, capture_output=True, text=True)
            line = (res.stdout.strip().splitlines() or [res.stderr.strip()[-300:]])[-1]
            print(line, flush=True)
            row = None
            if "visibility=" in line:                                  # "visibility=0.57 (114/201 px, reason)"
                tail = line.split("visibility=")[1]
                ratio = float(tail.split(" ")[0])
                px = tail.split("(")[1].split(" px")[0]
                reason = tail.split(" px")[1].strip(", )") if "px," in tail else None
                row = {"ratio": ratio, "visible_px": int(px.split("/")[0]), "unoccluded_px": int(px.split("/")[1]), "reason": reason or None}
            rows.append((run_id, f"{sid} → {psid}" if psid != sid else sid, kind, subject, row))
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# Visibility of continuous effects in the {a.view} view ({date})", "",
             f"px = subject pixels with the body and held tools hidden (at least {MIN_PX}); ratio = subject pixels visible ÷ px (at least {BAR:.2f}); both at the step's end.", "",
             "| run | step | kind | subject | px | ratio | result |", "|---|---|---|---|---|---|---|"]
    n_fail = 0
    for run_id, sid, kind, subject, row in rows:
        ok, why = passes(row) if row else (False, "no probe")
        n_fail += 0 if ok else 1
        px = "—" if row is None else str(row["unoccluded_px"])
        ratio = "—" if row is None else f"{row['ratio']:.2f}"
        lines.append(f"| {run_id} | {sid} | {kind} | {subject} | {px} | {ratio} | {'ok' if ok else 'FAIL: ' + why} |")
    lines += ["", f"{len(rows) - n_fail}/{len(rows)} rows pass."]
    out.write_text("\n".join(lines) + "\n")
    print(f"wrote {out}: {len(rows) - n_fail}/{len(rows)} pass")
    sys.exit(0 if n_fail == 0 else 1)


if __name__ == "__main__":
    main()
