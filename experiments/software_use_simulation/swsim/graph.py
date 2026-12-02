"""Sub-goals on the Blender scene graph: the device simulation's Atom / Subgoal / holds, with our own loading (objects are created
during a program, so a node may not exist yet: validation checks attribute names against the schema of blender/state.py and a missing
node or sub-key is simply false) and an evaluate that also records `last_true`."""
from device_video.semantic.subgoals import NODE_OPS, WHEN, Atom, Subgoal, SubgoalError, atom_text, holds   # noqa: F401

DEVICE_ATTRS = {"workspace", "shading", "mode", "frame", "frame_start", "frame_end", "active", "selected", "n_objects", "n_materials",
                "proportional", "playing", "sculpt_strokes", "menu", "file"}
OBJECT_ATTRS = {"type", "verts", "faces", "location", "rotation", "scale", "smooth", "selected", "active", "mode", "modifiers", "n_modifiers",
                "modifier_types", "materials", "n_materials", "material", "base_color", "keyframes", "n_keyframes", "keyframe_z_drop",
                "has_geometry_nodes", "nodes", "instances"}
MATERIAL_ATTRS = {"base_color", "users"}


def _schema(node):
    if node == "blender":
        return DEVICE_ATTRS, "the blender node"
    if node.startswith("material:"):
        return MATERIAL_ATTRS, "a material node"
    return OBJECT_ATTRS, "an object node"


def load_subgoals(program):
    """Subgoal list of a Program (roles resolved through program.names); SubgoalError on anything malformed."""
    out, seen = [], set()
    for i, sg in enumerate(program.subgoals_raw or []):
        where = f"{program.id}: subgoal {sg.get('id', i)!r}" if isinstance(sg, dict) else f"{program.id}: subgoal #{i}"
        if not isinstance(sg, dict):
            raise SubgoalError(f"{where}: must be a mapping {{id, words, when, all}}")
        extra = sorted(set(sg) - {"id", "words", "when", "all"})
        if extra:
            raise SubgoalError(f"{where}: unknown key(s) {extra}")
        for k in ("id", "words", "all"):
            if k not in sg:
                raise SubgoalError(f"{where}: missing {k!r}")
        when = sg.get("when", "end")
        if when not in WHEN:
            raise SubgoalError(f"{where}: when must be once or end, got {when!r}")
        if sg["id"] in seen:
            raise SubgoalError(f"{where}: duplicate id")
        seen.add(sg["id"])
        if not isinstance(sg["all"], list) or not sg["all"]:
            raise SubgoalError(f"{where}: 'all' must be a non-empty list of atoms")
        atoms = []
        for a in sg["all"]:
            if not isinstance(a, dict) or "node" not in a or "attr" not in a:
                raise SubgoalError(f"{where}: an atom is {{node, attr, is|not|min|max}}, got {a!r}")
            unknown = sorted(set(a) - {"node", "attr", *NODE_OPS})
            if unknown:
                raise SubgoalError(f"{where}: unknown key(s) {unknown}")
            ops = [k for k in NODE_OPS if k in a]
            if len(ops) != 1:
                raise SubgoalError(f"{where}: exactly one of is, not, min, max (got {ops})")
            node = program.names.get(a["node"], a["node"])
            attrs, kind = _schema(node)
            head = str(a["attr"]).split(".")[0]
            if head not in attrs:
                raise SubgoalError(f"{where}: {kind} has no attribute {head!r}; valid: {', '.join(sorted(attrs))}")
            if ops[0] in ("min", "max") and (isinstance(a[ops[0]], bool) or not isinstance(a[ops[0]], (int, float))):
                raise SubgoalError(f"{where}: min/max need a number, got {a[ops[0]]!r}")
            atoms.append(Atom(kind="node", node=node, attr=str(a["attr"]), op=ops[0], value=a[ops[0]]))
        out.append(Subgoal(id=str(sg["id"]), words=str(sg["words"]), when=when, atoms=atoms))
    return out


def holds_on(atom, g):
    """One atom on one graph: a node that does not exist yet, or a sub-key that is absent (no such modifier), is false."""
    if atom.node not in g["nodes"]:
        return False
    try:
        return bool(holds(atom, g))
    except KeyError:
        return False


def _at(graphs, k):
    return None if k is None else {"command": k, "t_s": graphs[k]["t"]}


def evaluate(subgoals, graphs, t_ref_s=None):
    """The device simulation's progress record (first_true, holds_from, true_at_end, satisfied) plus `last_true`."""
    out = []
    for sg in subgoals:
        truth = [all(holds_on(a, g) for a in sg.atoms) for g in graphs]
        last = next((k for k in range(len(truth) - 1, -1, -1) if truth[k]), None)
        base = {"id": sg.id, "words": sg.words, "when": sg.when, "all": [a.as_dict() for a in sg.atoms], "last_true": _at(graphs, last),
                "true_at_end": truth[-1]}
        if sg.when == "once":
            first = next((k for k in range(1, len(truth)) if truth[k] and not truth[k - 1]), None)
            out.append({**base, "first_true": _at(graphs, first), "holds_from": None, "satisfied": first is not None})
        else:
            first = next((k for k, t in enumerate(truth) if t), None)
            j = None
            if truth[-1]:
                j = len(truth) - 1
                while j > 0 and truth[j - 1]:
                    j -= 1
            out.append({**base, "first_true": _at(graphs, first), "holds_from": _at(graphs, j), "satisfied": bool(truth[-1])})
    n_ok = sum(1 for r in out if r["satisfied"])
    return {"subgoals": out, "success": n_ok == len(out), "n_satisfied": n_ok, "n_subgoals": len(out),
            "t_ref_s": round(float(graphs[-1]["t"] if t_ref_s is None else t_ref_s), 4)}


def state_text(g):
    """One line for a prompt or a log: the window, then every mesh object with what it carries."""
    d = g["nodes"]["blender"]["attrs"]
    parts = [f"t {g['t']:.1f} s", f"{d.get('workspace') or 'no window'}", f"{str(d.get('mode', 'OBJECT')).lower()} mode",
             f"frame {d.get('frame')}", f"active {d.get('active') or 'none'}"]
    for name, n in g["nodes"].items():
        if n["kind"] != "object" or n["attrs"]["type"] != "MESH":
            continue
        a = n["attrs"]
        bits = [f"{a['verts']} verts"]
        if a["modifier_types"]:
            bits.append("modifiers " + "+".join(a["modifier_types"]))
        if a["material"]:
            bits.append(f"material {a['material']}")
        if a["n_keyframes"]:
            bits.append(f"{a['n_keyframes']} keyframes")
        if a["instances"]:
            bits.append(f"{a['instances']} instances")
        bits.append(f"z {a['location']['z']:g}")
        parts.append(f"{name}: " + ", ".join(bits))
    return " · ".join(parts)
