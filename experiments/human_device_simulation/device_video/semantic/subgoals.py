"""Sub-goals: conditions over the scene graph (design 2026-10-18-scene-graph-subgoals-design.md Sec. 7; Interactive Visual Gym Sec. 3.1,
"sub-goals defined by conditions over partial graph state"). A program lists them under `subgoals:`; each is a conjunction of atoms:

    {node: <id or "device">, attr: <name or dotted path>, is: v | not: v | min: v | max: v}
    {edge: at | held_by | contains | locked_in, from: <id>, to: <id> | home | none [, min: v | max: v]}   # min/max: contains amounts

`when: once` is a milestone — satisfied by a false → true transition at a command index ≥ 1 (a state that already holds before
the first command is not a milestone); `when: end` (the default) must hold after the last command, and the record says from which
command on it held. Everything is validated against the initial graph when the program is loaded; nothing is guessed."""
from dataclasses import dataclass, field
from pathlib import Path

from device_video.semantic.ledger import SUBSTANCE_WORDS
from device_video.semantic.scene_graph import EDGE_TYPES, device_node, edges_from, node_attr

WHEN = ("once", "end")
NODE_OPS = ("is", "not", "min", "max")


class SubgoalError(ValueError):
    """A sub-goal that cannot be evaluated on this scene: unknown node, attribute, edge, substance or key."""


@dataclass
class Atom:
    kind: str                      # node | edge
    node: str = None               # node atom: the resolved node id
    attr: str = None               # node atom: dotted attribute path
    edge: str = None               # edge atom: the edge type
    src: str = None                # edge atom: from
    dst: str = None                # edge atom: to ("home" | "none" | node or substance id)
    op: str = None                 # node: is | not | min | max; edge: None (exists) | none (no such edge) | min | max
    value: object = None

    def as_dict(self):
        """The atom as written in a program, node ids resolved ("device" → the device node)."""
        if self.kind == "node":
            return {"node": self.node, "attr": self.attr, self.op: self.value}
        d = {"edge": self.edge, "from": self.src, "to": self.dst}
        if self.op in ("min", "max"):
            d[self.op] = self.value
        return d


@dataclass
class Subgoal:
    id: str
    words: str
    when: str
    atoms: list = field(default_factory=list)


def load(prog, graph0):
    """The program's sub-goals validated against the initial graph; None when the program has no `subgoals` key."""
    if "subgoals" not in prog:
        return None
    raw = prog["subgoals"]
    if not isinstance(raw, list) or not raw:
        raise SubgoalError("subgoals: a non-empty list of {id, words, when, all}")
    nodes = graph0["nodes"]
    dev = device_node(graph0)
    out, seen = [], set()
    for i, sg in enumerate(raw):
        where = f"subgoal {sg.get('id', i)!r}" if isinstance(sg, dict) else f"subgoal #{i}"
        if not isinstance(sg, dict):
            raise SubgoalError(f"{where}: must be a mapping {{id, words, when, all}}")
        extra = sorted(set(sg) - {"id", "words", "when", "all"})
        if extra:
            raise SubgoalError(f"{where}: unknown key(s) {extra}; allowed: id, words, when, all")
        for k in ("id", "words", "all"):
            if k not in sg:
                raise SubgoalError(f"{where}: missing {k!r}")
        for k in ("id", "words"):
            if not isinstance(sg[k], str):                                      # yaml reads a bare on / off / yes / no as a boolean
                raise SubgoalError(f"{where}: {k} must be a string, got {sg[k]!r} (quote it)")
        when = sg.get("when", "end")
        if when not in WHEN:
            raise SubgoalError(f"{where}: when must be once or end, got {when!r}")
        if sg["id"] in seen:
            raise SubgoalError(f"{where}: duplicate id")
        seen.add(sg["id"])
        if not isinstance(sg["all"], list) or not sg["all"]:
            raise SubgoalError(f"{where}: 'all' must be a non-empty list of atoms")
        out.append(Subgoal(id=str(sg["id"]), words=str(sg["words"]), when=when, atoms=[_parse_atom(a, where, graph0, nodes, dev) for a in sg["all"]]))
    return out


def _parse_atom(a, where, graph0, nodes, dev):
    if not isinstance(a, dict):
        raise SubgoalError(f"{where}: an atom is a mapping, got {a!r}")
    if "node" in a:
        extra = sorted(set(a) - {"node", "attr", *NODE_OPS})
        if extra:
            raise SubgoalError(f"{where}: node atom has unknown key(s) {extra}; allowed: node, attr, is, not, min, max")
        if "attr" not in a:
            raise SubgoalError(f"{where}: node atom on {a['node']!r} needs 'attr'")
        ops = [k for k in NODE_OPS if k in a]
        if len(ops) != 1:
            raise SubgoalError(f"{where}: a node atom needs exactly one of is, not, min, max (got {ops})")
        node = dev if a["node"] == "device" else a["node"]
        if node not in nodes:
            raise SubgoalError(f"{where}: no node {a['node']!r}; nodes: {', '.join(sorted(nodes))} (or 'device')")
        try:
            node_attr(graph0, node, a["attr"])
        except KeyError as e:
            raise SubgoalError(f"{where}: {e.args[0]}") from None
        return Atom(kind="node", node=node, attr=a["attr"], op=ops[0], value=a[ops[0]])
    if "edge" in a:
        extra = sorted(set(a) - {"edge", "from", "to", "min", "max"})
        if extra:
            raise SubgoalError(f"{where}: edge atom has unknown key(s) {extra}; allowed: edge, from, to, min, max")
        for k in ("from", "to"):
            if k not in a:
                raise SubgoalError(f"{where}: edge atom needs {k!r}")
        if a["edge"] not in EDGE_TYPES:
            raise SubgoalError(f"{where}: unknown edge {a['edge']!r}; edges: {', '.join(EDGE_TYPES)}")
        if a["from"] not in nodes:
            raise SubgoalError(f"{where}: no node {a['from']!r}; nodes: {', '.join(sorted(nodes))}")
        to = a["to"]
        if a["edge"] == "contains":
            if to != "none" and to not in SUBSTANCE_WORDS:
                raise SubgoalError(f"{where}: no substance {to!r}; substances: {', '.join(SUBSTANCE_WORDS)} (or none)")
        elif to not in nodes and to != "none" and not (to == "home" and a["edge"] == "at"):
            raise SubgoalError(f"{where}: no node {to!r} for {a['edge']}; nodes: {', '.join(sorted(nodes))}" + (" (or home, none)" if a["edge"] == "at" else " (or none)"))
        ops = [k for k in ("min", "max") if k in a]
        if len(ops) > 1:
            raise SubgoalError(f"{where}: an edge atom takes at most one of min, max")
        if ops and a["edge"] != "contains":
            raise SubgoalError(f"{where}: min/max apply only to contains edges (amounts), not to {a['edge']}")
        if ops and to == "none":
            raise SubgoalError(f"{where}: min/max make no sense with to: none")
        op = ops[0] if ops else ("none" if to == "none" else None)
        return Atom(kind="edge", edge=a["edge"], src=a["from"], dst=to, op=op, value=a[ops[0]] if ops else None)
    raise SubgoalError(f"{where}: an atom is {{node, attr, is|not|min|max}} or {{edge, from, to[, min|max]}}; got keys {sorted(a)}")


OPS = {"is": "=", "not": "≠", "min": "≥", "max": "≤"}


def _lit(v):
    """A value as the sub-goal language prints it: true / false / none, numbers as written, strings quoted."""
    if v is None:
        return "none"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return f"{v:g}"
    return f'"{v}"'


def atom_text(d):
    """One atom (an `as_dict` mapping) in one line: `door.open ≤ 0.05`, `at(bowl, cavity_place)`, `contains(glass, ice) ≥ 75`."""
    if "node" in d:
        op = next(k for k in NODE_OPS if k in d)
        return f"{d['node']}.{d['attr']} {OPS[op]} {_lit(d[op])}"
    text = f"{d['edge']}({d['from']}, {d['to']})"
    op = next((k for k in ("min", "max") if k in d), None)
    return text if op is None else f"{text} {OPS[op]} {_lit(d[op])}"


def _number(v, what):
    """A threshold's operand: None (a counter before its first event) is "not met" and returns None; anything else non-numeric is an error."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise SubgoalError(f"{what}: min/max need a number, got {v!r}")
    return v


def holds(atom, g):
    """Whether one atom is true on graph `g`."""
    if atom.kind == "node":
        v = node_attr(g, atom.node, atom.attr)
        if atom.op == "is":
            return v == atom.value
        if atom.op == "not":
            return v != atom.value
        v = _number(v, f"{atom.node}.{atom.attr}")
        if v is None:
            return False
        return v >= atom.value if atom.op == "min" else v <= atom.value
    edges = edges_from(g, atom.edge, atom.src)
    if atom.op == "none":
        return not edges
    edges = [e for e in edges if e["to"] == atom.dst]
    if not edges:
        return False
    if atom.op is None:
        return True
    amount = _number(edges[0]["attrs"].get("amount"), f"{atom.edge}({atom.src}, {atom.dst})")
    if amount is None:
        return False
    return amount >= atom.value if atom.op == "min" else amount <= atom.value


def _at(graphs, k):
    return None if k is None else {"command": k, "t_s": graphs[k]["t"]}


def evaluate(subgoals, graphs, t_ref_s=None):
    """The progress record over the graphs at the command boundaries (index 0 = before the first command). `t_ref_s` is the
    reference duration (the executor's end time, retreat included); default: the last graph's time."""
    out = []
    for sg in subgoals:
        truth = [all(holds(a, g) for a in sg.atoms) for g in graphs]
        if sg.when == "once":
            first = next((k for k in range(1, len(truth)) if truth[k] and not truth[k - 1]), None)
            rec = {"id": sg.id, "words": sg.words, "when": sg.when, "all": [a.as_dict() for a in sg.atoms], "first_true": _at(graphs, first),
                   "holds_from": None, "true_at_end": truth[-1], "satisfied": first is not None}
        else:
            first = next((k for k, t in enumerate(truth) if t), None)
            j = None
            if truth[-1]:
                j = len(truth) - 1
                while j > 0 and truth[j - 1]:
                    j -= 1
            rec = {"id": sg.id, "words": sg.words, "when": sg.when, "all": [a.as_dict() for a in sg.atoms], "first_true": _at(graphs, first),
                   "holds_from": _at(graphs, j), "true_at_end": truth[-1], "satisfied": bool(truth[-1])}
        out.append(rec)
    n_ok = sum(1 for r in out if r["satisfied"])
    return {"subgoals": out, "success": n_ok == len(out), "n_satisfied": n_ok, "n_subgoals": len(out),
            "t_ref_s": round(float(graphs[-1]["t"] if t_ref_s is None else t_ref_s), 4)}


def write_table(rows, path):
    """results table: one row per task program."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["| program | device | sub-goals | satisfied | success | t_ref_s |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['program']} | {r['device']} | {r['n_subgoals']} | {r['n_satisfied']} | {'yes' if r['success'] else 'no'} | {float(r['t_ref_s']):g} |")
    path.write_text("\n".join(lines) + "\n")
    return path
