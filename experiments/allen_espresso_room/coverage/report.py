"""The coverage tables: real steps (and manual tasks) by status, the gaps by size. Reads coverage/mapping.yaml, the step files and
config/*.yaml; writes results/allen_espresso_room/tables/coverage.md and prints it. Fails on a step that is unmapped, mapped
twice, or mapped to an unknown gap.

    python -m coverage.report
"""
import collections, json, pathlib
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[3]
EXP = pathlib.Path(__file__).resolve().parents[1]
STEPS = ROOT / "outputs" / "allen_espresso_room" / "steps"
OUT = ROOT / "results" / "allen_espresso_room" / "tables" / "coverage.md"
STATUSES = ("covered", "mechanism", "gap", "out")


def load():
    mapping = yaml.safe_load((EXP / "coverage" / "mapping.yaml").read_text())
    videos = yaml.safe_load((EXP / "config" / "videos.yaml").read_text())["videos"]
    manual = yaml.safe_load((EXP / "config" / "manual_tasks.yaml").read_text())["tasks"]
    return mapping, videos, manual


def check(mapping, videos, manual):
    gaps = mapping["gaps"]
    for v in videos:
        steps = json.loads((STEPS / f"{v['id']}.json").read_text())["steps"]
        rows = mapping["videos"].get(v["id"])
        if rows is None:
            raise SystemExit(f"{v['id']}: no mapping")
        nums = [r[0] for r in rows]
        if sorted(nums) != list(range(1, len(steps) + 1)):
            raise SystemExit(f"{v['id']}: mapped steps {sorted(nums)} vs {len(steps)} extracted")
        for n, status, text in rows:
            if status not in STATUSES:
                raise SystemExit(f"{v['id']} step {n}: status {status!r}")
            if status in ("gap", "out") and text not in gaps:
                raise SystemExit(f"{v['id']} step {n}: unknown gap {text!r}")
    ids = {t["id"] for t in manual}
    if set(mapping["manual"]) != ids:
        raise SystemExit(f"manual mapping differs from the task list: {set(mapping['manual']) ^ ids}")
    for tid, m in mapping["manual"].items():
        for g in m.get("gaps", []):
            if g not in gaps:
                raise SystemExit(f"manual {tid}: unknown gap {g!r}")


def tables(mapping, videos, manual):
    gaps = mapping["gaps"]
    lines = ["# Coverage of the real Linea Classic videos and the Linea Classic S manual by the espresso-room simulation", ""]
    lines += ["Status of a real step: **covered** = one of our sentences does the same; **mechanism** = done, but the machine or the hands "
              "work differently; **gap** = nothing in the simulation does it; **out** = not an interaction to simulate. "
              "Coverage = (covered + mechanism) / (steps − out).", ""]
    lines += ["## Per video", "", "| video | group | steps | covered | mechanism | gap | out | coverage | gaps |", "|---|---|---|---|---|---|---|---|---|"]
    tot = collections.Counter(); gap_count = collections.Counter(); gap_videos = collections.defaultdict(set)
    for v in videos:
        rows = mapping["videos"][v["id"]]
        c = collections.Counter(r[1] for r in rows)
        tot.update(c)
        gl = collections.Counter(r[2] for r in rows if r[1] == "gap")
        for g, k in gl.items():
            gap_count[g] += k; gap_videos[g].add(v["id"])
        denom = len(rows) - c["out"]
        cov = (c["covered"] + c["mechanism"]) / denom if denom else 1.0
        lines.append(f"| {v['title']} ({v['channel']}) | {v['group']} | {len(rows)} | {c['covered']} | {c['mechanism']} | {c['gap']} | {c['out']} "
                     f"| {cov:.0%} | {', '.join(f'{g} ×{k}' for g, k in gl.most_common())} |")
    n = sum(tot.values()); denom = n - tot["out"]
    lines.append(f"| **all {len(videos)} videos** | | **{n}** | **{tot['covered']}** | **{tot['mechanism']}** | **{tot['gap']}** | **{tot['out']}** "
                 f"| **{(tot['covered'] + tot['mechanism']) / denom:.0%}** | |")
    lines += ["", "## Gaps, largest first (real steps nothing in the simulation does)", "", "| gap | steps | videos | what is missing |", "|---|---|---|---|"]
    for g, k in gap_count.most_common():
        lines.append(f"| {g} | {k} | {len(gap_videos[g])} | {gaps[g]} |")
    lines += ["", "## The manual's tasks", "", "| task | kind | page | status | gaps | note |", "|---|---|---|---|---|---|"]
    mc = collections.Counter()
    for t in manual:
        m = mapping["manual"][t["id"]]; mc[m["status"]] += 1
        page = t["page"] if not isinstance(t["page"], list) else ", ".join(map(str, t["page"]))
        lines.append(f"| {t['title']} | {t['kind']} | {page} | {m['status']} | {', '.join(m.get('gaps', []))} | {m.get('note', '')} |")
    k = len(manual) - mc["out"]
    lines.append(f"| **{len(manual)} tasks** | | | **{mc['covered']} covered, {mc['mechanism']} mechanism, {mc['gap']} gap, {mc['out']} out** "
                 f"| | covered + mechanism = {(mc['covered'] + mc['mechanism']) / k:.0%} of the {k} tasks in scope |")
    return "\n".join(lines) + "\n"


def main():
    mapping, videos, manual = load()
    check(mapping, videos, manual)
    md = tables(mapping, videos, manual)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(md)
    print(md)
    print(f"→ {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
