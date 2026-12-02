# M1 Assets, Device Adapters and Human Rig Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import, audit and prepare the production human (MPFB, clothed, finger-rigged, with IK) and both devices (RoboCasa microwave; generic printer) as Blender scenes plus device adapters (part/joint/anchor YAML and MuJoCo part models), passing Gates B and C of the spec.

**Architecture:** Blender scripts under `blender/` build the human and the devices headless and save `.blend` files plus measured YAML adapters under `assets/processed/`; `device_video/mjcf.py` and `device_video/transforms.py` give the Python side a reading of MJCF files and a single quaternion convention; `device_video/assets.py` writes the audit report from `config/assets.yaml` and the files on disk. Everything measured (pivots, bounds, anchors) is written by scripts from the asset, never typed in.

**Tech Stack:** Blender 4.5.14 + MPFB 2.0.17 (extension, installed), Python env (`mujoco 3.5.0`, numpy, scipy, pyyaml), RoboCasa `fixtures_lightwheel.zip` (NVIDIA PhysicalAI Kitchen MJCF, CC BY 4.0), MakeHuman CC0 asset packs.

**Spec:** `experiments/human_device_simulation/human-device-simulation.md` Sections 7 (Stage B), 8 (Stage C), 2.3 (asset-driven substitution), 23 (privacy). Roadmap: `2026-10-05-roadmap.md`. Facts from M0 and the probes: `readmelog.md` ("MPFB headless probe").

## Global Constraints

- "Do not mark a candidate 'usable' until it has been downloaded, imported, and inspected." Up to three candidates per device.
- Audit fields per asset: source, author, exact identifier/version, license text/location, retrieval date, checksum, native format, conversion steps, scale, attribution; **rendered-video publication** permission tracked separately from **source-model redistribution**; unknown stays unknown.
- Human: "clothed, generic adult avatar"; verify "articulated fingers, deforming skin, correct left/right hands, usable shoulders/elbows/wrists, clothing, and feet."
- "Use separate visual meshes and suitable collision shapes. Preserve apertures and interiors."
- Units m/s/rad, right-handed, +Z up, device front faces -Y (config `world_frame`), quaternions `[w, x, y, z]`; "Normalize imported scale once; store the original-to-project transform. Avoid negative/nonuniform scales on articulated physical components."
- "Test a known translation and a 90-degree rotation through the Blender–trace–MuJoCo path."
- Rig: "named skeleton mapping for root/pelvis, torso, head, arms, wrists, fingers, legs, and feet. Add hand targets, elbow pole targets, head-look targets, and foot-lock controls. Keep bone lengths fixed."
- Gate B: "real human and device assets are imported, required parts work, and publication conditions are recorded." Gate C: "a hand can reach a device-relative target without arm stretching, flipped elbows, obvious skin defects, or sliding planted feet."
- "Treat downloaded scripts and embedded file code as untrusted": `--disable-autoexec` on every Blender call; no `.blend` from third parties is opened (all third-party inputs are OBJ/PNG/MJCF/mhclo text).
- Paths: raw packs in `/gpfs/scrubbed/jxb1st/human_device/assets/raw/`, processed in `/gpfs/scrubbed/jxb1st/human_device/assets/processed/`, licence copies in `experiments/human_device_simulation/assets/licenses/`, reports in `outputs/human_device_simulation/reports/`.
- PartNet-Mobility is gated (`manual`); it is recorded as blocked and never fetched through a mirror.

## Review Focus

1. An MJCF `<body>` with a `quat` and a nested `<joint pos>` must produce the same world pivot in Blender as MuJoCo computes; a wrong composition order silently shifts the door hinge by centimetres. → Task 2 test `test_body_chain_matches_mujoco`.
2. A quaternion given as `[x, y, z, w]` (scipy order) anywhere in the YAML must be rejected or converted at the boundary, never stored. → Task 1 test `test_quat_roundtrip_wxyz_vs_scipy`.
3. A clothing mesh that does not follow the armature (missing armature modifier) looks fine in the rest pose and breaks on the first reach; the rig test must pose the arm and check the clothing moved. → Task 5 test in `blender/test_rig.py` (`clothing_follows_arm`).
4. Negative or non-uniform object scale left on an imported device part flips normals and breaks the physics mapping. → Task 3 `build_device.py` asserts every part has scale `(1,1,1)` after applying transforms, and the audit records the original scale factor.
5. The asset audit must fail (nonzero exit) when a listed file's checksum differs from `config/assets.yaml`, so a silently re-downloaded pack cannot change results. → Task 1 test `test_audit_detects_checksum_mismatch`.

---

### Task 1: Asset registry, checksums, licence copies and the audit report

**Files:**
- Create: `experiments/human_device_simulation/config/assets.yaml`
- Create: `experiments/human_device_simulation/device_video/assets.py`
- Create: `experiments/human_device_simulation/device_video/transforms.py`
- Create: `experiments/human_device_simulation/assets/licenses/{CC0-1.0.txt, CC-BY-4.0.txt, GPL-3.0.txt, ATTRIBUTION.md}`
- Modify: `experiments/human_device_simulation/device_video/cli.py` (wire `assets audit`)
- Test: `tests/test_assets.py`, `tests/test_transforms.py`

**Interfaces:**
- Produces: `assets.load_registry() -> dict` (parsed `config/assets.yaml`), `assets.verify_checksums(registry, raw_root) -> list[dict]` (one row per file: `name, path, expected, actual, ok`), `assets.write_audit(registry, rows, out_md: Path) -> Path`, `assets.audit_main(out: str) -> int` (0 iff all checksums ok and every asset has `publication_video` and `redistribution_source` set to one of `allowed | allowed_with_attribution | unknown | blocked`).
- Produces: `transforms.quat_wxyz_to_scipy(q) -> np.ndarray` (`[x,y,z,w]`), `transforms.quat_scipy_to_wxyz(q)`, `transforms.quat_wxyz_to_matrix(q) -> 3x3`, `transforms.compose(pos_a, quat_a, pos_b, quat_b) -> (pos, quat)` (world of B given B expressed in A; both wxyz), `transforms.euler_xyz_to_wxyz(rx, ry, rz)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_transforms.py
import numpy as np
from scipy.spatial.transform import Rotation as R
from device_video import transforms as T

def test_quat_roundtrip_wxyz_vs_scipy():
    q = np.array([0.7071068, 0.0, 0.7071068, 0.0])          # wxyz: 90° about Y
    s = T.quat_wxyz_to_scipy(q)
    assert np.allclose(s, [0.0, 0.7071068, 0.0, 0.7071068])  # scipy is xyzw
    assert np.allclose(T.quat_scipy_to_wxyz(s), q)

def test_matrix_matches_scipy():
    q = T.euler_xyz_to_wxyz(0.3, -0.2, 1.1)
    m = T.quat_wxyz_to_matrix(q)
    assert np.allclose(m, R.from_euler("xyz", [0.3, -0.2, 1.1]).as_matrix(), atol=1e-9)

def test_compose_translation_and_90deg():
    pa, qa = np.array([1.0, 0.0, 0.0]), T.euler_xyz_to_wxyz(0, 0, np.pi / 2)   # A at x=1, rotated 90° about Z
    pb, qb = np.array([1.0, 0.0, 0.0]), np.array([1.0, 0, 0, 0])              # B at x=1 in A's frame
    p, q = T.compose(pa, qa, pb, qb)
    assert np.allclose(p, [1.0, 1.0, 0.0], atol=1e-9)                          # A's +x is world +y
    assert np.allclose(q, qa, atol=1e-9)
```

```python
# tests/test_assets.py
import hashlib, yaml
from device_video import assets

def _registry(tmp_path, content=b"hello"):
    f = tmp_path / "raw" / "pack.zip"; f.parent.mkdir(); f.write_bytes(content)
    reg = {"assets": [{"id": "pack", "files": [{"path": "pack.zip", "sha256": hashlib.sha256(b"hello").hexdigest()}],
                       "source": "https://example.org", "author": "x", "version": "1", "license": "CC0-1.0",
                       "license_file": "assets/licenses/CC0-1.0.txt", "retrieved": "2026-10-05",
                       "native_format": "zip", "publication_video": "allowed", "redistribution_source": "allowed",
                       "attribution": "none required"}]}
    return reg

def test_verify_checksums_ok(tmp_path):
    rows = assets.verify_checksums(_registry(tmp_path), tmp_path / "raw")
    assert rows == [{"id": "pack", "path": "pack.zip", "expected": rows[0]["expected"], "actual": rows[0]["expected"], "ok": True}]

def test_audit_detects_checksum_mismatch(tmp_path):
    reg = _registry(tmp_path); (tmp_path / "raw" / "pack.zip").write_bytes(b"tampered")
    rows = assets.verify_checksums(reg, tmp_path / "raw")
    assert rows[0]["ok"] is False
    md = assets.write_audit(reg, rows, tmp_path / "audit.md")
    assert "MISMATCH" in md.read_text()

def test_audit_requires_permission_fields(tmp_path):
    reg = _registry(tmp_path); del reg["assets"][0]["publication_video"]
    try:
        assets.check_permissions(reg); assert False, "expected KeyError"
    except KeyError as e:
        assert "publication_video" in str(e)
```

- [ ] **Step 2: Run them to verify they fail** → `$PY -m pytest tests/test_transforms.py tests/test_assets.py -q` → ImportError.

- [ ] **Step 3: Implement `transforms.py`**

```python
# device_video/transforms.py — one quaternion convention for the project: [w, x, y, z]. Convert at library boundaries.
import numpy as np
from scipy.spatial.transform import Rotation as R

def quat_wxyz_to_scipy(q):
    w, x, y, z = q
    return np.array([x, y, z, w], dtype=float)

def quat_scipy_to_wxyz(q):
    x, y, z, w = q
    return np.array([w, x, y, z], dtype=float)

def quat_wxyz_to_matrix(q):
    return R.from_quat(quat_wxyz_to_scipy(q)).as_matrix()

def euler_xyz_to_wxyz(rx, ry, rz):
    return quat_scipy_to_wxyz(R.from_euler("xyz", [rx, ry, rz]).as_quat())

def compose(pos_a, quat_a, pos_b, quat_b):
    """World pose of B when (pos_b, quat_b) is expressed in A's frame; all quaternions wxyz."""
    ra, rb = R.from_quat(quat_wxyz_to_scipy(quat_a)), R.from_quat(quat_wxyz_to_scipy(quat_b))
    pos = np.asarray(pos_a, float) + ra.apply(np.asarray(pos_b, float))
    return pos, quat_scipy_to_wxyz((ra * rb).as_quat())
```

- [ ] **Step 4: Implement `assets.py`** (hashing with `hashlib.sha256` in 1 MiB chunks; `check_permissions` raises `KeyError` naming the asset id and missing field; `write_audit` renders a Markdown table per asset with the fields of the spec and a file table with `OK`/`MISMATCH`; `audit_main` loads the registry, verifies against `cfg["paths"]["assets_raw"]`, writes `outputs/human_device_simulation/reports/asset_audit.md`, prints the mismatches, returns 1 on any mismatch or missing file).

- [ ] **Step 5: Write `config/assets.yaml`** with the real values from this session (fill the sha256 fields from `/gpfs/scrubbed/jxb1st/human_device/assets/raw/SHA256SUMS.txt` and the Blender/MPFB checksums already verified):

```yaml
assets:
  - id: blender
    source: https://download.blender.org/release/Blender4.5/blender-4.5.14-linux-x64.tar.xz
    author: Blender Foundation
    version: "4.5.14 LTS"
    license: GPL-3.0-or-later
    license_file: assets/licenses/GPL-3.0.txt
    retrieved: "2026-10-05"
    native_format: tar.xz
    files: [{path: ../tools/blender-4.5.14-linux-x64.tar.xz, sha256: <from blender-4.5.14.sha256>}]
    publication_video: allowed            # tool, not content
    redistribution_source: allowed
    attribution: "Rendered with Blender 4.5 LTS"
  - id: mpfb
    source: https://extensions.blender.org/add-ons/mpfb/
    author: MakeHuman Community (Joel Palmius et al.)
    version: "2.0.17"
    license: GPL-3.0-or-later
    license_file: assets/licenses/GPL-3.0.txt
    retrieved: "2026-10-05"
    native_format: Blender extension zip
    files: [{path: ../tools/add-on-mpfb-v2.0.17.zip, sha256: 4f0a879d64a39bf646fbf5f53601ac678855da329d650617dca5737548239a87}]
    publication_video: allowed
    redistribution_source: allowed
    attribution: "Character built with MPFB2"
  - id: makehuman_system_assets
    source: https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html
    author: MakeHuman Community
    version: "makehuman_system_assets_cc0.zip (release 2023-07-17)"
    license: CC0-1.0
    license_file: assets/licenses/CC0-1.0.txt
    retrieved: "2026-10-05"
    native_format: MakeHuman mhclo/obj/mhmat/png
    conversion: "unzipped into MPFB user data dir; meshes fitted to the base mesh by MPFB"
    files: [{path: makehuman/makehuman_system_assets_cc0.zip, sha256: <SHA256SUMS>}]
    publication_video: allowed
    redistribution_source: allowed
    attribution: "MakeHuman system assets (CC0)"
  - id: makehuman_clothes_packs
    ... pants01_cc0.zip, shirts01_cc0.zip, shoes01_cc0.zip (CC0, same fields)
  - id: robocasa_fixtures_lightwheel
    source: https://github.com/robocasa/robocasa (box_links_assets.json key fixtures_lightwheel); upstream https://huggingface.co/datasets/nvidia/PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF
    author: NVIDIA / Lightwheel (via RoboCasa)
    version: "fixtures_lightwheel.zip, 529745465 bytes, HF dataset lastModified as recorded in the audit"
    license: CC-BY-4.0
    license_file: assets/licenses/CC-BY-4.0.txt
    retrieved: "2026-10-05"
    native_format: MJCF + OBJ + PNG
    conversion: "selected microwave extracted; OBJ visuals imported into Blender with the MJCF body hierarchy; collision boxes/cylinders kept for MuJoCo"
    files: [{path: robocasa/fixtures_lightwheel.zip, sha256: <SHA256SUMS>}]
    publication_video: allowed_with_attribution
    redistribution_source: allowed_with_attribution
    attribution: "Microwave model from NVIDIA PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF (CC BY 4.0), distributed with RoboCasa"
  - id: partnet_mobility
    source: https://huggingface.co/datasets/sapien-sim/PartNetMobility
    status: blocked            # gated: manual; the user must accept the licence; nothing downloaded
    publication_video: unknown
    redistribution_source: unknown
```

- [ ] **Step 6: Run tests, wire `assets audit` in `cli.py`, run `$PY -m device_video assets audit --out ../../outputs/human_device_simulation/reports/asset_audit.md`** → exit 0, every real file `OK`.

---

### Task 2: MJCF reader with MuJoCo-verified kinematics

**Files:**
- Create: `device_video/mjcf.py`
- Test: `tests/test_mjcf.py`

**Interfaces:**
- Produces: `mjcf.load(path) -> MjcfModel` with `.bodies: list[Body]` (`name, parent, pos (3), quat_wxyz (4), joints: [Joint(name, type, axis, pos, range, limited)], visual_geoms: [Geom(mesh_name, material, pos, quat_wxyz)], collision_geoms: [Geom(type, pos, quat_wxyz, size, name)]`), `.meshes: {name: file}`, `.materials: {name: {texture, rgba}}`, `.textures: {name: file}`; `mjcf.world_pose(model, body_name) -> (pos, quat_wxyz)` using `transforms.compose` along the parent chain.
- Note: RoboCasa models use `<compiler angle="radian"/>`, bodies without names (the outer `<body>`), `class="visual"`/`"collision"`/`"region"` defaults; unnamed bodies get `body_<index>`.

- [ ] **Step 1: Failing test** that loads the real `Microwave011/model.xml` (extracted by the test from the zip into `tmp_path` — `zipfile` members `fixtures/microwaves/Microwave011/model.xml`) and asserts: the door body has one hinge joint named `microjoint` with range `[-pi/2, 0]`, axis `[0,0,1]`, `Disc001` has an unlimited hinge, meshes dict has `door_vis → visuals/door.obj`, and the `test_body_chain_matches_mujoco`: for every body, `mjcf.world_pose` equals `mujoco.MjData.xpos/xquat` after `mj_forward` on the same file (atol 1e-6). The test must skip nothing: if the zip is missing it fails with the path.

- [ ] **Step 2: Implement with `xml.etree.ElementTree`**, resolving `childclass`/`class` defaults for geom `group`/`contype` to classify visual vs collision, and MuJoCo's convention that `quat` defaults to `[1,0,0,0]`, `pos` to `[0,0,0]`.

- [ ] **Step 3: Run the tests** → pass; add one negative test (`quat` with 3 numbers → `ValueError`).

---

### Task 3: Microwave candidates → Blender device scene + adapter YAML

**Files:**
- Create: `blender/build_device.py` (MJCF → Blender: empties per body with world pose, OBJ import per visual geom under its body, textures from `visuals/*.png`, collision shapes as hidden primitives, door pivot empty placed at the joint position with the joint axis as local Z; saves `assets/processed/microwave/<id>.blend` and `<id>_measured.yaml`)
- Create: `blender/turnaround.py` (renders front/side/back/top stills, open and closed door, for any device blend; Cycles GPU on a node or Cycles CPU small on the login node)
- Create: `config/devices/microwave.yaml` (adapter: parts, joints, ranges, anchors; anchor positions filled from `<id>_measured.yaml`)
- Create: `submit_jobs/human_device_simulation_assets.slurm` (turnarounds for 3 microwave candidates + human, Cycles GPU, debug QOS)

**Interfaces:**
- Produces: Blender object naming `dev.<device_id>.<body>` for empties, `dev.<device_id>.<body>.<mesh>` for meshes, `dev.<device_id>.<body>.col.<n>` for collision primitives (hidden in render); custom properties `mjcf_body`, `joint_name`, `joint_axis_local`, `joint_range` on the pivot empties.
- Produces `_measured.yaml`: per part `bbox_min/max` (m, device frame), door handle box centre and size (from the named collision geom `door_handle_main`), `start_button` box centre/size/normal (-Y), cavity bounds (`reg_int`), turntable centre and radius (`tray`).

- [ ] **Step 1: Extract three candidates** (`Microwave011`, `Microwave031`, `Microwave032`) from the zip into `assets_raw/robocasa/extracted/` (zip member names must start with `fixtures/microwaves/<id>/`; reject any member with `..`).
- [ ] **Step 2: Build each**, render turnarounds (open/closed), view them, and pick the one with the clearest handle, visible interior, and readable control panel. Record the comparison in `reports/asset_audit.md` (one paragraph, the two rejected ones with the reason).
- [ ] **Step 3: Write `config/devices/microwave.yaml`** from the chosen `_measured.yaml`:

```yaml
device_id: microwave_robocasa_<id>
source_asset: robocasa_fixtures_lightwheel/<id>
units: meters
frame: {front: "-Y", up: "+Z"}          # verified from the measured door normal
parts:
  body:   {visual_objects: [dev.microwave.object.Body001], joint: null}
  door:   {visual_objects: [dev.microwave.door.door, dev.microwave.door.door_Clear],
           joint_type: hinge, joint_axis_local: [0, 0, 1], joint_pos_m: <measured>, joint_range_rad: [-1.5708, 0.0],
           mechanism_default: assisted_grasp}
  turntable: {visual_objects: [dev.microwave.Disc001.Disc001], joint_type: hinge, joint_axis_local: [0, 0, 1],
              joint_pos_m: <measured>, mechanism_default: device_motor}
  start_button: {visual_objects: [dev.microwave.object.Button0NN], joint_type: slide, joint_axis_local: [0, 1, 0],
                 joint_range_m: [0.0, 0.003], spring_n_per_m: 400, damping: 2, mass_kg: 0.01,
                 mechanism_default: contact_dynamics}
anchors:
  door_handle: {parent_part: door, position_local_m: <measured centre of door_handle_main>, rotation_wxyz: <measured>,
                approach_distance_m: 0.08, grip_template: handle_wrap}
  start_button_face: {parent_part: body, position_local_m: <measured>, normal_local: [0, -1, 0],
                      approach_distance_m: 0.06, grip_template: index_point}
  cavity_place: {parent_part: body, position_local_m: <turntable centre + 0.02 z>, rotation_wxyz: [1,0,0,0]}
```
Which `Button0NN.obj` is the start button is decided by overlap with the MJCF `start_button` collision box (computed in `build_device.py`, not guessed).

---

### Task 4: Generic printer (procedural) → Blender scene + adapter YAML

**Files:**
- Create: `blender/build_printer.py` (parametric desktop inkjet-style printer: bevelled body 0.43×0.34×0.17 m, sliding front paper tray on a slide axis along -Y with 0.18 m travel, paper-stack block inside the tray, control panel strip with 3 buttons (one `power`, one `resume/ok` on a slide joint for contact dynamics), output slot and an authored output sheet path; materials: two-tone plastic with roughness, dark panel, white paper; all parts separate objects named `dev.printer.<part>`; saves `assets/processed/printer/printer_generic.blend` + `printer_generic_measured.yaml`)
- Create: `config/devices/printer.yaml` (same schema as the microwave; `paper_tray` slide joint `contact_dynamics` for push-close, `assisted_grasp` for pull-open; `ok_button` contact slide)
- Record in `reports/asset_audit.md`: PartNet-Mobility blocked (gated), NVIDIA PhysicalAI sets contain no printer, decision = documented generic model; what a later swap to a real asset requires (adapter YAML + visual objects only).

- [ ] Steps: write the script, build, render turnarounds (tray in/out), view them, and iterate on proportions and bevels until the stills read as a printer at 1080p. Acceptance is the spec's: "A documented, well-made generic device is acceptable. A visually crude procedural box is only a development blockout."

---

### Task 5: Production human + rig IK + Gate C pose tests

**Files:**
- Create: `blender/build_human.py` (MPFB: `create_human`, macro settings for a generic adult male, `set_character_skin` with `skins/middleage_caucasian_male` or `young_*` (whichever renders best), eyes/eyebrows/eyelashes/teeth assets, clothes `male_casualsuit0N` (tries 01–06, keeps the one without hem artifacts) + `shoes0N`; `add_builtin_rig(basemesh, "default")`; writes `assets/processed/human/human_rig.blend` and `config/human_rig.yaml` with the bone map)
- Create: `blender/rig_ik.py` (adds to `Human.rig`: `IK_hand.L/R` empties + `IK` constraint on `lowerarm02.*` chain length 4 with pole targets `POLE_elbow.L/R`, `DAMPED_TRACK`/`TRACK_TO` on `head` toward `LOOK_target`, `COPY_LOCATION` foot locks on `foot.L/R` to `FOOT_lock.L/R`, finger curl drivers: a custom property `curl_<finger>` per hand driving `finger{n}-{1..3}` X rotations; saves `human_rig_ik.blend`)
- Create: `blender/test_rig.py` (poses: neutral, reach forward 0.45 m at chest height, reach down 0.3 m, grasp (curl 0.8), press (index point), release; renders each from front and 3/4; measures: wrist-to-target error, elbow pole side (dot product with pole direction > 0), bone length drift, foot displacement, clothing follows the arm (vertices of the shirt sleeve move with the wrist); writes `reports/rig_tests.json` with each metric and `pass` flags against the thresholds of spec 13.1 (wrist error ≤ 5 mm, foot ≤ 10 mm))
- Create: `config/human_rig.yaml`

```yaml
rig: mpfb_default
armature_object: Human.rig
bones:
  root: root
  pelvis: [pelvis.L, pelvis.R]
  spine: [spine05, spine04, spine03, spine02, spine01]    # verified from the probe listing
  neck: [neck01, neck02, neck03]
  head: head
  arm.L: {clavicle: clavicle.L, shoulder: shoulder01.L, upper: [upperarm01.L, upperarm02.L], lower: [lowerarm01.L, lowerarm02.L], wrist: wrist.L}
  fingers.L: {thumb: [finger1-1.L, finger1-2.L, finger1-3.L], index: [finger2-1.L, ...], middle: [...], ring: [...], pinky: [finger5-1.L, ...]}
  leg.L: {upper: [upperleg01.L, upperleg02.L], lower: [lowerleg01.L, lowerleg02.L], foot: foot.L, toes: [toe1-1.L, ...]}
  # .R mirrored
controls: {hand_target: IK_hand.{L,R}, elbow_pole: POLE_elbow.{L,R}, look: LOOK_target, foot_lock: FOOT_lock.{L,R}}
fingertip_bones: {index.L: finger2-3.L, thumb.L: finger1-3.L, ...}    # tail of the last phalanx = fingertip proxy
```

- [ ] Steps: build human → view turnaround → add IK → run `test_rig.py` on the login node (Cycles CPU small stills) → view every pose render → fix (pole placement, chain length, curl axis) until `rig_tests.json` passes → Gate C.

---

### Task 6: Gate B/C record

- `outputs/human_device_simulation/reports/asset_audit.md` complete (human, microwave with candidate comparison, printer decision, PartNet blocked), `rig_tests.json` passing, turnaround/range-of-motion images under `outputs/human_device_simulation/assets_review/`, STATUS.md and the task logs updated with the measured numbers; `results/human_device_simulation/figures/` gets the turnaround contact sheet.
