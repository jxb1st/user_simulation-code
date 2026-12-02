#!/bin/bash
# Creates the project Python environment (CLAUDE.md: envs under the project conda path, python -m pip).
set -euo pipefail
ENV=/gpfs/projects/embodied3d/jianxu/conda/envs/human_device
export CONDA_PKGS_DIRS=/gpfs/scrubbed/jxb1st/conda_pkgs_human_device
HERE=$(cd "$(dirname "$0")/.." && pwd)
if [ ! -x "$ENV/bin/python" ]; then
  conda create -y -p "$ENV" python=3.11
fi
"$ENV/bin/python" -m pip install --upgrade pip
"$ENV/bin/python" -m pip install -r "$HERE/requirements.txt"
"$ENV/bin/python" -m pip freeze > "$HERE/requirements.lock.txt"
"$ENV/bin/python" -c "import mujoco, numpy, yaml, PIL, scipy; print('mujoco', mujoco.__version__, 'numpy', numpy.__version__, 'scipy', scipy.__version__)"
echo INSTALL_ENV_DONE
