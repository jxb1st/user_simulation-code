"""effect_diff.py A.png B.png [--bbox x0 y0 x1 y1 | --bbox-from vis_a.json [vis_b.json ...]] [--label text]
Difference between two frames (the end frames of two neighbouring sweep values, effect close-up view) inside the subject's box:
the fraction of its pixels that moved by more than DIFF_THRESHOLD (8/255) and, for information, the mean absolute RGB difference;
prints `changed=0.135 (at least 0.10) mean=0.0199 ok` and exits 1 below device_video.visibility.CHANGED_FRACTION.
--save <json> --set <set id> --pair <run a> <run b> appends one row to a JSON list (created when missing), also for a failing pair:
{set, pair: [a, b], view (--view, default "detail": the view the end frames come from), changed, diff (= changed, the key
device_video/sweep_page.load_diffs reads), mean, threshold, ok}; pair elements are
run ids (<program>_seed<N>) of two neighbouring values of the set.
--bbox-from takes the union of the `bbox` fields of the given visibility JSONs (a probe report or a check_frames rows list)."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from device_video.visibility import CHANGED_FRACTION, DIFF_THRESHOLD, changed_fraction, frame_diff, union_bbox  # noqa: E402


def boxes_of(path):
    d = json.loads(Path(path).read_text())
    rows = d if isinstance(d, list) else [d]
    return [r.get("bbox") for r in rows]


def save_row(path, row):
    """Append `row` to the JSON list at `path` (created, with its directory, when missing)."""
    path = Path(path)
    rows = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(rows, list):
        raise ValueError(f"{path}: a list of rows expected")
    rows.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--bbox", type=int, nargs=4)
    ap.add_argument("--bbox-from", nargs="+")
    ap.add_argument("--label", default="")
    ap.add_argument("--save"); ap.add_argument("--set"); ap.add_argument("--pair", nargs=2)
    ap.add_argument("--view", default="detail", choices=["external", "ego", "detail"], help="the view the two end frames were rendered from (saved in the row)")
    a = ap.parse_args()
    if a.save and not (a.set and a.pair):
        ap.error("--save needs --set and --pair")
    bbox = a.bbox
    if a.bbox_from:
        bbox = union_bbox([b for p in a.bbox_from for b in boxes_of(p)])
    c, d = changed_fraction(a.a, a.b, bbox), frame_diff(a.a, a.b, bbox)
    ok = c >= CHANGED_FRACTION
    print(f"{a.label + ': ' if a.label else ''}changed={c:.3f} (at least {CHANGED_FRACTION:.2f} of the box, per pixel > {DIFF_THRESHOLD:.4f}) mean={d:.4f} bbox={bbox} {'ok' if ok else 'TOO SMALL'}")
    if a.save:
        save_row(a.save, {"set": a.set, "pair": a.pair, "view": a.view, "changed": c, "diff": c, "mean": d, "threshold": CHANGED_FRACTION, "ok": bool(ok)})
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
