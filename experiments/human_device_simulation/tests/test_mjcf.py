from pathlib import Path

import mujoco
import numpy as np
import pytest

from device_video import mjcf

EXTRACTED = Path("/gpfs/scrubbed/jxb1st/human_device/assets/raw/robocasa/extracted/fixtures/microwaves")
MW011 = EXTRACTED / "Microwave011" / "model.xml"
MW032 = EXTRACTED / "Microwave032" / "model.xml"


def test_assets_present():
    assert MW011.exists() and MW032.exists(), f"extract the microwave candidates first (expected under {EXTRACTED})"


def test_microwave011_structure():
    m = mjcf.load(MW011)
    assert m.meshes["door_vis"] == "visuals/door.obj"
    assert m.textures["Body001_material"] == "visuals/T_BC001.png"
    door = m.body("door")
    assert len(door.joints) == 1
    j = door.joints[0]
    assert j.name == "microjoint" and j.type == "hinge" and j.limited is True
    assert np.allclose(j.axis, [0, 0, 1]) and np.allclose(j.range, [-np.pi / 2, 0.0])
    disc = m.body("Disc001")
    assert disc.joints[0].type == "hinge" and disc.joints[0].limited is False
    assert door.parent == "object"
    assert [g.mesh for g in door.visual_geoms] == ["door_vis"]
    assert any(g.name == "door_handle_main" and g.type == "box" for g in door.collision_geoms)


def test_microwave032_slide_buttons():
    m = mjcf.load(MW032)
    b1 = m.body("Button001")
    assert b1.joints[0].type == "slide" and np.allclose(b1.joints[0].axis, [0, 1, 0])
    assert np.allclose(b1.joints[0].range, [0.0, 0.003])
    knob = m.body("Knob001")
    assert knob.joints[0].type == "hinge"


@pytest.mark.parametrize("path", [MW011, MW032])
def test_body_chain_matches_mujoco(path):
    m = mjcf.load(path)
    model = mujoco.MjModel.from_xml_path(str(path))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    assert len(m.bodies) == model.nbody - 1          # MuJoCo body 0 is the world
    for i, b in enumerate(m.bodies):
        pos, quat = mjcf.world_pose(m, b.name)
        assert np.allclose(pos, data.xpos[i + 1], atol=1e-6), b.name
        q_mj = data.xquat[i + 1]
        assert np.allclose(quat, q_mj, atol=1e-6) or np.allclose(quat, -q_mj, atol=1e-6), b.name


def test_rejects_three_component_quat(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_text('<mujoco><worldbody><body name="a" quat="1 0 0"><geom type="box" size="1 1 1"/></body></worldbody></mujoco>')
    with pytest.raises(ValueError, match="quat"):
        mjcf.load(bad)


ROTATED = """<mujoco><compiler angle="radian"/><worldbody>
  <body name="a" pos="0.1 0.2 0.3" euler="0.3 -0.2 1.1">
    <geom type="box" size="0.05 0.05 0.05"/>
    <body name="b" pos="1 0 0" zaxis="0 1 0">
      <joint name="jb" type="hinge" axis="0 0 1" pos="0.1 0.0 0.05"/>
      <geom type="box" size="0.02 0.02 0.02"/>
      <body name="c" pos="0 0.5 0" axisangle="1 0 0 0.7">
        <joint name="jc" type="slide" axis="1 0 0" pos="0 0 0.1"/>
        <geom type="sphere" size="0.01"/>
      </body>
    </body>
  </body></worldbody></mujoco>"""


def test_rotated_chain_pivots_match_mujoco(tmp_path):
    p = tmp_path / "rot.xml"
    p.write_text(ROTATED)
    m = mjcf.load(p)
    model = mujoco.MjModel.from_xml_path(str(p))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    for body in ("a", "b", "c"):
        bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, body)
        pos, quat = mjcf.world_pose(m, body)
        assert np.allclose(pos, data.xpos[bid], atol=1e-6), body
        assert np.allclose(quat, data.xquat[bid], atol=1e-6) or np.allclose(quat, -data.xquat[bid], atol=1e-6), body
    for body, jname in (("b", "jb"), ("c", "jc")):
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, jname)
        pivot, axis = mjcf.joint_world(m, body, 0)
        assert np.allclose(pivot, data.xanchor[jid], atol=1e-6), jname
        assert np.allclose(axis, data.xaxis[jid], atol=1e-6), jname


def test_euler_degrees_default_and_eulerseq(tmp_path):
    p = tmp_path / "deg.xml"
    p.write_text('<mujoco><compiler eulerseq="zyx"/><worldbody><body name="a" euler="20 -30 45">'
                 '<geom type="box" size="0.1 0.1 0.1"/></body></worldbody></mujoco>')
    m = mjcf.load(p)
    model = mujoco.MjModel.from_xml_path(str(p))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    _, quat = mjcf.world_pose(m, "a")
    assert np.allclose(quat, data.xquat[1], atol=1e-6) or np.allclose(quat, -data.xquat[1], atol=1e-6)


def test_unsupported_mesh_scale_rejected(tmp_path):
    p = tmp_path / "scaled.xml"
    (tmp_path / "m.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    p.write_text('<mujoco><asset><mesh name="m" file="m.obj" scale="2 2 2"/></asset><worldbody><body name="a">'
                 '<geom type="mesh" mesh="m"/></body></worldbody></mujoco>')
    with pytest.raises(NotImplementedError, match="scale"):
        mjcf.load(p)
