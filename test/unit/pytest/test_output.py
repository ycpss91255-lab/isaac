"""Tests for the Python callback output API."""

import importlib
import inspect
import sys
from pathlib import Path

import pytest

_FRAMEWORK_DIR = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

from isaac_devkit import output  # noqa: E402
from isaac_devkit.exceptions import IsaacDevkitError, OutputModeError  # noqa: E402
from isaac_devkit.output import (  # noqa: E402
    CameraOutput,
    ImuOutput,
    JointOutput,
    setup_output,
)

pytestmark = pytest.mark.core


def test_output_mode_error_is_a_devkit_error():
    assert issubclass(OutputModeError, IsaacDevkitError)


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
    monkeypatch.setenv("ISAAC_OUTPUT_MODE", value)
    out = setup_output()
    out.step(0.0)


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
    out.step(3.0)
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
    out.step(0.0)
    out.unregister(cb)
    out.step(1.0)
    assert calls == [1]
