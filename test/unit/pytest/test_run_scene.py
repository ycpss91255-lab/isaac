import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

pytestmark = pytest.mark.core

FRAMEWORK = Path(__file__).resolve().parents[3] / "framework"


@pytest.fixture
def launcher(monkeypatch):
    monkeypatch.syspath_prepend(str(FRAMEWORK))
    from isaac_devkit import run_scene

    return run_scene


def write_driver(tmp_path, classes):
    path = tmp_path / "user driver.py"
    path.write_text("from isaac_devkit.driver import IsaacDriver\n" + classes, encoding="utf-8")
    return path


def test_load_single_driver_class(launcher, tmp_path):
    from isaac_devkit.driver import IsaacDriver

    path = write_driver(tmp_path, "class Helper: pass\nclass Robot(IsaacDriver): pass\n")
    cls = launcher.load_driver_class(path)
    assert issubclass(cls, IsaacDriver)
    assert cls.__name__ == "Robot"


@pytest.mark.parametrize("classes", [
    "class Helper: pass\n",
    "class First(IsaacDriver): pass\nclass Second(IsaacDriver): pass\n",
], ids=["no-subclass", "multiple-subclasses"])
def test_load_requires_one_driver_class(launcher, tmp_path, classes):
    path = write_driver(tmp_path, classes)
    with pytest.raises(ValueError):
        launcher.load_driver_class(path)


def test_build_default_driver_opens_cli_usd(launcher, tmp_path):
    from isaac_devkit.default_driver import DefaultSceneDriver

    usd = tmp_path / "robot.usda"
    usd.touch()
    driver = launcher.build_driver(str(usd))
    assert isinstance(driver, DefaultSceneDriver)
    assert driver.USD == str(usd)


@pytest.mark.parametrize("declared_usd", ["", "models/custom.usd"], ids=["fallback", "override"])
def test_build_custom_driver_selects_usd(launcher, tmp_path, declared_usd):
    from isaac_devkit.driver import IsaacDriver

    path = write_driver(tmp_path, f"class Robot(IsaacDriver):\n    USD = {declared_usd!r}\n")
    usd = tmp_path / "robot.usda"
    usd.touch()
    driver = launcher.build_driver(str(usd), driver_path=str(path))
    assert isinstance(driver, IsaacDriver)
    assert type(driver).__name__ == "Robot"
    assert driver.USD == (declared_usd or str(usd))


@pytest.mark.parametrize("custom", [False, True], ids=["default", "custom"])
def test_main_builds_and_runs_selected_driver(launcher, tmp_path, monkeypatch, custom):
    usd = tmp_path / "robot.usda"
    usd.touch()
    path = write_driver(tmp_path, "class Robot(IsaacDriver): pass\n") if custom else None
    argv = [str(usd)]
    if path:
        argv.extend(["--driver", str(path)])

    driver = Mock()
    built = []

    def build(usd, driver_path=None):
        built.append((Path(usd), Path(driver_path) if driver_path is not None else None))
        return driver

    monkeypatch.setattr(launcher, "build_driver", build)
    launcher.main(argv)
    assert built == [(usd, path)]
    driver.run.assert_called_once_with()


def test_main_requires_usd(launcher, monkeypatch):
    monkeypatch.setattr(launcher, "build_driver", lambda *a, **kw: pytest.fail("missing USD"))
    with pytest.raises(SystemExit) as exc:
        launcher.main([])
    assert exc.value.code not in (0, None)


@pytest.mark.parametrize("options", [[], ["--outputs", "depth"]], ids=["play", "outputs"])
@pytest.mark.parametrize("ground", [False, True], ids=["empty", "ground"])
def test_scene_ground_is_opt_in(launcher, monkeypatch, options, ground):
    from pxr import Usd, UsdGeom, UsdLux, UsdPhysics

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    original_layer = stage.GetRootLayer().ExportToString()
    monkeypatch.setattr(
        launcher.IsaacDriver, "run", lambda driver: driver._ensure_scene_defaults(stage)
    )
    launcher.main(["robot.usda", *options, *(["--ground"] if ground else [])])

    root = stage.GetPrimAtPath("/SceneGround")
    lights = [prim for prim in stage.Traverse() if prim.HasAPI(UsdLux.LightAPI)]
    if not ground:
        assert not root
        assert [str(light.GetPath()) for light in lights] == ["/World/SunLight"]
        assert lights[0].IsA(UsdLux.DistantLight)
        return
    assert sorted(light.GetTypeName() for light in lights) == ["DistantLight", "DomeLight"]
    assert stage.GetRootLayer().ExportToString() == original_layer
    geometry = [child for child in root.GetChildren() if child.IsA(UsdGeom.Gprim)]
    shapes = {child.GetName(): child.GetTypeName() for child in geometry}
    assert shapes == {"Floor": "Mesh", "Box1": "Cube", "Box2": "Cube", "Box3": "Cube"}
    for shape in geometry:
        assert shape.HasAPI(UsdPhysics.CollisionAPI)
        assert UsdPhysics.CollisionAPI(shape).GetCollisionEnabledAttr().Get()


@pytest.mark.parametrize("instanceable", [False, True], ids=["reference", "instance"])
def test_scene_ground_preserves_existing_lighting(launcher, monkeypatch, instanceable):
    from pxr import Usd, UsdGeom, UsdLux

    asset = Usd.Stage.CreateInMemory()
    UsdGeom.Xform.Define(asset, "/Rig")
    UsdLux.SphereLight.Define(asset, "/Rig/Lamp").CreateIntensityAttr(75.0)
    stage = Usd.Stage.CreateInMemory()
    rig = stage.DefinePrim("/Warehouse/Lighting")
    rig.GetReferences().AddReference(asset.GetRootLayer().identifier, "/Rig")
    rig.SetInstanceable(instanceable)
    monkeypatch.setattr(
        launcher.IsaacDriver, "run", lambda driver: driver._ensure_scene_defaults(stage)
    )

    launcher.main(["robot.usda", "--ground", "--outputs", "rgb"])

    lights = [
        prim for prim in stage.Traverse(Usd.TraverseInstanceProxies())
        if prim.HasAPI(UsdLux.LightAPI)
    ]
    assert [str(light.GetPath()) for light in lights] == ["/Warehouse/Lighting/Lamp"]
    assert UsdLux.LightAPI(lights[0]).GetIntensityAttr().Get() == 75.0
    assert stage.GetPrimAtPath("/SceneGround/Floor").IsA(UsdGeom.Mesh)


def test_scene_ground_follows_robot_heading_in_stage_units():
    from pxr import Usd, UsdGeom

    from isaac_devkit.scene_ground import add_ground

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 0.01)
    robot = UsdGeom.Xform.Define(stage, "/Robot")
    robot.AddTranslateOp().Set((1000, 0, 200))
    robot.AddRotateYOp().Set(90)
    stage.SetDefaultPrim(robot.GetPrim())
    original_layer = stage.GetRootLayer().ExportToString()

    add_ground(stage)

    floor = UsdGeom.Mesh.Get(stage, "/SceneGround/Floor")
    bounds = UsdGeom.BBoxCache(0, [UsdGeom.Tokens.default_])
    floor_range = bounds.ComputeWorldBound(floor.GetPrim()).ComputeAlignedRange()
    assert tuple(floor_range.GetMin()) == pytest.approx((400, 0, -400))
    assert tuple(floor_range.GetMax()) == pytest.approx((1600, 0, 800))
    centers = []
    for name in ("Box1", "Box2", "Box3"):
        prim = stage.GetPrimAtPath(f"/SceneGround/{name}")
        box = bounds.ComputeWorldBound(prim).ComputeAlignedRange()
        assert box.GetMin()[1] == pytest.approx(0)
        centers.append(tuple(box.GetMidpoint()))
    assert centers[0] == pytest.approx((1000, 50, 0))
    assert all(center[2] < 200 for center in centers)
    assert stage.GetRootLayer().ExportToString() == original_layer


def test_scene_ground_preserves_existing_prim_paths():
    from pxr import Usd, UsdGeom, UsdPhysics

    from isaac_devkit.scene_ground import add_ground

    stage = Usd.Stage.CreateInMemory()
    existing = UsdGeom.Sphere.Define(stage, "/SceneGround/Floor").GetPrim()

    add_ground(stage)

    assert existing.IsA(UsdGeom.Sphere)
    assert not existing.HasAPI(UsdPhysics.CollisionAPI)
    assert stage.GetPrimAtPath("/SceneGround1/Floor").HasAPI(UsdPhysics.CollisionAPI)


def test_script_entrypoint_runs_driver_with_cli_usd(tmp_path):
    usd = tmp_path / "robot.usda"
    usd.touch()
    path = write_driver(tmp_path, """
class Robot(IsaacDriver):
    def run(self):
        print(f"[USER DRIVER] {self.USD}")
""")
    result = subprocess.run(
        [sys.executable, str(FRAMEWORK / "isaac_devkit/run_scene.py"),
         str(usd), "--driver", str(path)],
        env={**os.environ, "PYTHONPATH": str(FRAMEWORK)},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert f"[USER DRIVER] {usd}" in result.stdout.splitlines()
