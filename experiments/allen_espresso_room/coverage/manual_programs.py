"""The manual's tasks as programs of the Linea station's sentences (allen_espresso_room, 2026-12-03): one program per task of
config/manual_tasks.yaml that the simulation covers, written to config/programs/manual_<task>.yaml by `build` and run through the
simulator's session on the CPU by `run` (every sentence must be accepted; the table goes to results/allen_espresso_room/tables/manual.md).

    PYTHONPATH=experiments/human_device_simulation python -m coverage.manual_programs build
    PYTHONPATH=experiments/human_device_simulation python -m coverage.manual_programs run [--only id ...]
"""
import argparse, json, pathlib, sys, time
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[3]
EXP = pathlib.Path(__file__).resolve().parents[1]
SIM = ROOT / "experiments" / "human_device_simulation"
PROGRAMS = EXP / "config" / "programs"
OUT = ROOT / "outputs" / "allen_espresso_room" / "manual"
TABLE = ROOT / "results" / "allen_espresso_room" / "tables" / "manual.md"
SCENE = "espresso_room"

OFF = {"device": {"main_on": False}}                                  # the machine dark: the main switch at 0
STANDBY = {"device": {"power": False}}                                # the main switch at 1, the display OFF
USED = {"device": {"group_dirty": True, "wand_dirty": True, "clean": {"portafilter": False, "jug": False}},
        "ledger": {"drip_tray": {"contents": {"water": 300.0}}, "portafilter": {"contents": {"grounds": 18.0}, "flags": {"puck": True}}}}

PROGRAMS_SPEC = [
    ("first_use", "Switch the machine on for the first time: the main switch to 1, T2 to start the heating, wait until it is ready", OFF, [
        "read the display",
        "turn the main switch to 1",
        "read the display",
        "press the T2 key",
        "wait until the machine is ready",
        "read the display",
        "read the brew light",
        "check the pressure gauge"]),
    ("flush_after_install", "After installation: water through the engaged portafilter for two minutes, the steam wand on for a minute, a litre of hot water", None, [
        "lock the portafilter into the group head",
        {"proc": "brew_for", "args": {"dur": "2 minutes"}},
        "unlock the portafilter",
        "swing out the steam wand",
        {"proc": "purge_wand", "args": {"dur": "1 minute"}},
        "swing in the steam wand",
        "move the soak tub under the hot water wand",
        "press the HOT WATER key",
        "wait until the soak tub holds 1000 mL of hot water for at most 80 seconds",
        "press the HOT WATER key",
        "pour everything from the soak tub into the sink",
        "move the soak tub back where it was"]),
    ("shutdown", "Switch the machine off: T3 and T2 together put the display on OFF; for servicing the main switch goes to 0", None, [
        "press the T3 and T2 keys together",
        "read the display",
        "turn the main switch to 0",
        "read the display"]),
    ("long_idle", "Before a long idle period: the machine off and the main switch to 0 (the water tap and the plug are off-scene)", None, [
        "press the T3 and T2 keys together",
        "turn the main switch to 0",
        "read the display"]),
    ("espresso_ee", "Brew a double espresso on the EE: grind, tamp, lock in, the BREW switch on and off at 60 mL", None, [
        "move the portafilter into the grinder fork",
        "grind",
        "wait until the grinder stops",
        "move the portafilter back where it was",
        "tamp the grounds firmly",
        "lock the portafilter into the group head",
        "move the cup under the group head",
        "press the BREW switch",
        "check the pressure gauge",
        "wait until the cup holds 60 mL of espresso",
        "press the BREW switch",
        "serve the cup",
        "unlock the portafilter",
        {"proc": "knock_out"}]),
    ("warm_portafilter", "Heat the filter holder: lock it in, the switch in the brewing position for 45 seconds, off, then wait", None, [
        "check the pressure gauge",
        "lock the portafilter into the group head",
        {"proc": "brew_for", "args": {"dur": "45 seconds"}},
        "wait 2 minutes",
        "unlock the portafilter"]),
    ("grind_adjust", "Find the grind: a shot runs too fast, the collar goes finer, the next shot is in range", None, [
        "set the grind size to 12",
        "move the portafilter into the grinder fork",
        "grind",
        "wait until the grinder stops",
        "move the portafilter back where it was",
        "tamp the grounds firmly",
        "lock the portafilter into the group head",
        "move the cup under the group head",
        {"proc": "brew_to", "args": {"cup": "the cup", "qty": "60 mL"}},
        "unlock the portafilter",
        {"proc": "knock_out"},
        "pour everything from the cup into the sink",
        "move the cup back where it was",
        "set the grind size to 8",
        "move the portafilter into the grinder fork",
        "grind",
        "wait until the grinder stops",
        "move the portafilter back where it was",
        "tamp the grounds firmly",
        "lock the portafilter into the group head",
        "move the cup under the group head",
        {"proc": "brew_to", "args": {"cup": "the cup", "qty": "60 mL"}},
        "unlock the portafilter"]),
    ("steam_milk", "Steam the milk for a cappuccino: purge the wand, foam the milk to 65 °C, purge again, wipe the wand", None, [
        "pour 150 mL of milk from the milk carton into the jug",
        "swing out the steam wand",
        {"proc": "purge_wand", "args": {"dur": "2 seconds"}},
        "move the jug under the steam wand",
        "turn the steam knob to open",
        "wait until the milk reaches 65 °C",
        "turn the steam knob to closed",
        "move the jug beside the machine",
        {"proc": "purge_wand", "args": {"dur": "2 seconds"}},
        {"proc": "wipe_wand"}]),
    ("cappuccino", "A cappuccino: a double shot into the mug, thick foam steamed, the milk poured on the espresso, served", {"variants": {"cup": "latte_mug"}}, [
        "move the portafilter into the grinder fork",
        "grind",
        "wait until the grinder stops",
        "move the portafilter back where it was",
        "tamp the grounds firmly",
        "lock the portafilter into the group head",
        "move the latte mug under the group head",
        {"proc": "brew_to", "args": {"cup": "the latte mug", "qty": "60 mL"}},
        "pour 150 mL of milk from the milk carton into the jug",
        "swing out the steam wand",
        {"proc": "purge_wand", "args": {"dur": "2 seconds"}},
        "move the jug under the steam wand",
        "turn the steam knob to open",
        "wait until the milk is thick foam",
        "turn the steam knob to closed",
        "move the jug beside the machine",
        {"proc": "purge_wand", "args": {"dur": "2 seconds"}},
        {"proc": "wipe_wand"},
        "pour 120 mL of milk from the jug into the latte mug",
        "serve the latte mug",
        "unlock the portafilter",
        {"proc": "knock_out"}]),
    ("hot_water_tea", "Hot water for tea: the mug under the hot water wand, the HOT WATER key on and off at 200 mL", {"variants": {"cup": "latte_mug"}}, [
        {"proc": "hot_water", "args": {"cup": "the latte mug", "qty": "200 mL"}},
        "serve the latte mug"]),
    ("backflush", "Backflush the group: powder in the blind filter, the portafilter locked in, three 15 s runs until the water is clear, then a rinse through the normal basket", USED, [
        {"proc": "knock_out"},
        {"proc": "blind_filter_in"},
        "unlock the portafilter",
        "pour 3 g of detergent from the detergent into the portafilter",
        "lock the portafilter into the group head",
        {"proc": "backflush_run", "args": {"dur": "15 seconds"}, "times": 3},
        {"proc": "blind_filter_out"},
        "lock the portafilter into the group head",
        {"proc": "brew_for", "args": {"dur": "5 seconds"}},
        "unlock the portafilter"]),
    ("clean_filters", "Soak the basket and the portafilter in hot water with cleaning powder for 30 minutes, rinse, run water through the group, pull a shot to clear the taste", USED, [
        {"proc": "knock_out"},
        "move the soak tub under the hot water wand",
        "press the HOT WATER key",
        "wait until the soak tub holds 500 mL of hot water for at most 40 seconds",
        "press the HOT WATER key",
        "move the soak tub back where it was",
        "pour 10 g of detergent from the detergent into the soak tub",
        "move the 2 cup basket on the top deck",
        "soak the 2 cup basket in the soak tub for 30 minutes",
        "soak the portafilter in the soak tub for 30 minutes",
        "wait 30 minutes",
        "move the portafilter back where it was",
        "move the 2 cup basket on the top deck",
        "wash the portafilter in the sink",
        "wash the 2 cup basket",
        "move the 2 cup basket into the basket holder",
        "pour everything from the soak tub into the sink",
        "move the soak tub back where it was",
        "lock the portafilter into the group head",
        {"proc": "brew_for", "args": {"dur": "5 seconds"}},
        "unlock the portafilter"]),
    ("clean_drain_tray", "Every night: the grill off, the drain tray out and emptied, the tray and the well cleaned, back in", USED, [
        "open the drain grill",
        "wash the drain grill",
        "slide out the drip tray",
        "pour everything from the drip tray into the sink",
        "wash the drip tray",
        "wipe the drain well",
        "slide in the drip tray",
        "close the drain grill"]),
    ("clean_body", "Wipe the stainless steel body and the counter with the soft cloth", None, [
        "wipe the machine",
        "wipe down the counter"]),
    ("clean_nozzles", "After steaming: wipe the steam nozzle with the cloth and give a short burst of steam; wipe the hot water nozzle", USED, [
        "wipe the steam wand with the cloth",
        "swing out the steam wand",
        {"proc": "purge_wand", "args": {"dur": "1 second"}},
        "swing in the steam wand",
        "wipe the hot water wand"]),
    ("idle_flush", "After more than eight hours idle: two minutes of water through the group, a minute of steam, a litre of hot water", None, [
        "lock the portafilter into the group head",
        {"proc": "brew_for", "args": {"dur": "2 minutes"}},
        "unlock the portafilter",
        "swing out the steam wand",
        {"proc": "purge_wand", "args": {"dur": "1 minute"}},
        "swing in the steam wand",
        "move the soak tub under the hot water wand",
        "press the HOT WATER key",
        "wait until the soak tub holds 1000 mL of hot water for at most 80 seconds",
        "press the HOT WATER key",
        "pour everything from the soak tub into the sink",
        "move the soak tub back where it was"]),
    ("check_pump_pressure", "Read the pump pressure on the gauge while a shot runs", {"ledger": {"portafilter": {"contents": {"grounds": 18.0}}}, "device": {"tamped_kpa": 15}}, [
        "lock the portafilter into the group head",
        "move the cup under the group head",
        "press the BREW switch",
        "wait 8 seconds",
        "check the pressure gauge",
        "wait until the cup holds 60 mL of espresso",
        "press the BREW switch",
        "check the pressure gauge",
        "unlock the portafilter"]),
    ("set_coffee_temperature", "The barista menu: T3 held, T2 twice to tC, T3, the temperature up two steps with T2, T3 to accept, on to End and out", None, [
        "hold the T3 key for 3 seconds",
        "read the display",
        "press the T2 key twice",
        "press the T3 key",
        "press the T2 key twice",
        "read the display",
        "press the T3 key",
        "press the T2 key twice",
        "read the display",
        "press the T3 key",
        "read the display"]),
    ("coffee_boiler_enable", "The barista menu's Cb page: T3 held, T2 to Cb, T3 shows on, T1 turns it oFF and T2 back on, T3 confirms, on to End", None, [
        "hold the T3 key for 3 seconds",
        "press the T2 key",
        "press the T3 key",
        "read the display",
        "press the T1 key",
        "read the display",
        "press the T2 key",
        "press the T3 key",
        "press the T2 key 3 times",
        "press the T3 key",
        "read the display"]),
    ("app_connect", "The barista menu's AP page: T3 held, T2 three times to AP, T3 shows oFF, T2 turns it on, T3 confirms, T2 to End, T3 out", None, [
        "hold the T3 key for 3 seconds",
        "press the T2 key 3 times",
        "press the T3 key",
        "read the display",
        "press the T2 key",
        "read the display",
        "press the T3 key",
        "press the T2 key",
        "press the T3 key",
        "read the display"]),
]


def build():
    PROGRAMS.mkdir(parents=True, exist_ok=True)
    tasks = {t["id"] for t in yaml.safe_load((EXP / "config" / "manual_tasks.yaml").read_text())["tasks"]}
    for tid, goal, start, actions in PROGRAMS_SPEC:
        assert tid in tasks, tid
        doc = {"program_id": f"manual_{tid}", "scene": SCENE, "seed": 37, "goal": goal, "manual_task": tid}
        if start:
            doc["start_state"] = start
        doc["actions"] = actions
        path = PROGRAMS / f"manual_{tid}.yaml"
        head = (f"# allen_espresso_room: the manual's task `{tid}` (config/manual_tasks.yaml) as a program of config/families/linea_classic.yaml sentences\n"
                f"# and config/procedures/linea_classic.yaml procedures. Generated by coverage/manual_programs.py build; edit the spec there.\n")
        path.write_text(head + yaml.safe_dump(doc, sort_keys=False, width=150, allow_unicode=True))
    print(f"wrote {len(PROGRAMS_SPEC)} programs to {PROGRAMS}")


def run(only=None):
    sys.path.insert(0, str(SIM))
    from device_video.semantic.program import load_program, session_for
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for tid, goal, start, actions in PROGRAMS_SPEC:
        if only and tid not in only:
            continue
        path = PROGRAMS / f"manual_{tid}.yaml"
        t0 = time.time()
        prog = load_program(path)
        try:
            s = session_for(prog)                                        # runs every (procedure-expanded) sentence of the program
        except Exception as e:                                           # a crash is reported like a refusal of the whole program
            print(f"{tid:<24} CRASH {type(e).__name__}: {str(e)[:150]}", flush=True)
            rows.append((tid, 0, len(prog["actions"]), [("(crash)", f"{type(e).__name__}: {e}")]))
            continue
        fbs = [{"status": "ok" if r.status != "rejected" else "rejected", "message": r.feedback, "text": r.text} for r in s.results]
        ok = sum(1 for f in fbs if f["status"] == "ok")
        rej = [(f["text"], f["message"]) for f in fbs if f["status"] != "ok"]
        (OUT / f"{tid}.json").write_text(json.dumps({"program": prog["program_id"], "accepted": ok, "total": len(fbs), "rejected": rej,
                                                      "state": s.logic.state_fields(), "seconds": round(time.time() - t0, 1)}, indent=1, default=str))
        rows.append((tid, ok, len(fbs), rej))
        print(f"{tid:<24} {ok}/{len(fbs)} accepted {'' if not rej else '| first refusal: ' + rej[0][0][:50] + ' -> ' + rej[0][1][:110]}", flush=True)
    TABLE.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# The manual's tasks as programs (allen_espresso_room)", "", "| task | sentences accepted | refusals |", "|---|---|---|"]
    for tid, ok, n, rej in rows:
        lines.append(f"| {tid} | {ok} / {n} | {'; '.join(a + ' → ' + m for a, m in rej) if rej else '—'} |")
    TABLE.write_text("\n".join(lines) + "\n")
    print(f"table: {TABLE}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "run"])
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    build() if a.cmd == "build" else run(a.only)


if __name__ == "__main__":
    main()
