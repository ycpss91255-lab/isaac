import importlib
import inspect
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

_FRAMEWORK_DIR = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

from isaac_devkit import output  # noqa: E402
from isaac_devkit.output import (  # noqa: E402
    CameraOutput,
    ImuOutput,
    JointOutput,
    setup_output,
)

pytestmark = pytest.mark.core


def test_spec_defaults():
    cam = CameraOutput("cam", "/World/Cam", 640, 480)
    assert cam.depth is False
    assert JointOutput("/World/Robot").prim == "/World/Robot"
    assert ImuOutput("imu", "/World/Robot/imu").name == "imu"


def test_setup_output_builds_python_sources(monkeypatch):
    seen = {}

    def fake_sources(cameras, joint, imu):
        seen.update(cameras=cameras, joint=joint, imu=imu)
        return []

    monkeypatch.setattr(output, "make_python_sources", fake_sources)
    cam = CameraOutput("cam", "/World/Cam", 640, 480)
    setup_output(cameras=[cam])
    assert seen == {"cameras": (cam,), "joint": None, "imu": None}


@pytest.mark.parametrize("value", ["ros", "both"])
def test_setup_output_ignores_output_mode(monkeypatch, value):
    assert {"mode", "environ"}.isdisjoint(inspect.signature(setup_output).parameters)
    reader = Mock(return_value=None)
    monkeypatch.setattr(
        output, "make_python_sources", lambda *args: [("joints", "joint_state", reader)]
    )
    monkeypatch.delenv("ISAAC_OUTPUT_MODE", raising=False)
    baseline = setup_output()
    monkeypatch.setenv("ISAAC_OUTPUT_MODE", value)
    out = setup_output()

    assert type(out) is type(baseline)
    for configured_output in (baseline, out):
        reader.reset_mock()
        configured_output.register(Mock(), kinds=["joint_state"])
        configured_output.step(0.0)
        reader.assert_called_once_with()


def test_output_mode_module_is_absent():
    with pytest.raises(ModuleNotFoundError) as exc:
        importlib.import_module("isaac_devkit.output_mode")
    assert exc.value.name == "isaac_devkit.output_mode"


def test_setup_output_accepts_only_keyword_sensor_parameters():
    params = inspect.signature(setup_output).parameters
    assert set(params) == {"cameras", "joint", "imu", "lidars_3d", "lidars_2d"}
    assert all(p.kind == inspect.Parameter.KEYWORD_ONLY for p in params.values())


def test_step_emits_to_registered_consumers(monkeypatch):
    monkeypatch.setattr(
        output, "make_python_sources",
        lambda *a: [("js", "joint_state", lambda: {
            "names": ["a"], "positions": [0.0],
            "velocities": [0.0], "efforts": [0.0]})],
    )
    out = setup_output()
    got = []
    out.register(got.append, kinds=["joint_state"])
    out.step(3.0, physics_step=180)
    assert [(f.kind, f.stamp) for f in got] == [("joint_state", 3.0)]


def test_unregister_stops_delivery(monkeypatch):
    calls = []
    monkeypatch.setattr(
        output, "make_python_sources",
        lambda *a: [("js", "joint_state",
                     lambda: calls.append(1) or {
                         "names": [], "positions": [],
                         "velocities": [], "efforts": []})],
    )
    out = setup_output()
    cb = lambda frame: None  # noqa: E731
    out.register(cb)
    out.step(0.0, physics_step=0)
    out.unregister(cb)
    out.step(1.0, physics_step=60)
    assert calls == [1]
