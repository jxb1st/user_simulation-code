import json
from pathlib import Path

import numpy as np

from device_video import devices, mjcf, transforms as T

MW032 = Path("/gpfs/scrubbed/jxb1st/human_device/assets/raw/robocasa/extracted/fixtures/microwaves/Microwave032/model.xml")


def test_describe_is_json_serializable_and_complete(tmp_path):
    d = devices.describe_mjcf(MW032)
    json.dumps(d)                                   # plain lists/floats/strings only
    assert d["source"] == str(MW032) and d["units"] == "m" and d["quaternion_order"] == "wxyz"
    names = [b["name"] for b in d["bodies"]]
    assert "door" in names and "Button001" in names and "Disc001" in names
    door = next(b for b in d["bodies"] if b["name"] == "door")
    assert door["parent"] == "object"
    assert len(door["world_pos"]) == 3 and len(door["world_quat"]) == 4
    j = door["joints"][0]
    assert j["name"] == "microjoint" and j["type"] == "hinge"
    assert len(j["world_pivot"]) == 3 and abs(np.linalg.norm(j["world_axis"]) - 1) < 1e-9
    vis = door["visual_geoms"][0]
    assert vis["mesh_file"].endswith(".obj") and Path(vis["mesh_file"]).is_absolute() and Path(vis["mesh_file"]).exists()
    assert vis["material"] in d["materials"]
    assert all(Path(m["texture_file"]).exists() for m in d["materials"].values() if m["texture_file"])


def test_geom_world_pose_composes_body_pose():
    d = devices.describe_mjcf(MW032)
    m = mjcf.load(MW032)
    door = next(b for b in d["bodies"] if b["name"] == "door")
    col = door["collision_geoms"][0]
    bpos, bquat = mjcf.world_pose(m, "door")
    gpos, gquat = T.compose(bpos, bquat, m.body("door").collision_geoms[0].pos, m.body("door").collision_geoms[0].quat_wxyz)
    assert np.allclose(col["world_pos"], gpos, atol=1e-9) and np.allclose(col["world_quat"], gquat, atol=1e-9)


def test_button_bodies_are_candidates_for_contact_dynamics():
    d = devices.describe_mjcf(MW032)
    slides = [(b["name"], j) for b in d["bodies"] for j in b["joints"] if j["type"] == "slide"]
    assert [n for n, _ in slides] == ["Button001", "Button002"]
    assert all(abs(j["range"][1] - 0.003) < 1e-9 for _, j in slides)
