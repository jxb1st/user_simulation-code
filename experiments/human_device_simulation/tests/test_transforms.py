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


def test_quat_must_have_four_components():
    try:
        T.quat_wxyz_to_scipy([1.0, 0.0, 0.0])
        assert False, "expected ValueError"
    except ValueError as e:
        assert "4" in str(e)
