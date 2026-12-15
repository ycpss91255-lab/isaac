import json
from pathlib import Path
from unittest.mock import Mock

import pytest

pytestmark = pytest.mark.core


def test_scene_outputs_read_articulation_and_report_missing_sensor(monkeypatch, capsys):
    from pxr import Usd, UsdGeom, UsdPhysics

    from isaac_devkit import output, run_scene, scene_outputs
    from isaac_devkit.driver import IsaacDriver
    from isaac_devkit.output_hub import Reading

    stage = Usd.Stage.CreateInMemory()
    body = UsdGeom.Xform.Define(stage, "/Robot/Chassis").GetPrim()
    UsdPhysics.ArticulationRootAPI.Apply(body)
    UsdGeom.Camera.Define(stage, "/OmniverseKit_Persp")
    data = dict(names=["hinge"], positions=[1.25], velocities=[0], efforts=[0])
    reader = Mock(side_effect=[
        Reading(data, 4.75, 285, False),
        Reading({**data, "positions": [1.75]}, 5.5, 330, False),
    ])
    sources = Mock(return_value=[("joint_state", "joint_state", reader)])
    monkeypatch.setattr(output, "make_python_sources", sources)
    monkeypatch.setattr(scene_outputs, "monotonic", Mock(side_effect=[1, 1.5, 2]))

    def play(driver):
        assert Path(driver.USD).name == "two wheels.usda"
        driver._app = Mock()
        driver._app.is_running.side_effect = [True, True, True, False]
        driver.setup(stage)
        driver.main()

    monkeypatch.setattr(IsaacDriver, "run", play)
    run_scene.main(["two wheels.usda", "--outputs", "joint_state,rgb"])

    sources.assert_called_once_with((), output.JointOutput("/Robot/Chassis"), None)
    assert reader.call_count == 2
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(records) == 3
    joint, following = [record for record in records if record["kind"] == "joint_state"]
    assert (following["stamp"], following["positions"]) == (5.5, [1.75])
    assert (joint["stamp"], joint["shape"]) == (4.75, [1])
    assert (joint["names"], joint["positions"]) == (["hinge"], [1.25])
    missing, = [record for record in records if record["kind"] == "rgb"]
    assert missing["status"] == "無此輸出"


@pytest.mark.parametrize("selection", ["rgb", "depth", "rgb,depth"])
def test_depth_camera_reports_each_requested_output(selection, monkeypatch, capsys):
    import numpy as np
    from pxr import Sdf, Usd, UsdGeom, UsdRender

    from isaac_devkit import output, run_scene, scene_outputs
    from isaac_devkit.driver import IsaacDriver
    from isaac_devkit.output_hub import Reading

    stage = Usd.Stage.CreateInMemory()
    path = "/Robot/Camera"
    UsdGeom.Camera.Define(stage, path)
    product = UsdRender.Product.Define(stage, "/Robot/Range")
    product.GetPrim().SetMetadata("apiSchemas", Sdf.TokenListOp.CreateExplicit(
        ["OmniSensorDepthSensorSingleViewAPI"]
    ))
    product.CreateCameraRel().SetTargets([path])

    def camera_sources(cameras, joint, imu):
        sources = []
        for camera in cameras:
            kind = "depth" if camera.depth else "rgb"
            shape = (2, 3) if camera.depth else (2, 3, 3)
            read = Mock(side_effect=[
                Reading(np.ones(shape), stamp, step, True)
                for stamp, step in [(0.5, 30), (1.0, 60), (1.5, 90)]
            ] + [None])
            sources.append((camera.name, kind, read))
        return sources

    def play(driver):
        driver._app = Mock()
        driver.setup(stage)
        _, camera, frames = driver.outputs[0]
        camera.step()
        camera.step()

        def iterations():
            yield True
            assert all(len(buffer) == 0 for buffer in frames.values())
            yield True
            yield False

        driver._app.is_running.side_effect = iterations()
        driver.main()

    monkeypatch.setattr(scene_outputs, "monotonic", Mock(side_effect=[1, 2]))
    monkeypatch.setattr(output, "make_python_sources", camera_sources)
    monkeypatch.setattr(IsaacDriver, "run", play)
    run_scene.main(["robot.usda", "--outputs", selection])

    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    kinds = selection.split(",")
    assert [(r["kind"], r["prim"], r["stamp"]) for r in records[:len(kinds)]] == [
        (kind, path, 1.5) for kind in kinds
    ]
    assert records[len(kinds):] == [
        {"kind": kind, "prim": path, "status": "waiting for sample"} for kind in kinds
    ]


@pytest.mark.parametrize("args", [
    ["--outputs", "rgb,typo"],
    ["--outputs", ""],
    ["--outputs", "imu", "--driver", "custom.py"],
])
def test_scene_rejects_invalid_output_selection(args, capsys):
    from isaac_devkit import run_scene

    with pytest.raises(SystemExit) as error:
        run_scene.main(["robot.usda", *args])

    assert error.value.code == 2
    assert "--outputs" in capsys.readouterr().err


def test_rgb_only_request_ignores_an_unrelated_malformed_lidar():
    from pxr import Usd, UsdGeom

    from isaac_devkit import scene_outputs

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.Camera.Define(stage, "/Robot/Camera")
    stage.DefinePrim("/Robot/Lidar", "OmniLidar")

    sources = list(scene_outputs._scene_sources(stage, ("rgb",)))

    assert [(kinds, path) for kinds, path, _ in sources] == [(("rgb",), "/Robot/Camera")]


def test_lidar_request_still_rejects_a_malformed_lidar():
    from pxr import Usd

    from isaac_devkit import scene_outputs
    from isaac_devkit.exceptions import SensorTypeError

    stage = Usd.Stage.CreateInMemory()
    stage.DefinePrim("/Robot/Lidar", "OmniLidar")

    with pytest.raises(SensorTypeError):
        list(scene_outputs._scene_sources(stage, ("lidar_2d",)))
