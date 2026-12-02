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
