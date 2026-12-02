"""One quaternion convention for the project: [w, x, y, z]. Convert at library boundaries only."""
import numpy as np
from scipy.spatial.transform import Rotation as R


def _check4(q):
    q = np.asarray(q, dtype=float)
    if q.shape != (4,):
        raise ValueError(f"quaternion must have 4 components [w, x, y, z], got shape {q.shape}")
    return q


def quat_wxyz_to_scipy(q):
    w, x, y, z = _check4(q)
    return np.array([x, y, z, w], dtype=float)


def quat_scipy_to_wxyz(q):
    x, y, z, w = _check4(q)
    return np.array([w, x, y, z], dtype=float)


def quat_wxyz_to_matrix(q):
    return R.from_quat(quat_wxyz_to_scipy(q)).as_matrix()


def euler_xyz_to_wxyz(rx, ry, rz):
    return quat_scipy_to_wxyz(R.from_euler("xyz", [rx, ry, rz]).as_quat())


def compose(pos_a, quat_a, pos_b, quat_b):
    """World pose of B when (pos_b, quat_b) is expressed in A's frame; all quaternions wxyz."""
    ra = R.from_quat(quat_wxyz_to_scipy(quat_a))
    rb = R.from_quat(quat_wxyz_to_scipy(quat_b))
    pos = np.asarray(pos_a, float) + ra.apply(np.asarray(pos_b, float))
    return pos, quat_scipy_to_wxyz((ra * rb).as_quat())
