"""Asset registry: checksums, permission fields and the audit report (spec Stage B, section 7.2)."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from device_video.paths import CONFIG_DIR, load_project_config, reports_dir

PERMISSION_FIELDS = ("publication_video", "redistribution_source")
PERMISSION_VALUES = ("allowed", "allowed_with_attribution", "unknown", "blocked")
RECORD_FIELDS = ("source", "author", "version", "license", "license_file", "retrieved", "native_format", "attribution")


def load_registry() -> dict:
    with open(CONFIG_DIR / "assets.yaml") as f:
        return yaml.safe_load(f)


def sha256_file(path, chunk=1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def check_permissions(registry) -> None:
    """Every asset must state both permission fields with a known value; blocked assets need nothing else."""
    for a in registry["assets"]:
        for field in PERMISSION_FIELDS:
            if field not in a:
                raise KeyError(f"asset {a.get('id')!r}: missing required field {field!r}")
            if a[field] not in PERMISSION_VALUES:
                raise ValueError(f"asset {a.get('id')!r}: {field} must be one of {PERMISSION_VALUES}, got {a[field]!r}")
        if a.get("status") == "blocked":
            continue
        for field in RECORD_FIELDS:
            if field not in a:
                raise KeyError(f"asset {a.get('id')!r}: missing required field {field!r}")


def verify_checksums(registry, raw_root) -> list:
    raw_root = Path(raw_root)
    rows = []
    for a in registry["assets"]:
        if a.get("status") == "blocked":
            continue
        for f in a["files"]:
            p = Path(f["path"])
            p = p if p.is_absolute() else raw_root / p
            actual = sha256_file(p) if p.exists() else "missing"
            rows.append({"id": a["id"], "path": f["path"], "expected": f["sha256"], "actual": actual,
                         "ok": actual == f["sha256"]})
    return rows


def write_audit(registry, rows, out_md) -> Path:
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = ["# Asset audit — human_device_simulation", "", f"Generated {now} from `config/assets.yaml`.", "",
             "Permission for **rendered-video publication** and **source-model redistribution** are tracked separately;",
             "`unknown` blocks public distribution of the affected material.", ""]
    for a in registry["assets"]:
        lines += [f"## {a['id']}", ""]
        if a.get("status") == "blocked":
            lines += [f"- status: **blocked** — {a.get('blocked_reason', 'see source')}", f"- source: {a.get('source')}"]
        else:
            for field in RECORD_FIELDS + ("conversion", "scale", "candidate_review"):
                if field in a:
                    lines.append(f"- {field}: {a[field]}")
        for field in PERMISSION_FIELDS:
            lines.append(f"- {field}: **{a[field]}**")
        if a.get("notes"):
            lines.append(f"- notes: {a['notes']}")
        lines.append("")
    lines += ["## File checksums (SHA-256)", "", "| asset | file | status | actual |", "|---|---|---|---|"]
    for r in rows:
        status = "OK" if r["ok"] else "MISMATCH"
        lines.append(f"| {r['id']} | `{r['path']}` | {status} | `{r['actual'][:16]}…` |" if r["actual"] != "missing"
                     else f"| {r['id']} | `{r['path']}` | MISMATCH | missing |")
    lines.append("")
    out_md.write_text("\n".join(lines))
    return out_md


def audit_main(out=None) -> int:
    cfg = load_project_config()
    registry = load_registry()
    check_permissions(registry)
    rows = verify_checksums(registry, cfg["paths"]["assets_raw"])
    out_md = Path(out) if out else reports_dir(cfg) / "asset_audit.md"
    write_audit(registry, rows, out_md)
    out_md.with_suffix(".json").write_text(json.dumps({"rows": rows}, indent=2))
    bad = [r for r in rows if not r["ok"]]
    print(f"assets audit: {len(rows)} files checked, {len(bad)} mismatching/missing → {out_md}")
    for r in bad:
        print(f"  MISMATCH {r['id']} {r['path']}: expected {r['expected'][:12]}…, actual {r['actual'][:12]}")
    return 0 if not bad else 1
