"""Scene vocabulary for grounding: every entity a person could refer to — the device, its parts and controls, displays,
place regions and the props — with the words that name it, printed labels, world and device-frame positions, panel rows
and columns, and control semantics. Generated from the device adapter, the scene YAML and scene.json; nothing hand-written
per scene (ACTION_SPACE.md Sec. 4, "scene vocabulary")."""
import json
import re
from dataclasses import dataclass, field

import numpy as np
import yaml

from device_video import scene as scene_mod
from device_video.paths import CONFIG_DIR, load_project_config, outputs_dir

DEVICE_NAMES = {
    "microwave_v2": ["microwave", "microwave oven", "oven", "appliance"],
    "microwave_robocasa_032": ["microwave", "microwave oven", "oven", "appliance"],
    "induction_range": ["range", "stove", "cooker", "cooktop", "hob", "induction range", "stovetop", "oven", "appliance"],
    "coffee_machine": ["coffee machine", "espresso machine", "machine", "appliance"],
    "linea_classic": ["espresso machine", "coffee machine", "machine", "linea", "la marzocco", "linea classic", "appliance"],   # allen_espresso_room (2026-12-03)
    "printer_generic": ["printer", "appliance"],
}
PART_NAMES = {   # adapter part name → words (the device name + " door" etc. are added automatically)
    "door": ["door"], "oven_door": ["oven door", "door"], "drawer": ["drawer", "storage drawer"], "rack": ["rack", "oven rack", "shelf"],
    "paper_tray": ["tray", "paper tray"], "drip_tray": ["drip tray", "tray"], "water_tank": ["tank", "water tank"],
    "steam_wand": ["wand", "steam wand"], "turntable": ["turntable"], "dial": ["dial", "knob", "jog dial", "timer dial"],
    "dial_select": ["select", "select key", "select button", "dial button"], "timer_knob": ["timer knob", "knob", "timer", "dial"],
    "grind_amount": ["grind amount dial", "grind amount knob", "grind amount", "dial", "knob"],
    "grind_size": ["grind size dial", "grind size knob", "grind size", "dial", "knob"],
    "steam_dial": ["steam dial", "steam knob", "dial", "knob"],
    # allen_espresso_room (2026-12-03): the Linea Classic S station's controls and parts
    "steam_knob": ["steam knob", "steam valve", "steam dial", "steam tap", "knob", "valve", "dial"],
    "main_switch": ["main switch", "power switch", "main power switch", "switch", "mains switch"],
    "drain_grill": ["drain grill", "drip tray grill", "tray grill", "grill", "grate", "drain tray grill", "drip tray grate"],
    "btn_brew": ["brew switch", "brew paddle", "coffee switch", "group switch", "brew key", "brew", "paddle", "brew button", "manual brew switch"],
    "btn_hot_water": ["hot water button", "hot water switch", "hot water key", "tea water button", "hot water"],
    "btn_t1": ["t1", "t1 key", "t1 button", "back key", "back button", "first keypad key"],
    "btn_t2": ["t2", "t2 key", "t2 button", "forward key", "forward button", "second keypad key"],
    "btn_t3": ["t3", "t3 key", "t3 button", "enter key", "enter button", "third keypad key"],
    "start_button": ["start", "start button", "start key", "button", "key"],
    "stop_button": ["stop", "stop button", "stop key", "button", "key"], "ok_button": ["ok", "ok button", "ok key", "button", "key"],
}
PROP_NAMES = {
    "bowl": ["bowl"], "mug": ["mug", "cup"], "cup": ["cup", "espresso cup"], "jug": ["jug", "milk jug", "pitcher"],
    "latte_mug": ["latte mug", "mug", "cup", "big cup", "ceramic mug"], "takeaway_cup": ["takeaway cup", "paper cup", "to-go cup", "take-away cup", "cup"],   # cup variants (Task 6)
    "saucepan": ["saucepan", "sauce pan", "pan", "pot", "small pot"], "stockpot": ["stockpot", "stock pot", "pot", "big pot", "large pot"],
    "portafilter": ["portafilter", "filter holder", "handle"], "tamper": ["tamper"],
    "paper_stack_desk": ["paper stack", "stack of paper", "paper", "stack", "sheets"], "kettle": ["kettle"],
    "bean_bag": ["bean bag", "bag of beans", "coffee bag", "bag", "beans"], "dosing_cup": ["dosing cup", "dose cup", "grounds cup", "single dose cup"],
    "glass": ["glass", "tall glass", "iced glass", "tumbler"], "ice_bucket": ["ice bucket", "bucket", "ice"], "scoop": ["scoop", "ice scoop"],
    "milk_carton": ["milk carton", "carton", "milk", "milk bottle"], "water_pitcher": ["water pitcher", "pitcher", "water jug", "water"],
    "knock_box": ["knock box", "knockbox", "grounds bin", "knock bin"],
    # plan 2 Task 4 (2026-10-20): tools, cleaning supplies, the glass cup, the sink, the hopper / lid / upper burr as props
    "cloth": ["cloth", "towel", "rag", "microfibre cloth", "microfiber cloth", "barista cloth"],
    "cleaning_disc": ["cleaning disc", "blind basket", "blind filter", "backflush disc", "cleaning disk"],
    "tablet_tub": ["tablet tub", "tub of tablets", "cleaning tablets", "tablets", "tub"],
    "descaler": ["descaler", "descaler bottle", "descaling solution", "descaling liquid"],
    "wdt_tool": ["wdt tool", "distribution tool", "needle tool", "wdt", "distributor"],
    "filter_cartridge": ["old filter cartridge", "old filter", "old water filter", "used filter", "filter cartridge", "water filter"],
    "filter_cartridge_new": ["new filter cartridge", "new filter", "new water filter", "fresh filter"],
    "grinder_brush": ["grinder brush", "brush", "cleaning brush"],
    "glass_cup": ["glass cup", "latte glass", "tall glass cup", "clear cup"],
    "sink": ["sink", "basin", "sink basin"],
    "hopper": ["hopper", "bean hopper", "grinder hopper", "beans hopper"],
    "hopper_lid": ["hopper lid", "lid", "bean hopper lid", "grinder lid"],
    "burr": ["burr", "upper burr", "grinder burr", "top burr"],
    # coffee_manual_coverage batch 1 (2026-12-01): the filter baskets, the Razor and the dosing funnel
    "basket_single_1": ["1 cup basket", "one cup basket", "single wall 1 cup basket", "1 cup single wall basket", "single 1 cup basket", "small basket"],
    "basket_single_2": ["2 cup basket", "two cup basket", "single wall 2 cup basket", "2 cup single wall basket", "single 2 cup basket", "single wall basket", "basket", "filter basket"],
    "basket_dual_1": ["dual wall 1 cup basket", "1 cup dual wall basket", "dual 1 cup basket", "double wall 1 cup basket", "pressurized 1 cup basket"],
    "basket_dual_2": ["dual wall 2 cup basket", "2 cup dual wall basket", "dual 2 cup basket", "double wall 2 cup basket", "dual wall basket", "double wall basket", "pressurized basket"],
    "razor": ["razor", "the razor", "razor tool", "dose trimmer", "dose trimming tool", "trimming tool"],
    "dosing_funnel": ["dosing funnel", "funnel", "dosing ring"],
    "filter_holder": ["water filter holder", "filter cartridge holder", "cartridge holder", "filter cup", "holder"],   # batch 3 ("filter holder" and "handle" are the portafilter's words)
    "cleaning_tool": ["cleaning tool", "wand tool", "spanner", "pin tool", "tip tool"],   # batch 5
    # allen_espresso_room (2026-12-03): the Linea station's blind filter basket, the cleaning powder and the soaking container
    "blind_filter": ["blind filter", "blind basket", "blind filter basket", "blank basket", "backflush basket", "blind insert", "cleaning basket"],
    "detergent": ["detergent", "cleaning powder", "espresso cleaner", "cleaning product", "espresso cleaning product", "cleaner", "detergent tub", "group cleaner", "powder"],
    "soak_tub": ["soak tub", "soaking tub", "container", "soaking container", "heat-resistant container", "tub", "soak container", "bowl", "basin tub"],
}
REGION_NAMES = {
    "zone_fl": ["front-left zone", "front left zone", "zone", "burner", "hob", "cooking zone", "ring", "element"],
    "zone_fr": ["front-right zone", "front right zone", "zone", "burner", "hob", "cooking zone", "ring", "element"],
    "zone_rl": ["rear-left zone", "rear left zone", "back-left zone", "zone", "burner", "hob", "cooking zone", "ring", "element"],
    "zone_rr": ["rear-right zone", "rear right zone", "back-right zone", "zone", "burner", "hob", "cooking zone", "ring", "element"],
    "cavity_place": ["turntable", "cavity", "inside", "interior", "oven cavity", "middle of the turntable", "centre of the turntable", "center of the turntable"],
    "cavity_place_right": ["right side of the turntable", "right of the turntable"],
    "cup_place": ["drip tray", "under the group head", "under the spout", "under the spouts"],
    "jug_place": ["under the steam wand", "under the wand", "steaming position"], "jug_down": ["counter beside the machine", "beside the machine"],
    "serve_spot": ["serving spot", "the serving spot", "front of the counter", "counter in front", "serving place"],   # coffee_sim_realism Task 5
    "cradle_rest": ["grinder cradle", "cradle", "grinder"], "group_locked": ["group head", "group", "brew head"], "tamp_on_basket": ["basket", "portafilter basket"],
    "hot_water_place": ["under the hot water outlet", "under the hot-water outlet", "hot water outlet", "hot-water outlet", "hot water spout", "under the hot water spout"],
    "scale_place": ["on the scale", "scale", "scale pan", "scales"], "deck_place": ["on the top deck", "top deck", "cup warmer", "warming tray", "top of the machine", "cup-warming deck"],
    "hopper_fill": ["into the hopper", "on the hopper"], "tank_fill": ["into the water tank", "water tank", "tank", "reservoir", "water reservoir"],   # "the hopper" is the prop (plan 2 Task 4)
    "hopper_seat": ["hopper seat", "grinder top", "top of the grinder", "on the grinder top"], "burr_seat": ["burr seat", "grinder throat", "in the grinder throat"],
    "tank_filter_seat": ["filter seat", "tank filter seat", "into the filter holder", "in the filter holder", "filter holder in the tank"], "tank_holder_seat": ["holder seat", "tank floor", "floor of the tank"], "sink_in": ["into the sink", "in the sink"],
    "top_shelf": ["top shelf", "front of the machine top"], "deck_end_left": ["left end of the deck", "deck end"],
    "deck_end_right_front": ["right end of the deck", "deck right front", "front of the deck's right end"], "deck_end_right_back": ["deck right back", "back of the deck's right end"],   # batch 1
    "wash_spot": ["wash spot", "washing spot", "on the counter in front of the machine", "in front of the machine"],   # batch 2
    "top_strip": ["top strip", "behind the cloth", "strip on the machine top"], "wand_tip_seat": ["steam wand tip", "wand tip", "tip of the steam wand"],   # batch 5
    "cup_in": ["into the cup", "in the cup"], "glass_in": ["into the glass", "in the glass"], "glass_cup_in": ["into the glass cup", "in the glass cup"],
    "knock_rest": ["on the knock box", "on the knockbox", "the bar of the knock box"],      # the object itself is grounded as knock_box; a move maps it to this place
    "basket_seat": ["basket seat", "basket holder", "in the portafilter"], "funnel_seat": ["portafilter rim", "rim of the portafilter"],   # coffee_manual_coverage batch 1
    "paper_stack_place": ["paper tray", "tray", "tray well", "in the tray", "paper well"],
    # allen_espresso_room (2026-12-03)
    "drain_well": ["drain well", "drain", "tray well", "tray recess", "under the drip tray", "drain collector well"],
    "soak_tub_in": ["into the soak tub", "in the soak tub", "into the container", "in the container", "into the tub", "in the tub"],
}
DEVICE_EXTRA_NAMES = {   # device → part / region → more words (a device's own vocabulary; the other devices' prompts stay byte-identical)
    "linea_classic": {   # allen_espresso_room (2026-12-03): the grinder's collar and fork, the hot water wand, the basket holder
        "grind_size": ["grind size collar", "collar", "grind collar", "adjustment collar", "grind adjustment"],
        "cradle_rest": ["grinder fork", "fork", "portafilter fork", "grinder holder"],
        "hot_water_place": ["under the hot water wand", "hot water wand", "under the tea wand", "under the hot water nozzle", "hot water nozzle"],
        "basket_seat": ["into the basket holder", "into the portafilter's basket holder"],
    },
}
INSIDE_REGION = {   # device → the region "into <device>" means (its single loading place)
    "microwave_v2": "cavity_place", "microwave_robocasa_032": "cavity_place", "printer_generic": "paper_stack_place",
}
ZONE_OF_KNOB = {"knob_fl": "zone_fl", "knob_fr": "zone_fr", "knob_rl": "zone_rl", "knob_rr": "zone_rr"}
KEY_LABEL_ALIASES = {"+": ["+", "plus", "plus key", "up"], "–": ["-", "–", "minus", "minus key", "down"], "-": ["-", "–", "minus", "down"],
                     "+30s / Start": ["start", "+30s", "30s", "plus 30", "plus 30 seconds", "start key", "+30s / start"],
                     "Stop / Eco": ["stop", "eco", "stop/eco", "stop key", "cancel"], "OFF": ["off", "oven off"]}
NON_ACTIONABLE_PARTS = ("turntable", "gauge_needle")


@dataclass
class Entity:
    id: str
    kind: str                       # device | part | control | display | region | object
    names: list                     # lower-case words and phrases that name it (category words and labels)
    pos: np.ndarray                 # world position used for spatial reasoning
    device: str = None
    label: str = None               # printed label (controls)
    anchor: str = None              # hand anchor name (controls: face / grip; parts: handle; regions: place anchor)
    part: str = None                # adapter part name
    control: dict = field(default_factory=dict)   # {"type": key|knob|dial|slide_key, "level_deg", "zone", ...}
    row: int = None
    col: int = None
    extra: dict = field(default_factory=dict)

    def __repr__(self):
        return f"Entity({self.id}, {self.kind})"


def _words_from_label(label):
    out = {label.lower()}
    for alias in KEY_LABEL_ALIASES.get(label, []):
        out.add(alias.lower())
    base = label.lower().replace("·", " ").replace("/", " / ")
    out.add(base)
    for piece in re.split(r"\s*/\s*|\s*·\s*", label.lower()):
        if piece.strip():
            out.add(piece.strip())
    return sorted(out)


class SceneGraph:
    """Entities of one scene with frames: device axes (front/up/right), the actor's position, facing and right axis."""

    def __init__(self, scene_name, scene_info=None, variants=None):
        """`variants`: {group: prop id} — of the props that share a home (`variant_of: group` in the scene yaml; the group's own prop is
        its default) only the chosen one is in the graph; the others are listed in `absent_props` and hidden by the bake
        (coffee_sim_realism Task 6, 2026-12-02)."""
        self.sc, self.dev = scene_mod.load(scene_name)
        self.scene_name = scene_name
        self.scene_id = self.sc["scene_id"]
        self.device_id = self.dev["device_id"]
        self.device_key = self.sc["device"]
        if scene_info is None:
            cfg = load_project_config()
            scene_info = json.loads((outputs_dir(cfg) / "scenes" / self.scene_id / "scene.json").read_text())
        self.info = scene_info
        dm = np.asarray(scene_info["device_world_matrix"], float)
        self.dev_rot, self.dev_pos = dm[:3, :3], dm[:3, 3]
        self.dev_front = self.dev_rot @ np.array([0.0, -1.0, 0.0])        # device fronts face -Y in the device frame
        self.dev_right = self.dev_rot @ np.array([1.0, 0.0, 0.0])
        self.up = np.array([0.0, 0.0, 1.0])
        hm = np.asarray(scene_info["human_world_matrix"], float)
        self.actor_pos = hm[:3, 3]
        self.actor_facing = hm[:3, :3] @ np.array([0.0, -1.0, 0.0])        # MPFB faces -Y in its own frame
        self.actor_right = np.cross(self.actor_facing, self.up)
        self.shoulders = {"left": np.asarray(scene_info["shoulder_L_world"], float), "right": np.asarray(scene_info["shoulder_R_world"], float)}
        self.anchors = scene_info["anchors_world"]
        self.props_cfg = yaml.safe_load((CONFIG_DIR / "props.yaml").read_text())["props"]
        groups = {}
        for pid, p in scene_info.get("props_world", {}).items():
            if p.get("variant_of"):
                groups.setdefault(p["variant_of"], []).append(pid)
        chosen = {}
        for g, v in dict(variants or {}).items():
            if g not in groups:
                raise KeyError(f"variants: no group {g!r} in the scene (groups: {', '.join(sorted(groups)) or 'none'})")
            if v != g and v not in groups[g]:
                raise KeyError(f"variants: {v!r} is not a {g} variant (one of {', '.join([g] + groups[g])})")
            chosen[g] = v
        self.variants = {g: chosen.get(g, g) for g in groups}
        self.absent_props = sorted(pid for g, ids in groups.items() for pid in [g] + ids if pid != self.variants[g])
        self.entities = []
        self._build()
        self.by_id = {e.id: e for e in self.entities}
        self._grid()

    # ---- construction
    def _add(self, **kw):
        e = Entity(**kw)
        e.names = sorted({n.lower() for n in e.names})
        self.entities.append(e)
        return e

    def _anchor_pos(self, name):
        return np.asarray(self.anchors[name]["position"], float)

    def _build(self):
        dev, P = self.dev, self.device_id
        dev_names = DEVICE_NAMES.get(P, [P.replace("_", " ")])
        bb = self.info["device_bbox_world"]
        self._add(id=P, kind="device", names=dev_names + ["device"], pos=(np.asarray(bb["min"]) + np.asarray(bb["max"])) / 2, device=P)
        # parts and controls
        for name, part in dev["parts"].items():
            if not part.get("joint_type") or name in NON_ACTIONABLE_PARTS or part.get("effect_profile"):
                continue
            anchors = [a for a, v in dev["anchors"].items() if v.get("grip_template") and (a.startswith(name + "_") or (a == "dial_grip" and name == "dial")
                                                                                       or v.get("parent_part") == name)]
            if name == "dial":
                anchors = [a for a in anchors if a == "dial_grip"]
            if not anchors:
                continue
            # prefer the pull/turn/press anchor over a push-cover anchor
            anchor = sorted(anchors, key=lambda a: ("push" in a, a))[0]
            pos = self._anchor_pos(anchor)
            is_key = part.get("face_bbox") is not None and part.get("physics") is not None
            is_knob = part["joint_type"] == "hinge" and (name.startswith("knob_") or name in ("dial", "timer_knob", "grind_amount", "grind_size", "steam_dial", "steam_knob", "main_switch"))
            if is_key:
                label = part.get("label") or name.replace("key_", "").replace("btn_", "").replace("_button", "").replace("_", " ")
                names = ["key", "button"] + _words_from_label(label) + [label.lower() + " key", label.lower() + " button"]
                names += PART_NAMES.get(name, [])
                ctrl = {"type": "key", "label": label, "travel_m": float(part["joint_range_m"][1]), "activation_m": float(part["physics"]["activation_m"])}
                self._add(id=name, kind="control", names=names, pos=pos, device=P, label=label, anchor=anchor, part=name, control=ctrl)
            elif is_knob:
                label = part.get("label")
                names = ["knob", "dial", "control"] + PART_NAMES.get(name, []) + DEVICE_EXTRA_NAMES.get(P, {}).get(name, [])
                if label:
                    zone_words = label.lower().replace(" zone", "")
                    names += [label.lower() + " knob", label.lower().replace("-", " ") + " knob", zone_words + " knob", zone_words.replace("-", " ") + " knob",
                              label.lower() + " control", zone_words + " burner knob"]
                ctrl = {"type": "knob" if name.startswith("knob_") or name == "timer_knob" else "dial", "range_rad": [float(v) for v in part["joint_range_rad"]],
                        "level_deg": part.get("level_deg"), "zone": ZONE_OF_KNOB.get(name), "label": label, "part": name}
                self._add(id=name, kind="control", names=names, pos=pos, device=P, label=label, anchor=anchor, part=name, control=ctrl)
            else:
                names = PART_NAMES.get(name, [name.replace("_", " ")])
                names = names + [f"{dn} {n}" for dn in dev_names[:2] for n in names[:1]]
                rng = part.get("joint_range_rad") or part.get("joint_range_m")
                closed = 0.0
                open_v = part.get("open_angle_rad")
                if open_v is None:
                    open_v = float(rng[1] if abs(rng[1]) >= abs(rng[0]) else rng[0])
                ctrl = {"type": "part", "joint_type": part["joint_type"], "closed": closed, "open": float(open_v), "range": [float(v) for v in rng],
                        "grip": dev["anchors"][anchor].get("grip_template")}
                self._add(id=name, kind="part", names=names, pos=pos, device=P, anchor=anchor, part=name, control=ctrl)
        # displays
        for did, spec in (dev.get("displays") or {}).items():
            names = ["display", "screen"] + ([did.replace("_", " ") + " display"] if did != "main" else ["clock", "timer display"])
            if did == "oven":
                names += ["oven display", "clock"]
            if did.startswith("zone_"):
                names += [REGION_NAMES[did][0] + " display", "level display"]
            ref = "oven_display" if did == "oven" else None
            pos = self.dev_pos + self.dev_rot @ np.asarray(dev["parts"]["body"].get("display_pos_m", [0, 0, 0]), float) if ref is None else self.dev_pos
            self._add(id=f"display:{did}", kind="display", names=names, pos=pos, device=P, extra={"display": did, "material": spec["material"]})
        # regions: place anchors of the device and the scene
        for aname, a in self.anchors.items():
            if aname.startswith("prop_home.") or a.get("grip_template") or "rotation_wxyz" not in a:
                continue
            names = REGION_NAMES.get(aname, [aname.replace("_", " ")]) + DEVICE_EXTRA_NAMES.get(P, {}).get(aname, [])
            sc_anchor = (self.sc.get("anchors") or {}).get(aname, {})
            if sc_anchor.get("hidden"):                                   # an executor-only point (the scoop's dip in the bucket): no region, no place
                continue
            extra = {k: v for k, v in {**a, **sc_anchor}.items() if k == "on_object"}   # a place defined on a prop (scene or device anchor)
            self._add(id=aname, kind="region", names=names, pos=np.asarray(a["position"], float), device=P if a.get("parent_part") else None, anchor=aname, extra=extra)
        sup = self.sc["support"]
        self._add(id="counter", kind="region", names=["counter", "countertop", "worktop", "table", "sideboard", "desk"],
                  pos=np.array([sup["center_xy_m"][0], sup["center_xy_m"][1], sup["top_z_m"]]), anchor=None,
                  extra={"support": True, "half_size": [sup["size_m"][0] / 2, sup["size_m"][1] / 2], "top": sup["top_z_m"]})
        # objects (props)
        for pid, p in self.info.get("props_world", {}).items():
            if pid in self.absent_props:                                     # a cup variant not on the counter in this program
                continue
            spec = self.props_cfg[pid]
            size = np.asarray(spec["bbox"]["max"]) - np.asarray(spec["bbox"]["min"])
            self._add(id=pid, kind="object", names=PROP_NAMES.get(pid, [pid.replace("_", " ")]) + ["object", "thing", "item"],
                      pos=np.asarray(p["world_pos"], float), anchor=f"prop_home.{pid}",
                      extra={"grasps": p["grasps_world"], "home": np.asarray(p["world_pos"], float), "size": size, "volume": float(np.prod(size)),
                             "mass_kg": float(spec.get("mass_kg", 0.0)),
                             "container": pid in ("bowl", "mug", "cup", "jug", "saucepan", "stockpot", "kettle", "bean_bag", "dosing_cup", "glass",
                                                  "ice_bucket", "milk_carton", "water_pitcher", "knock_box", "portafilter",
                                                  "glass_cup", "sink", "hopper", "tablet_tub", "descaler", "latte_mug", "takeaway_cup")})

    def _grid(self):
        """Panel rows (by height) and columns (by lateral position) of the controls of the device, in the device frame."""
        ctrls = [e for e in self.entities if e.kind == "control"]
        if not ctrls:
            return
        z = {e.id: float(np.dot(e.pos - self.dev_pos, self.up)) for e in ctrls}
        x = {e.id: float(np.dot(e.pos - self.dev_pos, self.dev_right)) for e in ctrls}
        for coord, attr, tol, reverse in ((z, "row", 0.015, True), (x, "col", 0.02, False)):
            levels = []
            for v in sorted(coord.values(), reverse=reverse):
                if not levels or abs(levels[-1] - v) > tol:
                    levels.append(v)
            for e in ctrls:
                setattr(e, attr, min(range(len(levels)), key=lambda i: abs(levels[i] - coord[e.id])))

    # ---- frames
    def device_xyz(self, pos):
        """Device-frame coordinates of a world point: x = the user's right, y = toward the back, z = up."""
        d = np.asarray(pos, float) - self.dev_pos
        return np.array([np.dot(d, self.dev_right), -np.dot(d, self.dev_front), np.dot(d, self.up)])

    def actor_xyz(self, pos):
        """Actor-frame coordinates: x = the actor's right, y = forward, z = up."""
        d = np.asarray(pos, float) - self.actor_pos
        return np.array([np.dot(d, self.actor_right), np.dot(d, self.actor_facing), np.dot(d, self.up)])

    def image_uv(self, pos):
        """Normalized first-person image coordinates (u right, v up, frame half-size 0.5) with the rest ego camera."""
        cam = np.asarray(self.info["ego_camera_world_matrix_rest"], float)
        p = np.linalg.inv(cam) @ np.array([*np.asarray(pos, float), 1.0])
        if p[2] >= -1e-6:                                      # behind the camera
            return None
        lens = float(self.sc["cameras"]["ego"].get("lens_mm", 22.0))
        f = lens / 36.0                                        # Blender default sensor width 36 mm
        return np.array([f * p[0] / -p[2], f * p[1] / -p[2]])

    def of_kind(self, *kinds):
        return [e for e in self.entities if e.kind in kinds]
