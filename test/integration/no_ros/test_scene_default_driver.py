import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_assets import fetch_test_asset  # noqa: E402

pytestmark = pytest.mark.core

RUNNER = Path(__file__).with_name("_scene_default_driver_runner.py")
PYTHON_SH = "/isaac-sim/python.sh"


def test_default_scene_plays_jetbot_without_ros(tmp_path):
    config = tmp_path / "runtime.toml"
    config.write_text("[kit]\nextra_args = []\n")
    usd = fetch_test_asset("jetbot").resolve()
    result = subprocess.run(
        [PYTHON_SH, str(RUNNER), str(usd)],
        env={**os.environ, "ISAAC_CONFIG": str(config)},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=240,
    )
    assert result.returncode == 0, result.stdout[-4000:]
    reports = [line for line in result.stdout.splitlines() if line.startswith("[SCENE] ")]
    assert len(reports) == 1, result.stdout[-4000:]
    scene = json.loads(reports[0].removeprefix("[SCENE] "))
    assert Path(scene["usd"]).resolve() == usd
    assert scene["default_prim"] == "/jetbot"
    assert scene["updates"] == 20
    assert scene["playing"]
    assert scene["end"] > scene["start"], scene
    assert scene["ros_modules"] == []


def test_scene_outputs_inspect_authored_sensors(tmp_path):
    config = tmp_path / "runtime.toml"
    config.write_text('[io]\nplugin = ""\n')
    usd = tmp_path / "sensor rig.usda"
    result = subprocess.run(
        [PYTHON_SH, str(RUNNER), str(usd), "--outputs",
         "rgb,depth,joint_state,imu,lidar_2d,lidar_3d"],
        env={**os.environ, "ISAAC_CONFIG": str(config)},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=900,
    )
    assert result.returncode == 0, result.stdout[-4000:]
    records = [json.loads(line) for line in result.stdout.splitlines()
               if line.startswith('{"kind":')]
    assert {"kind": "joint_state", "status": "無此輸出"} in records
    samples = {r["kind"]: r for r in records if "stamp" in r}
    assert samples.keys() == {"rgb", "depth", "imu", "lidar_2d", "lidar_3d"}, records[-20:]
    rgb_shapes = {r["prim"]: r["shape"] for r in records
                  if r["kind"] == "rgb" and "stamp" in r}
    assert rgb_shapes == {
        "/World/Robot/Mount/color": [480, 640, 3],
        "/World/Robot/Mount/depth": [240, 320, 3],
    }
    assert samples["depth"]["shape"] == [240, 320]
    assert samples["depth"]["min"] == pytest.approx(2, abs=0.01)
    assert samples["imu"]["shape"]["orientation"] == [4]
    assert samples["lidar_2d"]["count"] > 0
    assert samples["lidar_3d"]["shape"][1] == 3
    assert samples["lidar_3d"]["shape"][0] > 0
    assert all(r["prim"].startswith("/World/Robot/") for r in records if "prim" in r)
