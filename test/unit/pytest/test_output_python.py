"""Hosted lidar wiring tests using a USD stage and a fake RTX sensor."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))

from isaac_devkit import sensor_dispatch
from isaac_devkit.output import Lidar2dOutput, Lidar3dOutput, setup_output

pytestmark = pytest.mark.core


@pytest.fixture
def lidar_stage(monkeypatch, simulation_clock):
    from pxr import Sdf, Usd

    stage = Usd.Stage.CreateInMemory()
    stage.DefinePrim("/Roof/Model/Lidar", "OmniLidar")
    prim = stage.DefinePrim("/Bumper", "OmniLidar")
    core = "omni:sensor:Core:"
    prim.CreateAttribute(core + "scanType", Sdf.ValueTypeNames.Token).Set("ROTARY")
    prim.CreateAttribute(core + "scanRateBaseHz", Sdf.ValueTypeNames.UInt).Set(10)
    prim.CreateAttribute(core + "patternFiringRateHz", Sdf.ValueTypeNames.UInt).Set(36000)
    stage.DefinePrim("/Empty", "Xform")
    readings = {
        "/Roof/Model/Lidar": SimpleNamespace(timestampNs=0, frameId=17, x=[3], y=[0], z=[1]),
        "/Bumper": SimpleNamespace(timestampNs=0, frameId=17, x=[90], y=[0], z=[5]),
    }

    def lidar_sensor(path, *, annotators):
        assert annotators == ["generic-model-output"]

        def get_data(annotator):
            assert annotator == "generic-model-output"
            return readings[path], {}

        lidar = SimpleNamespace(prims=[stage.GetPrimAtPath(path)])
        return SimpleNamespace(get_data=get_data, lidar=lidar)

    monkeypatch.setattr(sensor_dispatch, "enable_rtx_extension", lambda: None)
    monkeypatch.setitem(sys.modules, "isaacsim.sensors.experimental.rtx",
                        SimpleNamespace(LidarSensor=lidar_sensor,
                                        parse_generic_model_output_data=lambda data: data))
    stage_utils = SimpleNamespace(get_current_stage=lambda backend: stage)
    monkeypatch.setitem(sys.modules, "isaacsim.core.experimental.utils",
                        SimpleNamespace(stage=stage_utils))
    return stage.GetPrimAtPath("/Bumper"), readings


def test_lidar_callbacks_timestamp_each_new_scan_once(lidar_stage, simulation_clock):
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
    assert [f.kind for f in frames] == ["lidar_3d", "lidar_2d"]
    _, readings = lidar_stage
    for scan in readings.values():
        scan.timestampNs += 100_000_000
    output.step(1001.0)

    assert [frame.kind for frame in frames] == ["lidar_3d", "lidar_2d"] * 2
    for frame, step in zip(frames, [115, 115, 121, 121]):
        assert type(frame.stamp) is float
        assert frame.stamp == pytest.approx(step / 60)
        assert type(frame.physics_step) is int and frame.physics_step == step
        assert frame.stamp_estimated is True


@pytest.fixture
def rotary_scan(lidar_stage):
    _, readings = lidar_stage
    # Deliberately unordered. Both positive near-zero angles truncate into
    # the forward bin in the 6.2 FlatScan node, and +180 clamps to the end.
    readings["/Bumper"] = SimpleNamespace(
        timestampNs=1, x=[180.0, 0.01, -180.0, 0.09], z=[4.0, 2.0, 3.0, 8.0]
    )
    output = setup_output({}, lidars_2d=[Lidar2dOutput("scan", "/Bumper")])
    frames = []
    output.register(frames.append)
    output.step(1.0)
    return frames[0].data


def test_rotary_scan_has_one_slot_per_firing_angle(rotary_scan):
    assert rotary_scan["ranges"].shape == rotary_scan["angles"].shape == (3600,)


def test_rotary_scan_angles_increase_from_minus_pi(rotary_scan):
    angles = rotary_scan["angles"]
    assert angles.dtype == np.float32
    assert np.all(np.diff(angles) > 0)
    np.testing.assert_allclose(angles[[0, 1800, -1]], np.deg2rad([-180, 0, 179.9]), atol=1e-6)


def test_rotary_scan_marks_unfilled_slots(rotary_scan):
    ranges = rotary_scan["ranges"]
    assert ranges.dtype == np.float32
    assert np.count_nonzero(ranges == -1) == 3597
    np.testing.assert_array_equal(ranges[[0, 1799, 1801, -1]], [3, -1, -1, 4])


def test_rotary_scan_keeps_last_return_in_bin(rotary_scan):
    ranges = rotary_scan["ranges"]
    assert np.count_nonzero(ranges == 2.0) == 0
    assert ranges[1800] == 8.0


def test_solid_state_scan_uses_authored_emitter_span(lidar_stage):
    from pxr import Sdf

    prim, readings = lidar_stage
    core = "omni:sensor:Core:"
    prim.CreateAttribute(core + "scanType", Sdf.ValueTypeNames.Token).Set("SOLID_STATE")
    prim.CreateAttribute(core + "emitterState:s001:azimuthDeg", Sdf.ValueTypeNames.FloatArray).Set(
        [240, 120, 160, 200]
    )
    readings["/Bumper"] = SimpleNamespace(timestampNs=1, x=[59, -45], z=[2, 5])
    output = setup_output({}, lidars_2d=[Lidar2dOutput("scan", "/Bumper")])
    frames = []
    output.register(frames.append)
    output.step(1.0)
    np.testing.assert_allclose(frames[0].data["angles"], np.deg2rad([-60, -30, 0, 30]))
    np.testing.assert_array_equal(frames[0].data["ranges"], [5, -1, -1, 2])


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
            np.testing.assert_array_equal(frame.data["ranges"][frame.data["ranges"] >= 0], [5])


@pytest.mark.parametrize("path", ["/Empty", "/Missing"])
def test_setup_output_reports_unresolved_lidar(lidar_stage, path):
    with pytest.raises(ValueError, match=path):
        setup_output({}, lidars_3d=[Lidar3dOutput("roof", path)])
