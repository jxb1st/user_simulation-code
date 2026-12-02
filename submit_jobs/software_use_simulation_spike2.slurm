#!/bin/bash
#SBATCH --job-name=software_use_simulation_spike2
#SBATCH --account=embodied3d
#SBATCH --partition=gpu-h200-mig
#SBATCH --qos=debug
#SBATCH --gpus=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:15:00
#SBATCH --output=slurm_logs/%x-%j.out
#SBATCH --error=slurm_logs/%x-%j.err
# Spike 2026-11-23: full Blender GUI under a no-root Xvfb (conda-forge CDT package) with Mesa llvmpipe; see tmp/software_use_spike/spike_ui2.py.
mkdir -p slurm_logs
cd /gpfs/projects/embodied3d/jianxu/interactive_model
ENV=/gpfs/projects/embodied3d/jianxu/conda/envs/software_use
XVFB=$(find $ENV -name Xvfb -type f | head -1)
BL=/gpfs/scrubbed/jxb1st/human_device/tools/blender-4.5.14-linux-x64/blender
OUT=outputs/software_use_simulation/spike_$SLURM_JOB_ID; mkdir -p $OUT
echo "node $(hostname -s) cpus $SLURM_CPUS_PER_TASK xvfb $XVFB"
export DISPLAY=:99 LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe LP_NUM_THREADS=$SLURM_CPUS_PER_TASK
export __GLX_VENDOR_LIBRARY_NAME=mesa __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json LIBGL_DRIVERS_PATH=/usr/lib64/dri
XLIB=/gpfs/projects/embodied3d/jianxu/conda/envs/xvfb_libs/lib                       # libcrypto.so.10 (openssl 1.0.2 + symlink) for Xvfb only; never export it globally
FBD=/dev/shm/jxb1st_$SLURM_JOB_ID; mkdir -p $FBD
LD_LIBRARY_PATH=$XLIB $XVFB :99 -screen 0 1920x1080x24 -fbdir $FBD +extension GLX +render -noreset -nolisten tcp -fp built-ins > $OUT/xvfb.log 2>&1 &
XPID=$!; sleep 4; echo "--- xvfb log"; cat $OUT/xvfb.log; kill -0 $XPID && echo "xvfb alive" || { echo "xvfb died"; exit 1; }
SPIKE_OUT=$PWD/$OUT SPIKE_FB=$FBD/Xvfb_screen0 timeout 600 $BL --factory-startup -noaudio --window-geometry 0 0 1920 1080 --python tmp/software_use_spike/spike_ui2.py > $OUT/blender.log 2>&1
echo "blender exit $?"; echo "--- blender log tail"; tail -60 $OUT/blender.log; echo "--- spike.log"; cat $OUT/spike.log 2>/dev/null; ls -la $OUT
kill $XPID 2>/dev/null; sleep 1; rm -rf $FBD
