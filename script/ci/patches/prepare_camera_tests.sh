#!/usr/bin/env bash
# 臨時修補（temporary patch）
# 官方 test_camera_sensor_pointcloud.py 與 test_camera_view_sensor.py 在部分 GPU 上
# 等五次 Kit 更新仍會讀到空資料。改為等待點雲或非正方形影像的 RGB 與 depth 就緒，
# 最多等 30 次更新，再執行原有斷言。關閉 stage 前釋放 Camera 或 CameraView，
# 避免延遲清理破壞下一個測試的 render product。
# 上游追蹤 IsaacSim#966 https://github.com/isaac-sim/IsaacSim/issues/966
# 移除條件：上游已修正，且 CI 已升級到包含修正的映像。
# 移除步驟：刪除 camera-readiness.patch 與 prepare_camera_tests.sh，移除
# official_pythontests.sh 的套用與掛載段落，刪除官方原檔 fixture 及對應的 hosted 測試，
# 再跑完整的原版 sensors，確認全部通過。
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
