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


@pytest.mark.parametrize("custom", [False, True], ids=["default", "custom-fallback"])
def test_build_driver_preserves_remote_usd(launcher, tmp_path, custom):
    url = "https://assets.example.org/scene%20files/robot.usd?version=2"
    path = write_driver(tmp_path, "class Robot(IsaacDriver): pass\n") if custom else None
    assert launcher.build_driver(url, driver_path=path).USD == url


def test_outputs_preserve_remote_usd(launcher, monkeypatch):
    url = "https://assets.example.org/scenes/robot.usd"
    run = Mock()
    monkeypatch.setattr(launcher.OutputSceneDriver, "run", lambda driver: run(driver.USD))
    launcher.main([url, "--outputs", "depth"])
    run.assert_called_once_with(url)


def test_scene_preserves_remote_robot_and_object_usds(tmp_path, runtime_config):
    from isaac_devkit.scene import to_spawn_specs

    runtime_config(search_path=[])
    robot = "https://assets.example.org/models/robot.usd"
    crate = "omniverse://localhost/warehouse/crate.usd"
    pose = {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}
    scene = {"robot": {"model": robot, "pose": pose}, "objects": [{"model": crate, "pose": pose}]}
    specs = to_spawn_specs(scene, tmp_path)
    assert [s.kwargs["usd_path"] for s in specs if s.kind == "usd"] == [robot, crate]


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
    from pxr import Usd, UsdGeom, UsdPhysics

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    monkeypatch.setattr(
        launcher.IsaacDriver, "run", lambda driver: driver._ensure_scene_defaults(stage)
    )
    launcher.main(["robot.usda", *options, *(["--ground"] if ground else [])])

    root = stage.GetPrimAtPath("/SceneGround")
    if not ground:
        assert not root
        return
    shapes = {child.GetName(): child.GetTypeName() for child in root.GetChildren()}
    assert shapes == {"Floor": "Mesh", "Box1": "Cube", "Box2": "Cube", "Box3": "Cube"}
    for shape in root.GetChildren():
        assert shape.HasAPI(UsdPhysics.CollisionAPI)
        assert UsdPhysics.CollisionAPI(shape).GetCollisionEnabledAttr().Get()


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


def test_script_entrypoint_selects_physics_from_config(tmp_path, runtime_config):
    runtime_config(engine="physx")
    selected = tmp_path / "selected engine.toml"
    selected.write_text("[physics]\nengine = 'newton'\n")
    (tmp_path / "isaacsim.py").write_text("""
def SimulationApp(config, **kwargs):
    print(*config["extra_args"], sep="\\n")
    raise SystemExit(0)
""")
    result = subprocess.run(
        [sys.executable, str(FRAMEWORK / "isaac_devkit/run_scene.py"), "robot.usd",
         "--config", str(selected)],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (tmp_path, FRAMEWORK))),
             "ISAAC_LIVESTREAM": "0"},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    setting = "--/exts/isaacsim.core.simulation_manager/default_engine="
    assert [arg for arg in result.stdout.splitlines() if arg.startswith(setting)] == [setting + "newton"]
