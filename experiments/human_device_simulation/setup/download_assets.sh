#!/bin/bash
# Downloads freely licensed asset packs into scrubbed storage (rerunnable; skips files that exist).
# Licences: MakeHuman packs CC0 (static.makehumancommunity.org/assets/assetpacks.html);
#           RoboCasa fixtures CC BY 4.0 (github.com/robocasa/robocasa README "License").
set -euo pipefail
RAW=/gpfs/scrubbed/jxb1st/human_device/assets/raw
mkdir -p "$RAW/makehuman" "$RAW/robocasa"
fetch() {  # url dest
  if [ -s "$2" ]; then echo "exists: $2"; return; fi
  echo "downloading $1"
  curl -L --fail --retry 3 -o "$2.part" "$1" && mv "$2.part" "$2"
}
MH=https://files.makehumancommunity.org/asset_packs
fetch $MH/makehuman_system_assets/makehuman_system_assets_cc0.zip "$RAW/makehuman/makehuman_system_assets_cc0.zip"
fetch $MH/pants01/pants01_cc0.zip   "$RAW/makehuman/pants01_cc0.zip"
fetch $MH/shirts01/shirts01_cc0.zip "$RAW/makehuman/shirts01_cc0.zip"
fetch $MH/shoes01/shoes01_cc0.zip   "$RAW/makehuman/shoes01_cc0.zip"
# RoboCasa "fixtures_lightwheel" (box_links_assets.json key), 530 MB
fetch "https://utexas.box.com/shared/static/idbncsadpnaz1jfl4i6m8qejawk7p9pi.zip" "$RAW/robocasa/fixtures_lightwheel.zip"
(cd "$RAW" && sha256sum makehuman/*.zip robocasa/*.zip > SHA256SUMS.txt)
date -u +"%Y-%m-%dT%H:%M:%SZ" > "$RAW/retrieved_utc.txt"
echo DOWNLOAD_ASSETS_DONE
