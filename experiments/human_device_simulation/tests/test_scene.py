import numpy as np
import pytest

from device_video import scene


def test_load_scene_and_device():
    sc, dev = scene.load("microwave")
    assert sc["scene_id"] == "kitchen_microwave" and dev["device_id"].startswith("microwave")


def test_device_world_transform_puts_bottom_on_the_counter():
    sc, dev = scene.load("microwave")
    pos, quat = scene.device_world_transform(sc, dev)
    assert np.allclose(pos[:2], sc["device_pose"]["position_xy_m"])
    assert abs(pos[2] - (sc["support"]["top_z_m"] + dev["placement"]["bottom_offset_m"])) < 1e-9
    assert np.allclose(quat, [1, 0, 0, 0])


def test_anchor_world_composes_device_pose():
    sc, dev = scene.load("microwave")
    a = scene.anchor_world(sc, dev, "start_button_face")
    pos, _ = scene.device_world_transform(sc, dev)
    assert np.allclose(a["position"], np.asarray(pos) + np.asarray(dev["anchors"]["start_button_face"]["position_m"]))
    assert np.allclose(a["normal"], [0, -1, 0])          # device front faces -Y and yaw is 0
    assert a["parent_part"] == "body"


def test_anchor_world_rotates_with_yaw():
    sc, dev = scene.load("microwave")
    sc["device_pose"]["yaw_rad"] = np.pi / 2            # device front now faces +X
    a = scene.anchor_world(sc, dev, "start_button_face")
    assert np.allclose(a["normal"], [1, 0, 0], atol=1e-9)


def test_human_world_transform_faces_plus_y():
    sc, _ = scene.load("microwave")
    pos, quat = scene.human_world_transform(sc)
    assert np.allclose(pos[:2], sc["human"]["stand_position_m"]) and pos[2] == 0.0
    fwd = scene.rotate(quat, [0, -1, 0])                 # MPFB faces -Y in its own frame
    assert np.allclose(fwd, [0, 1, 0], atol=1e-9)


def test_unknown_anchor_raises():
    sc, dev = scene.load("microwave")
    with pytest.raises(KeyError, match="no_such_anchor"):
        scene.anchor_world(sc, dev, "no_such_anchor")


def test_resolve_for_blender_is_complete_and_serializable(tmp_path):
    import json
    sc, dev = scene.load("microwave")
    r = scene.resolve_for_blender(sc, dev)
    json.dumps(r)
    assert r["device"]["blend"].endswith(".blend") and r["device"]["root_object"] == "dev.microwave.object"
    assert len(r["device"]["world_pos"]) == 3 and len(r["device"]["world_quat"]) == 4
    assert "start_button_face" in r["device"]["anchors_world"] and "start_button" in r["device"]["pivots_world"]
    assert r["human"]["blend"].endswith("human_rig_ik.blend") and r["human"]["armature_object"] == "Human.rig"
    assert r["human"]["world_quat"][0] == pytest.approx(0.0, abs=1e-9)      # 180° yaw: w ≈ 0
    assert set(r["cameras"]) == {"external", "ego", "detail"} and r["fps"] == 30


def test_resolve_includes_props_on_the_support():
    sc, dev = scene.load("microwave")
    r = scene.resolve_for_blender(sc, dev)
    assert r["props_blend"].endswith("props.blend")
    bowl = next(p for p in r["props"] if p["id"] == "bowl")
    assert bowl["object"] == "prop.bowl" and bowl["world_pos"][2] == sc["support"]["top_z_m"]
    assert np.allclose(bowl["world_pos"][:2], sc["props"][0]["position_xy_m"])
    g = bowl["grasps_world"]["rim_pinch_right"]
    assert np.allclose(g["position"], np.asarray(bowl["world_pos"]) + [0.078, 0.0, 0.055])
    assert bowl["mass_kg"] == 0.35 and bowl["grasps_world"]["rim_pinch_right"]["grip_template"] == "pinch"
