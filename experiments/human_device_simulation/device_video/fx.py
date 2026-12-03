"""Persistent state effects (coffee station, 2026-10-18): fill levels, heaps, caps, cubes and pucks are hidden meshes named
`<owner>.fx_<id>` (a prop's child or a device object). A step's `state_fx: [ids]` turns into events at the step's end; `-id`
clears one. A shown mesh stays on until the next event of its group (fx_cup_fill_1 → fx_cup_fill_2) or a clear. `state_fx_keys`
turns the events into the hide/show keyframes bake_run applies, with no Blender dependency so it can be tested."""
import re


def group_of(fx_id):
    """fx_cup_fill_2 → fx_cup_fill; an id without a numeric suffix is its own group."""
    return re.sub(r"_\d+$", "", fx_id)


def state_fx_keys(events, object_names, fps):
    """{object name: [(frame, hidden), ...]} for every object an event names: hidden at frame 0, shown at its event's frame, hidden at
    the next event of the same group or at a clear of its id. Objects nothing names are left out. An id with no object → KeyError."""
    ev = sorted((e for e in events if e.get("type") == "state_fx"), key=lambda e: (float(e["t"]), 0 if "clear" in e else 1))
    objects = {}                              # fx id → [object names]
    for e in ev:
        fid = e.get("id") or e.get("clear")
        if fid not in objects:
            objects[fid] = [n for n in object_names if f".{fid}" in n and re.search(rf"\.{re.escape(fid)}(\.|$)", n)]
            if not objects[fid]:
                raise KeyError(f"state effect {fid}: no *.{fid} object in the scene")
    keys = {}
    shown = {}                                # group → shown id

    def key(fid, frame, hidden):
        for name in objects[fid]:
            k = keys.setdefault(name, [(0, True)])
            if k[-1] != (frame, hidden):
                k.append((frame, hidden))

    for e in ev:
        frame = int(round(float(e["t"]) * fps))
        if "clear" in e:
            fid = e["clear"]
            g = group_of(fid)
            if shown.get(g) == fid:
                key(fid, frame, True)
                del shown[g]
            else:
                keys.setdefault(objects[fid][0], [(0, True)])
            continue
        fid, g = e["id"], e.get("group") or group_of(e["id"])
        if shown.get(g) == fid:
            continue
        if g in shown:
            key(shown[g], frame, True)
        key(fid, frame, False)
        shown[g] = fid
    return keys


SUBSTANCE_MATERIAL = {"hot_water": "prop.fx_water"}      # otherwise prop.fx_<substance> (milk, espresso, water, americano, …)
BUILT_MATERIAL_FILLS = {"fx_tray_fill"}                 # fills that always keep their built material (plan 3 Task 1 review: the drip tray's light,
                                                         # slightly emissive water reads in the shadowed basin; prop.fx_water would not)


def fill_materials(events):
    """{fill id: material name} for every fill whose first level event fills it from empty: the fill renders as the substance it
    first receives in the run (a glass built with an americano fill shows milk when milk is poured into it). Containers that start
    non-empty keep their built material, and so do BUILT_MATERIAL_FILLS. One material per fill per run: a later different substance does
    not recolour it."""
    out = {fid: None for fid in BUILT_MATERIAL_FILLS}
    for e in sorted((e for e in events if e.get("type") == "level"), key=lambda e: (float(e["t0"]), float(e["t1"]))):
        if e["id"] in out or float(e["v0"]) > 1e-9 or float(e["v1"]) <= 1e-9 or not e.get("substance"):
            if float(e["v0"]) > 1e-9 and e["id"] not in out:
                out[e["id"]] = None                                 # started non-empty: keep the built material
            continue
        out[e["id"]] = SUBSTANCE_MATERIAL.get(e["substance"], f"prop.fx_{e['substance']}")
    return {k: v for k, v in out.items() if v}


# coffee_sim_realism Task 1 (2026-12-02): a fill is coloured by what it holds. The bake copies the fill's built material and keys its
# Base Color / Alpha from these keys, so a cup's espresso turns beige as milk goes in and a glass of hot water turns brown under a shot.
FILL_PALETTE = {"espresso": (0.10, 0.045, 0.02), "milk": (0.96, 0.95, 0.90), "water": (0.70, 0.82, 0.92), "hot_water": (0.70, 0.82, 0.92),
                "descaler": (0.92, 0.82, 0.45)}
LATTE = (0.72, 0.55, 0.38)                              # milk with a shot in it (≈ 30 % espresso) is beige, not a grey average
DILUTE = (0.42, 0.24, 0.10)                             # a trace of espresso in water is already a clear light brown (an americano is diluted coffee, never blue)
FILL_ALPHA = {"water": 0.85, "hot_water": 0.85}        # water stays a little see-through (the built prop.fx_water)


def _lerp(a, b, u):
    u = min(1.0, max(0.0, u))
    return tuple(round(a[i] + (b[i] - a[i]) * u, 4) for i in range(3))


def fill_colour(mix):
    """(rgb, alpha) of a fill holding `mix` ({substance: fraction}); None when nothing in it is a liquid of the palette (beans, grounds).
    Coffee tints by dilution, not by averaging: milk + espresso runs MILK → LATTE (over the first 30 % of espresso) → ESPRESSO; water +
    espresso runs DILUTE → ESPRESSO with the espresso fraction; other mixes blend by volume."""
    liq = {k: float(v) for k, v in (mix or {}).items() if k in FILL_PALETTE and v > 0}
    if not liq:
        return None
    tot = sum(liq.values())
    liq = {k: v / tot for k, v in liq.items()}
    e = liq.get("espresso", 0.0)
    water = liq.get("water", 0.0) + liq.get("hot_water", 0.0)
    milk = liq.get("milk", 0.0)
    alpha = round(sum(v * FILL_ALPHA.get(k, 1.0) for k, v in liq.items()), 3)
    if e >= 0.999:
        return FILL_PALETTE["espresso"], 1.0
    if e > 0 and milk >= water:
        rgb = _lerp(FILL_PALETTE["milk"], LATTE, e / 0.3) if e <= 0.3 else _lerp(LATTE, FILL_PALETTE["espresso"], (e - 0.3) / 0.7)
        return rgb, 1.0
    if e > 0:
        return _lerp(DILUTE, FILL_PALETTE["espresso"], e), round(max(alpha, 0.92), 3)
    rgb = tuple(round(sum(v * FILL_PALETTE[k][i] for k, v in liq.items()), 4) for i in range(3))
    return rgb, alpha


def fill_colour_keys(events, fps):
    """{fill id: [(frame, rgb, alpha)]} from the level events (time order per id): at round(t0·fps) the colour the fill had before the
    event (the previous key's, or the event's own for the first one, so a fill appearing from empty shows its colour at once) and at
    round(t1·fps) the colour of the event's `mix`. Fills of BUILT_MATERIAL_FILLS and fills of no liquid (beans, grounds) get no keys."""
    keys, prev = {}, {}
    for e in sorted((e for e in events if e.get("type") == "level"), key=lambda e: (float(e["t0"]), float(e["t1"]))):
        fid = e["id"]
        if fid in BUILT_MATERIAL_FILLS:
            continue
        c = fill_colour(e.get("mix"))
        if c is None:
            continue
        f0, f1 = int(round(float(e["t0"]) * fps)), int(round(float(e["t1"]) * fps))
        before = prev.get(fid, c)
        keys.setdefault(fid, []).append((f0, before[0], before[1]))
        keys[fid].append((f1, c[0], c[1]))
        prev[fid] = c
    return keys


def merge_effect_intervals(events, fps):
    """The `effect` events of one `fx_*` id whose intervals touch or overlap (within half a frame) merged into one, the rest untouched,
    in time order. A shot's fx_brew arrives as the wait's 5 s chunks; keyed chunk by chunk, each chunk's leading "hidden" key (f0 − 1)
    hid the previous chunk's tail, so the streams showed for the first chunk only (coffee_sim_realism Task 4, 2026-12-02)."""
    fx_ev = sorted((e for e in events if e.get("type") == "effect" and str(e.get("id", "")).startswith("fx_")),
                   key=lambda e: (e["id"], float(e["t_start"]), float(e["t_end"])))
    merged = []
    for e in fx_ev:
        last = merged[-1] if merged else None
        if last is not None and last["id"] == e["id"] and float(e["t_start"]) <= float(last["t_end"]) + 0.5 / fps:
            last["t_end"] = max(float(last["t_end"]), float(e["t_end"]))
        else:
            merged.append(dict(e))
    others = [e for e in events if not (e.get("type") == "effect" and str(e.get("id", "")).startswith("fx_"))]
    return sorted(others + merged, key=lambda e: float(e.get("t_start", e.get("t0", e.get("t", 0.0)))))


def level_keys(events, object_names, fps):
    """Continuous fill levels (coffee exemplar, 2026-10-19): a `level` event `{id, t0, t1, v0, v1, capacity, height_m, carries}`
    scales the fill mesh `*.<id>` in Z from v0/capacity at round(t0·fps) to v1/capacity at round(t1·fps) (linear between, held
    outside) and offsets every carried cap `*.<carried id>` by (scale − 1)·height_m so it rides on the surface. Returns
    {object name: {"scale_z": [(frame, s)], "loc_dz": [(frame, dz)], "hide": [(frame, bool)]}}; objects nothing names are left
    out; an id with no object in the scene → KeyError. Volumes below zero clamp to an empty fill. Events of one id are applied in
    time order. `hide` follows the level: a fill is hidden at frame 0 when its first event starts empty, shown over any event that
    holds liquid, hidden again at the end of an event that empties it (a zero-scale column would render as a disc on the floor)."""
    ev = sorted((e for e in events if e.get("type") == "level"), key=lambda e: (float(e["t0"]), float(e["t1"])))
    objects = {}

    def names_of(fid):
        if fid not in objects:
            objects[fid] = [n for n in object_names if re.search(rf"\.{re.escape(fid)}(\.|$)", n)]
            if not objects[fid]:
                raise KeyError(f"level effect {fid}: no *.{fid} object in the scene")
        return objects[fid]

    keys = {}

    def put(name, channel, frame, value):
        ch = keys.setdefault(name, {}).setdefault(channel, [])
        if ch and ch[-1][0] == frame:
            ch[-1] = (frame, value)
        else:
            ch.append((frame, value))

    def put_hide(name, frame, hidden):
        ch = keys.setdefault(name, {}).setdefault("hide", [])
        if ch and ch[-1][0] == frame:
            ch[-1] = (frame, hidden)
        elif not ch or ch[-1][1] != hidden:
            ch.append((frame, hidden))

    for e in ev:
        cap = float(e["capacity"])
        h = float(e.get("height_m", 0.0))
        f0, f1 = int(round(float(e["t0"]) * fps)), int(round(float(e["t1"]) * fps))
        s0, s1 = max(float(e["v0"]), 0.0) / cap, max(float(e["v1"]), 0.0) / cap
        for name in names_of(e["id"]):
            if "hide" not in keys.get(name, {}):
                put_hide(name, 0, s0 <= 0.0)
            put(name, "scale_z", f0, s0)
            put(name, "scale_z", f1, s1)
            put_hide(name, f0, max(s0, s1) <= 0.0)
            put_hide(name, f1, s1 <= 0.0)
        for cid in e.get("carries") or []:
            for name in names_of(cid):
                put(name, "loc_dz", f0, (s0 - 1.0) * h)
                put(name, "loc_dz", f1, (s1 - 1.0) * h)
    return keys
