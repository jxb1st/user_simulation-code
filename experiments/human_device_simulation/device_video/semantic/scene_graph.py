"""The explicit scene graph (design 2026-10-18-scene-graph-subgoals-design.md Sec. 6; Interactive Visual Gym Sec. 3.1): the session's
state as nodes with attributes and typed edges, rebuilt after every command. Nodes: the device (its logic's structured attributes),
parts (joint, opening), controls (joint, label, level), displays (text), regions, objects, containers (ledger rows that are no
entity; every ledger row's node also carries unit / capacity / total / flags and the logic's `container_attrs`), the two hands and
the substances some container holds. Edges: `at` (object → region or "home"),
`held_by` (object → hand), `contains` (container → substance, amount, unit) and `locked_in` (a locked ledger row → its place).
Pure functions of (SceneGraph, State, DeviceLogic): nothing is stored here; `diff` is what one command changed."""
import math

import numpy as np

from device_video.semantic.ledger import SUBSTANCE_WORDS

NODE_KINDS = ("device", "part", "control", "display", "region", "object", "container", "hand", "substance")
EDGE_TYPES = ("at", "held_by", "contains", "locked_in")
HANDS = ("left", "right")


def _jsonable(v):
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (float, np.floating)):
        return round(float(v), 4)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, np.ndarray):
        return [_jsonable(x) for x in v.tolist()]
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_jsonable(x) for x in v]
    return v


def place_of(graph, anchor):
    """The graph node an object's place anchor stands for: "home" for its counter spot, else the region that owns the anchor."""
    if anchor is None:
        raise KeyError("no place anchor")
    if anchor.startswith("prop_home."):
        return "home"
    e = graph.by_id.get(anchor)
    if e is None or e.kind != "region":
        regions = sorted(x.id for x in graph.of_kind("region"))
        raise KeyError(f"{anchor!r} is not a place; regions of {graph.scene_name}: {', '.join(regions)}")
    return anchor


def build(graph, state, logic, t):
    """{"t", "nodes": {id: {"kind", "attrs"}}, "edges": [{"type", "from", "to", "attrs"}]}, JSON-serializable."""
    nodes, edges = {}, []
    dev_attrs = dict(logic.graph_attrs())
    displays = dev_attrs.pop("displays", {}) or {}
    for e in graph.entities:
        if e.kind == "device":
            nodes[e.id] = {"kind": "device", "attrs": dev_attrs}
        elif e.kind == "part":
            c = e.control
            q = float(state.joints.get(e.part, 0.0))
            nodes[e.id] = {"kind": "part", "attrs": {"joint": q, "open": (q - c["closed"]) / (c["open"] - c["closed"])}}
        elif e.kind == "control":
            q = float(state.joints.get(e.part, 0.0))
            attrs = {"joint": q, "label": e.label}
            if e.control.get("level_deg"):
                attrs["level"] = int(round(q / math.radians(e.control["level_deg"])))
            nodes[e.id] = {"kind": "control", "attrs": attrs}
        elif e.kind == "display":
            nodes[e.id] = {"kind": "display", "attrs": {"text": displays.get(e.extra["display"])}}
        elif e.kind in ("region", "object"):
            nodes[e.id] = {"kind": e.kind, "attrs": {}}
    L = logic.ledger
    if L is not None:
        absent = getattr(logic, "absent", ())                                 # cup variants not on the counter: no node (coffee_sim_realism Task 6)
        for cid in L.unit:
            if cid in absent:
                continue
            node = nodes.setdefault(cid, {"kind": "container", "attrs": {}})
            node["attrs"].update({"unit": L.unit[cid], "capacity": L.capacity[cid], "total": L.total(cid)})
            node["attrs"].update({flag: bool(v) for flag, v in L.flags[cid].items()})
            node["attrs"].update(logic.container_attrs(cid))               # the logic's own attributes of the row (coffee: grounds_g, clean, …)
            for sub, amount in L.contents[cid].items():
                if amount > 0:
                    nodes.setdefault(sub, {"kind": "substance", "attrs": {"words": SUBSTANCE_WORDS[sub]}})
                    edges.append({"type": "contains", "from": cid, "to": sub, "attrs": {"amount": amount, "unit": L.unit[cid]}})
            if L.flags[cid].get("locked"):
                edges.append({"type": "locked_in", "from": cid, "to": place_of(graph, state.obj_at[cid]), "attrs": {}})
    for h in HANDS:
        nodes[f"{h}_hand"] = {"kind": "hand", "attrs": {"holds": state.held.get(h), "at": state.hands_at.get(h)}}
    for obj, anchor in state.obj_at.items():
        edges.append({"type": "at", "from": obj, "to": place_of(graph, anchor), "attrs": {}})
    for h, obj in state.held.items():
        edges.append({"type": "held_by", "from": obj, "to": f"{h}_hand", "attrs": {}})
    return {"t": round(float(t), 4), "nodes": _jsonable(nodes), "edges": _jsonable(edges)}


def _key(e):
    return (e["type"], e["from"], e["to"])


def diff(before, after):
    """What changed between two graphs: per node the attributes [old, new]; edges added, removed, and changed (attrs [old, new])."""
    nodes = {}
    for nid, n in after["nodes"].items():
        b = before["nodes"].get(nid, {"attrs": {}})["attrs"]
        changed = {k: [b.get(k), v] for k, v in n["attrs"].items() if b.get(k) != v}
        if changed:
            nodes[nid] = changed
    bmap = {_key(e): e for e in before["edges"]}
    amap = {_key(e): e for e in after["edges"]}
    added = [e for k, e in amap.items() if k not in bmap]
    removed = [e for k, e in bmap.items() if k not in amap]
    changed = []
    for k, e in amap.items():
        if k in bmap and bmap[k]["attrs"] != e["attrs"]:
            keys = sorted(set(bmap[k]["attrs"]) | set(e["attrs"]))
            changed.append({"type": e["type"], "from": e["from"], "to": e["to"],
                            "attrs": {a: [bmap[k]["attrs"].get(a), e["attrs"].get(a)] for a in keys if bmap[k]["attrs"].get(a) != e["attrs"].get(a)}})
    return {"nodes": nodes, "edges": {"added": added, "removed": removed, "changed": changed}}


def device_node(g):
    return next(i for i, n in g["nodes"].items() if n["kind"] == "device")


def node_attr(g, node_id, path):
    """A node attribute by dotted path ("levels.fl"); "device" names the device node. KeyError lists the valid names."""
    if node_id == "device":
        node_id = device_node(g)
    if node_id not in g["nodes"]:
        raise KeyError(f"no node {node_id!r}; nodes: {', '.join(sorted(g['nodes']))}")
    cur = g["nodes"][node_id]["attrs"]
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            valid = ", ".join(sorted(cur)) if isinstance(cur, dict) else "none (not a mapping)"
            raise KeyError(f"{node_id}: no attribute {path!r}; valid: {valid}")
        cur = cur[part]
    return cur


def edges_from(g, type, from_id):
    return [e for e in g["edges"] if e["type"] == type and e["from"] == from_id]
