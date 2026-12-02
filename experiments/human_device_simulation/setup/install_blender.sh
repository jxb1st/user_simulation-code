#!/bin/bash
# Downloads and verifies the pinned portable Blender build into scrubbed storage (rerunnable).
set -euo pipefail
VER=4.5.14
MAJOR=4.5
TOOLS=/gpfs/scrubbed/jxb1st/human_device/tools
TARBALL=blender-$VER-linux-x64.tar.xz
BASE=https://download.blender.org/release/Blender$MAJOR
mkdir -p "$TOOLS" && cd "$TOOLS"
if [ ! -x "blender-$VER-linux-x64/blender" ]; then
  [ -f "$TARBALL" ] || curl -L --fail -o "$TARBALL" "$BASE/$TARBALL"
  curl -L --fail -o "blender-$VER.sha256" "$BASE/blender-$VER.sha256"
  grep "$TARBALL" "blender-$VER.sha256" | sha256sum -c -
  tar xf "$TARBALL"
fi
"./blender-$VER-linux-x64/blender" --version | head -1
echo INSTALL_BLENDER_DONE
