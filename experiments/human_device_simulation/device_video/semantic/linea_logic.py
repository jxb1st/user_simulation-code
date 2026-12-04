"""The Linea Classic S station's logic (allen_espresso_room, 2026-12-03; design claude_tasks/allen_espresso_room/plans/2026-12-03-allen-espresso-room-design.md):
CoffeeMachineLogic with the Breville's panel replaced by the Linea's — the main switch (0 / 1), the T1 / T2 / T3 keypad (T2 starts
the heating, T3 + T2 together switch the machine OFF, T3 held 3 s opens the barista menu: T2 / T1 step PrG → tC → CLk → End, T3
enters a page, T1 / T2 change the coffee boiler temperature by 0.5 °C), the BREW switch (a toggle: the pump runs until it is pressed
again), the HOT WATER key (a toggle), the half-turn steam knob, the two-scale gauge and the 7-segment display — and the plumbed-in
water line in place of the tank, the blind filter as a basket, the cleaning powder, the soaking container, the lift-off drain grill.
The ledger, fills, waits, pours, steam, grinding, washing and soaking are the base class's (rates and bands unchanged)."""
import re

from device_video.semantic.device_logic import CoffeeMachineLogic


class LineaClassicLogic(CoffeeMachineLogic):
    WATER_ROW = "water_line"                                              # plumbed in: the pump draws from an unbounded row
    LOOK_IDLE, LOOK_PROGRAM = "display_face", "btn_t3_face"
    COFFEE_C_DEFAULT, COFFEE_C_RANGE, COFFEE_C_STEP = 93.5, (85.0, 100.0), 0.5   # the manual's default coffee boiler temperature (94.5 °C in the
    MENU = ("PrG", "Cb", "tC", "AP", "End")                               # technical menu; the quick start guide shows 93.5 on the display)
    MENU_BOOL = {"Cb": "coffee_boiler", "AP": "app"}                      # pages that toggle on / oFF (the coffee boiler enable, the app connection)
    MENU_HOLD_S = 3.0                                                     # T3 held this long opens the barista menu
    BLIND_SOAP_RUNS = 3                                                   # blind runs with powder in the filter until the water comes out clear
    STEAM_OPEN_RAD = 0.3                                                  # the knob past this is open
    STEAM_KNOB_OPEN_RAD, MAIN_SWITCH_SWEEP = 1.57, 1.22                   # "open" = a quarter turn here (the real valve opens in a half turn); "0" = -1.22 rad
    BOILER_C_COLD = 20.0                                                  # the display climbs from here to the set temperature over HEAT_S after T2
    WAND_AXIS = [0.2588, 0.0, 0.9659]                                     # up the steam wand at rest: 15° from vertical, leaning away from the machine
    WASH_PART_SITES = {"drip_tray": ("tray_lip", {"above_m": 0.012}), "drain_grill": ("grill_handle", {"above_m": 0.0, "shift_xy_m": [0.0, 0.05]})}
    LEDGER_SPEC = {
        "hopper": {"unit": "g", "capacity": 250.0, "start": {"beans": 120.0}},
        "portafilter": {"unit": "g", "capacity": 22.0, "start": {}, "flags": {"tamped": False, "locked": False, "puck": False}},
        "cup": {"unit": "mL", "capacity": 200.0, "start": {}, "flags": {"crema": False}},
        "latte_mug": {"unit": "mL", "capacity": 320.0, "start": {}, "flags": {"crema": False}},
        "takeaway_cup": {"unit": "mL", "capacity": 350.0, "start": {}, "flags": {"crema": False}},
        "jug": {"unit": "mL", "capacity": 350.0, "start": {}, "flags": {"foamed": False}},
        "water_line": {"unit": "mL", "capacity": 1e9, "start": {"water": 1e9}},
        "drip_tray": {"unit": "mL", "capacity": 500.0, "start": {}},
        "knock_box": {"unit": "puck", "capacity": 20.0, "start": {}},
        "bean_bag": {"unit": "g", "capacity": 500.0, "start": {"beans": 250.0}},
        "milk_carton": {"unit": "mL", "capacity": 1000.0, "start": {"milk": 1000.0}},
        "sink": {"unit": "mL", "capacity": 1e6, "start": {}},
        "detergent": {"unit": "g", "capacity": 500.0, "start": {"detergent": 500.0}},
        "soak_tub": {"unit": "mL", "capacity": 1000.0, "start": {}},
    }
    PLACE_CONTAINER = {"hopper_fill": "hopper"}
    FILL = {"cup": "fx_cup_fill", "jug": "fx_jug_fill", "hopper": "fx_hopper_fill", "latte_mug": "fx_latte_mug_fill", "takeaway_cup": "fx_takeaway_cup_fill",
            "portafilter": "fx_portafilter_grounds", "drip_tray": "fx_tray_fill", "soak_tub": "fx_soak_tub_fill"}
    CARRIES = {"jug": ["fx_jug_foam"], "cup": ["fx_cup_crema", "fx_cup_milk", "fx_cup_foam_thick"],
               "latte_mug": ["fx_latte_mug_crema", "fx_latte_mug_milk", "fx_latte_mug_foam_thick"],
               "takeaway_cup": ["fx_takeaway_cup_crema", "fx_takeaway_cup_milk", "fx_takeaway_cup_foam_thick"]}
    CONTAINER_WORDS = {"hopper": "the hopper", "water_line": "the water line", "drip_tray": "the drip tray"}
    display_ids = ("display",)
    CUPS = ("cup", "latte_mug", "takeaway_cup")
    CLEANABLE = ("portafilter", "jug") + CUPS
    WIPED = ("drip_tray", "machine", "counter", "portafilter", "group_head", "hot_water_wand", "drain_well", "drain_grill")
    BASKETS = {"basket_single_2": ("single", 2), "blind_filter": ("blind", 2)}
    BASKET_HOME = "basket_single_2"
    NOMINAL_G = {1: 10.0, 2: 18.0}
    WASH_PARTS = ("drip_tray", "drain_grill")
    WASH_PROPS = ("portafilter", "jug", "cup", "latte_mug", "takeaway_cup", "basket_single_2", "blind_filter", "soak_tub", "grinder_brush", "hopper_lid", "hopper")
    SOAKABLE = ("basket_single_2", "blind_filter", "portafilter")
    SOAK_IN = {"soak_tub": "soak_tub_in", "sink": "sink_in"}
    SOAK_WATER_ML = {"soak_tub": 300.0, "sink": 200.0}
    SOAK_NEED_S = {}
    SOAK_DEFAULT_S = 1800.0                                               # the manual: about 30 minutes in the hot solution
    EMPTIED = ("drip_tray", "knock_box", "jug", "soak_tub") + CUPS
    STATE_FX_OWNERS = ("device", "steam_wand", "burr")
    CYCLES = {}
    PANEL_KEYS = ("brew", "hot water")
    START_FIELDS = {"power": "bool", "main_on": "bool", "heating": "bool", "coffee_c": "number", "group_dirty": "bool", "wand_dirty": "bool",
                    "tamped_kpa": "number", "distributed": "bool", "grinder_clean": "bool", "warm": "cups", "clean": "clean", "roast": "roast",
                    "wand_tip_on": "bool", "hot_water_on": "bool"}
    START_DERIVED = {"tray_ml": "ledger.drip_tray", "knock_box_pucks": "ledger.knock_box", "beans_g": "ledger.hopper"}
    READABLE = {"pressure gauge": "gauge_face", "gauge": "gauge_face", "display": "display_face", "lights": "btn_brew_face", "light": "btn_brew_face",
                "hopper": "hopper_fill", "drip tray": "tray_lip", "tray": "tray_lip", "knock box": "prop_home.knock_box", "jug": None, "cup": None,
                "portafilter": None, "soak tub": None}

    def __init__(self, dev):
        super().__init__(dev)
        self.main_on = True                   # the main switch at 1 (the rest position of its knob)
        self.power = True                     # heated and ready: the default of every program unless start_state says otherwise
        self.heating_left_s = 0.0
        self.coffee_c = self.COFFEE_C_DEFAULT
        self.hot_water_on = False
        self.menu = None                      # None | index into MENU while the barista menu is open
        self.menu_edit = None                 # the page being edited ("tC", "Cb", "AP")
        self.coffee_boiler = True             # the Cb page (manual p. 39: the coffee boiler enabled)
        self.app = False                      # the AP page (the app connection)
        self.soap_runs = 0                    # blind runs since powder went into the blind filter
        self.joints = {"grind_size": 0.0, "steam_knob": 0.0, "main_switch": 0.0}
        self.last_display = {"display": self.displays["display"]["idle"]}

    # ---- derived settings
    def dose_g(self):
        return self.DOSE_REST_G                                           # the on-demand grinder's timed dose

    def steam_position(self):
        if self.joints["steam_knob"] > self.STEAM_OPEN_RAD:
            return "steam"
        return "hot water" if self.hot_water_on else "off"

    @classmethod
    def verdict(cls, key, t_s):
        lo, hi = cls.BANDS_S["2 cup"]                                     # a double shot's band (25–35 s) for the BREW switch's run
        return "in range" if lo <= t_s <= hi else ("too fast — grind finer" if t_s < lo else "choked — grind coarser")

    def display_text(self):
        if not self.main_on:
            return ""
        if not self.power:
            return "OFF"
        if self.menu is not None:
            if self.menu_edit == "tC":
                return f"{self.coffee_c:.1f}"
            if self.menu_edit in self.MENU_BOOL:
                return "on" if getattr(self, self.MENU_BOOL[self.menu_edit]) else "oFF"
            return self.MENU[self.menu]
        if self.heating_left_s > 1e-9:
            c = self.BOILER_C_COLD + (self.coffee_c - self.BOILER_C_COLD) * (1.0 - self.heating_left_s / self.HEAT_S)
            return f"{c:.1f}"
        return f"{self.coffee_c:.1f}"

    def _scale_display(self):
        text = self.display_text()
        if text != self.last_display.get("display"):
            self.last_display["display"] = text
            return {"display": text}
        return {}

    @property
    def ready(self):
        return self.main_on and self.power and self.heating_left_s <= 1e-9

    # ---- the panel
    def on_press(self, e, hold_s=0.3):
        label = (e.label or "").lower()
        self.note = None
        if label == "brew":
            if not self.main_on or not self.power:
                self.note = "the machine is off"
            elif self.heating_left_s > 1e-9:
                self.note = f"the machine is heating: {self.heating_left_s:.0f} s to go"
            elif self.shot and not self.shot["done"]:
                self.note = self._finish_shot(stopped=True)
            else:
                self.shot = {"key": "brew", "kind": self._run_kind(), "manual": False, "hold_s": float(hold_s), "target_ml": None,
                             "t_s": 0.0, "mL": 0.0, "into": set(), "done": False}
                self.last_shot = None
                self.note = {"espresso": "the pump runs: the shot flows until BREW is pressed again", "untamped": "the pump runs over untamped grounds",
                             "spent": "water runs through the spent puck", "blind": "the pump runs against the blind filter",
                             "water": "water runs through the open group head"}[self.shot["kind"]]
        elif label == "hot water":
            if not self.ready:
                self.note = "the machine is off" if not (self.main_on and self.power) else f"the machine is heating: {self.heating_left_s:.0f} s to go"
            else:
                self.hot_water_on = not self.hot_water_on
                self.note = "hot water runs from the hot water wand until HOT WATER is pressed again" if self.hot_water_on else "the hot water stops"
        elif label in ("t1", "t2", "t3"):
            self._keypad(label, hold_s)
        return self._scale_display()

    def _keypad(self, label, hold_s):
        if not self.main_on:
            self.note = "nothing happens: the main switch is at 0"
            return
        if not self.power:
            if label == "t2":
                self.power, self.heating_left_s = True, self.HEAT_S
                self.note = f"the heating elements are on: the display shows the boiler temperature climbing to {self.coffee_c:g} °C over {self.HEAT_S:.0f} s"
            else:
                self.note = "the machine is OFF: T2 starts the heating"
            return
        if self.menu is None:
            if label == "t3" and hold_s >= self.MENU_HOLD_S - 1e-9:
                self.menu, self.menu_edit = 0, None
                self.note = "the barista menu is open: the display shows PrG (T2 forward, T1 back, T3 enter)"
            else:
                self.note = "nothing happens" + (f": T3 held {self.MENU_HOLD_S:g} s opens the barista menu" if label == "t3" else "")
            return
        page = self.MENU[self.menu]
        if self.menu_edit in self.MENU_BOOL:
            attr = self.MENU_BOOL[self.menu_edit]
            if label in ("t1", "t2"):
                setattr(self, attr, not getattr(self, attr))
                self.note = f"the display shows {'on' if getattr(self, attr) else 'oFF'}"
            else:
                self.menu_edit = None
                self.note = f"{page}: {'enabled' if getattr(self, attr) else 'disabled'}; the display shows {page}"
            return
        if self.menu_edit == "tC":
            if label in ("t1", "t2"):
                lo, hi = self.COFFEE_C_RANGE
                self.coffee_c = min(hi, max(lo, self.coffee_c + (self.COFFEE_C_STEP if label == "t2" else -self.COFFEE_C_STEP)))
                self.note = f"the display shows {self.coffee_c:.1f}"
            else:
                self.menu_edit = None
                self.note = f"the coffee boiler temperature is set to {self.coffee_c:g} °C; the display shows tC"
            return
        if label == "t2":
            self.menu = (self.menu + 1) % len(self.MENU)
        elif label == "t1":
            self.menu = (self.menu - 1) % len(self.MENU)
        elif page == "PrG":
            self.note = "PrG: the dose programming is for the AV model; on the EE nothing is set here"
        elif page == "tC":
            self.menu_edit = "tC"
            self.note = f"tC: the display shows the coffee boiler temperature, {self.coffee_c:.1f} (T2 raises, T1 lowers by {self.COFFEE_C_STEP:g} °C, T3 confirms)"
        elif page in self.MENU_BOOL:
            self.menu_edit = page
            self.note = f"{page}: the display shows {'on' if getattr(self, self.MENU_BOOL[page]) else 'oFF'} (T1 / T2 toggle, T3 confirms)"
        else:
            self.menu, self.menu_edit = None, None
            self.note = "End: back to normal operation"
        if self.menu is not None and self.note is None:
            self.note = f"the display shows {self.MENU[self.menu]}"

    def on_press_combo(self, labels, hold_s):
        combo = tuple(sorted(labels))
        if combo == ("t2", "t3"):
            if not self.main_on:
                return "nothing happens: the main switch is at 0"
            if not self.power:
                return "the machine is already OFF"
            if self.shot and not self.shot["done"]:
                self._finish_shot(stopped=True)
            self.power, self.heating_left_s, self.menu, self.menu_edit, self.hot_water_on = False, 0.0, None, None, False
            return "OFF: the heating and the pump are off; the display shows OFF (the main switch stays at 1)"
        return "nothing happens for that combination of keys"

    def _run_kind(self):
        if not self.locked:
            return "water"
        if self.basket() == "blind_filter":
            return "blind"
        if self.ledger.flag("portafilter", "puck"):
            return "spent"
        if self.ledger.amount("portafilter", "grounds") <= 0 or self.basket() is None:
            return "water"
        return "espresso" if self.ledger.flag("portafilter", "tamped") else "untamped"

    def _finish_shot(self, stopped):
        kind = self.shot["kind"]
        out = super()._finish_shot(stopped)
        if kind == "blind":
            self.backflush_cycles += 1
            soap = self.ledger.amount("portafilter", "detergent")
            if soap > 1e-9:                                               # the powder dissolves on the first run; the next runs rinse the group
                self.ledger.remove("portafilter", "detergent", soap)
                self.soap_runs = 1
                out += f"; the powder dissolved, soapy water came out (run 1 of {self.BLIND_SOAP_RUNS}): run it again"
            elif self.soap_runs > 0:
                self.soap_runs += 1
                if self.soap_runs >= self.BLIND_SOAP_RUNS:
                    self.group_dirty, self.soap_runs = False, 0
                    out += "; the water comes out clear: the group head is clean"
                else:
                    out += f"; still soapy (run {self.soap_runs} of {self.BLIND_SOAP_RUNS}): run it again"
            else:
                out += " (a rinse: no powder in the blind filter)"
            self.last_shot = out
        return out

    # ---- knobs
    def on_knob(self, e, q):
        if e.part not in self.joints:
            return {}
        was = self.steam_position() if e.part == "steam_knob" else None
        self.joints[e.part] = float(q)
        if e.part == "steam_knob":
            now = self.steam_position()
            if was == "steam" and now != "steam" and self.steamed_since_on:
                self.wand_dirty = True
                self.steamed_since_on = False
                self._knob_fx += self.state_fx_delta(["steam_wand"])
            if now == "steam" and was != "steam":
                self.steam_heat_left_s = self.STEAM_HEAT_S
            elif now != "steam":
                self.steam_heat_left_s = 0.0
        elif e.part == "main_switch":
            on = q > -self.MAIN_SWITCH_SWEEP / 2
            if on and not self.main_on:
                self.main_on = True                                       # the display shows OFF until T2 starts the heating
            elif not on and self.main_on:
                if self.shot and not self.shot["done"]:
                    self._finish_shot(stopped=True)
                self.main_on, self.power, self.heating_left_s, self.hot_water_on = False, False, 0.0, False
                self.menu = self.menu_edit = None
            self._knob_fx += self.state_fx_delta(["device"])
        return self._scale_display()

    def dial_target(self, e, setting):
        if e.part == "steam_knob":
            if setting.kind == "position":
                return self.STEAM_KNOB_OPEN_RAD * float(setting.value)
            if setting.kind == "enum":
                return self.STEAM_KNOB_OPEN_RAD if setting.value == 1.0 else 0.0
            if setting.kind == "time" and setting.value == 0:
                return 0.0
            return None
        if e.part == "main_switch":
            if setting.kind == "position":
                return -self.MAIN_SWITCH_SWEEP * (1.0 - float(setting.value))
            if setting.kind == "enum":
                return 0.0 if setting.value == 1.0 else -self.MAIN_SWITCH_SWEEP
            return None
        return super().dial_target(e, setting)

    # ---- checks the Linea words differently
    def check_grind(self, target, g):
        if target == "portafilter" and self.basket() == "blind_filter":
            return "the blind filter is in portafilter: fit the filter basket first"
        return super().check_grind(target, g)

    def check_soak(self, pid, vessel):
        if pid not in self.SOAKABLE:
            return f"{pid} is not something to soak (the filter basket, the blind filter or the portafilter)"
        if vessel not in self.SOAK_IN:
            return f"soak it in the soak tub or the sink, not {vessel}"
        if pid in self.BASKETS and self.basket() == pid:
            return f"take {pid} out of portafilter first"
        if pid == "portafilter":
            if self.locked:
                return "portafilter is locked in the group head: remove it first"
            if self.ledger.amount("portafilter") > 1e-9:
                return f"portafilter holds {self.ledger.words('portafilter')}: knock it out or empty it first"
        water = self.ledger.amount(vessel, "water") + self.ledger.amount(vessel, "hot_water")
        if water < self.SOAK_WATER_ML[vessel] - 1e-9:
            return f"{vessel} holds {water:g} mL of water: run at least {self.SOAK_WATER_ML[vessel]:g} mL in first"
        return None

    def check_wash(self, pid):
        if pid == "drain_grill":                                          # no ledger row: lifted off, it is scrubbed where it stands
            return None if self.parts_open.get("drain_grill", 0.0) >= 0.5 else "lift drain_grill off first"
        return super().check_wash(pid)

    def check_wipe(self, target):
        if target == "steam_wand" and self.steam_position() == "steam":
            return "the wand is still steaming: close the steam knob first"
        if target == "hot_water_wand" and self.hot_water_on:
            return "the hot water is running: press HOT WATER first"
        if target == "drain_well" and self.parts_open.get("drip_tray", 0.0) < 0.5:
            return "slide the drip tray out first"
        if target == "drain_grill":
            return None
        return super().check_wipe(target)

    # ---- state effects: the BREW light and the boiler needle once heated; the powder in the blind filter
    def state_fx_for(self, cid):
        if cid == "device":
            return {"fx_led_brew_on", "fx_gauge_boiler_up"} if self.ready else set()
        if cid == "drip_tray":                                            # no Empty Me! float on the Linea's tray
            return set()
        ids = super().state_fx_for(cid)
        if cid == "portafilter" and self.basket() == "blind_filter" and self.ledger.amount("portafilter", "detergent") > 1e-9:
            ids.add("fx_blind_filter_powder")
        return ids

    # ---- start state, scene graph, words
    def apply_start_state(self, d):
        if not isinstance(d, dict):
            raise ValueError(f"start_state.device must be a mapping, got {d!r}")
        d = dict(d)
        if "heating" in d:
            v = d.pop("heating")
            if type(v) is not bool:
                raise ValueError(f"start_state.device.heating must be true or false, got {v!r}")
            self.heating_left_s = self.HEAT_S if v else 0.0
        if "coffee_c" in d:
            v = d.pop("coffee_c")
            lo, hi = self.COFFEE_C_RANGE
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise ValueError(f"start_state.device.coffee_c must be {lo:g}–{hi:g} °C, got {v!r}")
            self.coffee_c = float(v)
        super().apply_start_state(d)
        if not self.main_on:
            self.power, self.heating_left_s, self.hot_water_on = False, 0.0, False
        self.joints["main_switch"] = 0.0 if self.main_on else -self.MAIN_SWITCH_SWEEP

    def graph_attrs(self):
        a = super().graph_attrs()
        for k in ("filter", "programmed_ml", "clean_light", "descale_light", "tank_ml", "filter_age", "filter_date_months", "temp_offset_f",
                  "empty_me", "scale_g", "tare_g", "funnel_on", "trimmed", "wand_blocked", "hopper_on", "burr_on"):
            a.pop(k, None)
        a.update({"displays": {"display": self.display_text()}, "main_on": self.main_on, "coffee_c": self.coffee_c, "hot_water_on": self.hot_water_on,
                  "menu": None if self.menu is None else self.MENU[self.menu], "heating": self.heating_left_s > 1e-9, "ready": self.ready,
                  "soap_runs": self.soap_runs, "hopper_on": self.hopper_on(), "burr_on": self.burr_on(), "coffee_boiler": self.coffee_boiler, "app": self.app})
        return a

    def condition_words(self):
        out = {}
        if not self.main_on:
            out["main switch"] = "0 (the display blank)"
        elif not self.power:
            out["machine"] = "OFF (the display shows OFF; T2 starts the heating)"
        elif self.heating_left_s > 1e-9:
            out["machine"] = f"heating ({self.heating_left_s:.0f} s to go)"
        if self.menu is not None:
            out["barista menu"] = self.MENU[self.menu] + (" (editing)" if self.menu_edit else "")
        if not self.coffee_boiler:
            out["coffee boiler"] = "disabled (Cb)"
        if self.app:
            out["app connection"] = "on (AP)"
        if self.coffee_c != self.COFFEE_C_DEFAULT:
            out["coffee boiler"] = f"{self.coffee_c:g} °C"
        if self.wand_dirty:
            out["steam wand"] = "dirty"
        if self.group_dirty:
            out["group head"] = "dirty"
        if not self.grinder_clean:
            out["grinder"] = "needs cleaning"
        for cid in self.CLEANABLE:
            adj = (["dirty"] if not self.clean[cid] else []) + (["warm"] if cid in self.warm else [])
            if adj:
                out[cid.replace("_", " ")] = " and ".join(adj)
        return out

    def read(self, phrase):
        name = re.sub(r"^(?:the|a|an)\s+", "", " ".join(str(phrase).lower().split()))
        if name in ("display", "screen", "temperature", "temperature display", "digital display", "readout"):
            txt = self.display_text()
            if txt == "":
                words = "the display is blank: the main switch is at 0"
            elif txt == "OFF":
                words = "the display shows OFF"
            elif self.menu is not None:
                words = f"the display shows {txt} (the barista menu)"
            else:
                words = f"the display shows {txt}" + (f": the boiler is heating, {self.heating_left_s:.0f} s to go" if self.heating_left_s > 1e-9 else " °C: ready")
            return words, {"display": txt}, "display_face", None
        if name in ("pressure gauge", "gauge", "pump pressure", "boiler pressure", "pressure"):
            pump = 9.0 if (self.shot and not self.shot["done"] and self.shot["kind"] in ("espresso", "untamped", "blind")) else 0.0
            boiler = 1.3 if self.ready else 0.0
            return (f"the gauge reads {boiler:g} bar on the boiler scale and {pump:g} bar on the pump scale", {"boiler_bar": boiler, "pump_bar": pump},
                    "gauge_face", None)
        if name in ("lights", "light", "brew light", "brew switch light", "panel", "button lights", "brew switch"):
            if self.main_on and self.power and self.heating_left_s > 1e-9:
                return (f"the BREW light is off: the machine is heating, {self.heating_left_s:.0f} s to go", {"brew_light": False, "heating_left_s": self.heating_left_s},
                        "btn_brew_face", None)
            return f"the BREW light is {'on: the machine is ready' if self.ready else 'off'}", {"brew_light": self.ready}, "btn_brew_face", None
        return super().read(phrase)

    def rules(self):
        return ["The main switch (0 / 1) powers the machine; at 1 the display shows OFF until T2 (on the keypad under the front left) starts the "
                "heating: 25 s later the display reaches the coffee boiler temperature (93.5 °C by default), the BREW light comes on and the gauge's "
                "boiler needle sits at 1.3 bar. T3 and T2 pressed together switch the machine OFF; the main switch at 0 blanks the display.",
                "BREW (the EE's switch over the group head) starts the pump and stops it when pressed again (`stop the shot` does the same): "
                "espresso from tamped grounds locked in the group head (the flow depends on the grind size, 1 finest … 16 coarsest; a double in "
                "25–35 s is in range, faster is too fast, slower is choked; the first 5 s are pre-infusion), a weak shot from untamped grounds, water "
                "through a spent puck or the open group head into what stands under it, else the drip tray; against the blind filter the pump "
                "dumps into the drip tray when it stops. There is no programmed volume: the person watches the cup.",
                "HOT WATER starts the hot water wand on the left (15 mL per second into what stands under it) and stops it when pressed again. "
                "The steam knob opens with a quarter turn (`turn the steam knob to open`) and closes back; steam foams the milk in the jug under "
                "the wand from 4 s on (microfoam at 5 s, velvety at 8 s, thick foam at 12 s; at least 50 mL of milk), with nothing under the wand it "
                "purges into the drip tray. Hot water and steam are not run at the same time here.",
                "The grinder stands right of the machine: the portafilter in its fork, pushed against the switch (`grind`), gets 18 g at 2 g per "
                "second by itself, or the amount asked for while it is held in; it needs the hopper seated, its lid on and beans in it. The "
                "grind size is the collar under the hopper.",
                "The portafilter takes the 2 cup basket or the blind filter (a basket goes in and out only with the portafilter in its place, "
                "nothing on it and no grounds in it); with the blind filter in, the grinder refuses. Backflush: cleaning powder into the blind "
                "filter, the portafilter locked in, BREW on for 15–20 s and off, three times until the water comes out clear (the group head "
                "clean); then the 2 cup basket back in and water run through.",
                "Pouring moves what fits: the amount is capped by what the source holds and by the room in the destination; beans go into the "
                "hopper only with its lid off; tamping needs grounds in the basket. The spent puck drops when the portafilter on the knock box is "
                "knocked.",
                "Washing: a prop is set on the counter in front of the machine, scrubbed with the brush and put back (clean); the lifted drain "
                "grill and the slid-out, emptied drip tray are scrubbed where they stand; the drain well under the slid-out tray is wiped with the "
                "cloth. The 2 cup basket, the blind filter or the portafilter soak in the soak tub holding at least 300 mL of hot water (and "
                "powder) and are clean once lifted out after 30 minutes; a wait of a minute or more with the machine idle skips the time.",
                "The cloth wipes the steam wand (closed), the hot water wand, the drip tray, the grill, the group head's shower screen (the "
                "portafilter out), the machine body, the counter and the portafilter's rim. T3 held 3 s opens the barista menu on the display "
                "(PrG → Cb → tC → AP → End with T2 / T1; T3 enters; on tC, T2 / T1 change the coffee temperature by 0.5 °C and T3 confirms; on Cb and AP "
                "T1 / T2 toggle on / oFF and T3 confirms; PrG is the AV's dose programming)."]

    def state_fields(self):
        act = []
        if self.grinding:
            act.append("grinding")
        if self.shot and not self.shot["done"]:
            act.append({"blind": "backflushing", "water": "water running", "spent": "water running"}.get(self.shot["kind"], "shot running"))
        if self.steam_position() == "steam":
            act.append("steaming")
        if self.hot_water_on:
            act.append("hot water running")
        if self.main_on and self.power and self.heating_left_s > 1e-9:
            act.append("heating")
        return {"main switch": "1" if self.main_on else "0", "power": "on" if (self.main_on and self.power) else "off",
                "display": self.display_text() or "blank", "activity": ", ".join(act) or "idle", "basket": self.basket_words(),
                "steam knob": "open" if self.steam_position() == "steam" else "closed", "grind size": str(int(round(self.grind_size()))),
                "coffee temperature": f"{self.coffee_c:g} °C", **self.condition_words(), **({"last shot": self.last_shot} if self.last_shot else {})}
