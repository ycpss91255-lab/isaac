#!/usr/bin/env bash
# Prepare a read-only overlay for the official sensors suite (IsaacSim#966).
set -euo pipefail

source_dir=${1:?official camera tests directory}
output_dir=${2:?overlay directory}
patch_file=${3:?camera readiness patch}

cd "${source_dir}"
sha256sum --check --strict - <<'SUMS'
e1c75b165b1447f81288e67afb90baebb7feff04002bddee010895eb683d53d7  test_camera_sensor_pointcloud.py
4bed0a10d61935146ca363688e9f68fb91667a984172b959311f55e7247394e6  test_camera_view_sensor.py
SUMS
cp test_camera_sensor_pointcloud.py test_camera_view_sensor.py "${output_dir}/"
git -C "${output_dir}" apply --whitespace=error "${patch_file}"
