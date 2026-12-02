"""A YAML-configured lidar must produce at least one RTX return on the live stage."""

import re
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core
RUNNER = Path(__file__).with_name("_lidar_data_runner.py")


@pytest.mark.parametrize("case", ["custom-usd", "picoscan-variant-mapping"])
def test_setup_lidar_returns_points(tmp_path, case):
    if case == "custom-usd":
        sensor = {"type": "lidar_2d", "usd_path": str(tmp_path / "custom.usda")}
    else:
        # NVIDIA's picoScan100 mapping selects Product before its nested Profile.
        # https://docs.isaacsim.omniverse.nvidia.com/6.2.0/sensors/isaacsim_sensors_rtx_lidar.html#rtx-lidar-asset-library
        sensor = {
            "type": "lidar_2d",
            "config": "picoScan100",
            "variant": {"Product": "picoScan150Pro", "Profile": "Profile11_15Hz_1p0deg"},
        }
    config = {
        "mount": {
            "parent_prim": "/World/Robot/base_link",
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        },
        "sensor": {"category": "lidar", **sensor},
    }
    yaml_path = tmp_path / "sensor.yaml"
    yaml_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    result = subprocess.run(
        ["/isaac-sim/python.sh", str(RUNNER), "--yaml", str(yaml_path)],
        capture_output=True, text=True, timeout=300,
    )
    # Kit shutdown can return zero even after a runner exception.
    match = re.search(r"^\[LIDAR POINTS\] (\d+)$", result.stdout, re.MULTILINE)
    assert result.returncode == 0 and match and int(match[1]) > 0, (
        f"{case}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
