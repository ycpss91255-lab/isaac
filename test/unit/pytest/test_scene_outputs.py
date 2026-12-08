import json
from pathlib import Path
from unittest.mock import Mock

import pytest

pytestmark = pytest.mark.core


def test_scene_outputs_read_articulation_and_report_missing_sensor(monkeypatch, capsys):
    from pxr import Usd, UsdGeom, UsdPhysics

    from isaac_devkit import output, run_scene
    from isaac_devkit.driver import IsaacDriver
    from isaac_devkit.output_hub import Reading

    stage = Usd.Stage.CreateInMemory()
    body = UsdGeom.Xform.Define(stage, "/Robot/Chassis").GetPrim()
    UsdPhysics.ArticulationRootAPI.Apply(body)
    UsdGeom.Camera.Define(stage, "/OmniverseKit_Persp")
    data = dict(names=["hinge"], positions=[1.25], velocities=[0], efforts=[0])
    reader = Mock(return_value=Reading(data, 4.75, 285, False))
    sources = Mock(return_value=[("joint_state", "joint_state", reader)])
    monkeypatch.setattr(output, "make_python_sources", sources)

    def play(driver):
        assert Path(driver.USD).name == "two wheels.usda"
        driver._app = Mock()
        driver._app.is_running.side_effect = [True, True, False]
        driver.setup(stage)
        driver.main()

    monkeypatch.setattr(IsaacDriver, "run", play)
    run_scene.main(["two wheels.usda", "--outputs", "joint_state,rgb"])

    sources.assert_called_once_with((), output.JointOutput("/Robot/Chassis"), None)
    reader.assert_called_once_with()
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(records) == 2
    joint, = [record for record in records if record["kind"] == "joint_state"]
    assert (joint["stamp"], joint["shape"]) == (4.75, [1])
    assert (joint["names"], joint["positions"]) == (["hinge"], [1.25])
    missing, = [record for record in records if record["kind"] == "rgb"]
    assert missing["status"] == "無此輸出"
