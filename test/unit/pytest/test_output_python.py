"""Hosted lidar wiring tests using a USD stage and a fake RTX sensor."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))

from isaac_devkit import sensor_dispatch  # noqa: E402
from isaac_devkit.output import Lidar2dOutput, Lidar3dOutput, setup_output  # noqa: E402

pytestmark = pytest.mark.core


@pytest.fixture
def lidar_stage(monkeypatch, simulation_clock):
    from pxr import Usd

    stage = Usd.Stage.CreateInMemory()
    stage.DefinePrim("/Roof/Model/Lidar", "OmniLidar")
    stage.DefinePrim("/Bumper", "OmniLidar")
    stage.DefinePrim("/Empty", "Xform")
    readings = {
        "/Roof/Model/Lidar": SimpleNamespace(x=[3], y=[0], z=[1], frameId=17),
        "/Bumper": SimpleNamespace(x=[90], y=[0], z=[5], frameId=18),
    }

    def lidar_sensor(path, *, annotators):
        assert annotators == ["generic-model-output"]

        def get_data(annotator):
            assert annotator == "generic-model-output"
            return readings[path], {}

        return SimpleNamespace(get_data=get_data)

    monkeypatch.setattr(sensor_dispatch, "enable_rtx_extension", lambda: None)
    monkeypatch.setitem(sys.modules, "isaacsim.sensors.experimental.rtx",
                        SimpleNamespace(LidarSensor=lidar_sensor,
                                        parse_generic_model_output_data=lambda data: data))
    stage_utils = SimpleNamespace(get_current_stage=lambda backend: stage)
    monkeypatch.setitem(sys.modules, "isaacsim.core.experimental.utils",
                        SimpleNamespace(stage=stage_utils))
    return readings


def test_lidar_callbacks_keep_the_estimate_for_a_repeated_scan(lidar_stage, simulation_clock):
    simulation_clock.get_simulation_time = lambda: 2.0
    simulation_clock.get_num_physics_steps = lambda: 120
    output = setup_output(lidars_3d=[Lidar3dOutput("roof", "/Roof")],
                          lidars_2d=[Lidar2dOutput("bumper", "/Bumper")])
    frames = []
    output.register(frames.append)
    output.step(999.0)
    simulation_clock.get_simulation_time = lambda: 2.1
    simulation_clock.get_num_physics_steps = lambda: 126
    output.step(1000.0)
    for scan in lidar_stage.values():
        scan.frameId += 1
    output.step()

    assert [frame.kind for frame in frames] == ["lidar_3d", "lidar_2d"] * 3
    for frame, step in zip(frames, [115, 115, 115, 115, 121, 121]):
        assert type(frame.stamp) is float
        assert frame.stamp == pytest.approx(step / 60)
        assert type(frame.physics_step) is int and frame.physics_step == step
        assert frame.stamp_estimated is True


@pytest.mark.parametrize(("clouds", "scans"), [
    ([Lidar3dOutput("roof", "/Roof")], []),
    ([], [Lidar2dOutput("bumper", "/Bumper")]),
    ([Lidar3dOutput("roof", "/Roof")], [Lidar2dOutput("bumper", "/Bumper")]),
], ids=["3d-only", "2d-only", "both"])
def test_setup_output_delivers_from_resolved_lidars(lidar_stage, clouds, scans):
    output = setup_output({}, lidars_3d=clouds, lidars_2d=scans)
    frames = []
    output.register(frames.append)
    output.step(1.0)

    assert sorted((frame.name, frame.kind) for frame in frames) == sorted(
        [(cloud.name, "lidar_3d") for cloud in clouds]
        + [(scan.name, "lidar_2d") for scan in scans]
    )
    for frame in frames:
        if frame.kind == "lidar_3d":
            np.testing.assert_array_equal(frame.data, [[3, 0, 1]])
        else:
            np.testing.assert_array_equal(frame.data["ranges"], [5])


@pytest.mark.parametrize("path", ["/Empty", "/Missing"])
def test_setup_output_reports_unresolved_lidar(lidar_stage, path):
    with pytest.raises(ValueError, match=path):
        setup_output({}, lidars_3d=[Lidar3dOutput("roof", path)])
