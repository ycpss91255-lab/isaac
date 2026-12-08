"""Host-side contract for classifying authored USD sensor prims (isaac#610)."""

import ast
import re
import shlex
import subprocess
import sys
from dataclasses import FrozenInstanceError, fields
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
FRAMEWORK = ROOT / "framework"
MODULE = FRAMEWORK / "isaac_devkit/sensor_dispatch.py"
sys.path.insert(0, str(FRAMEWORK))

OMNI = "OmniSensorAPI"
DEPTH = "OmniSensorDepthSensorSingleViewAPI"
LIDAR = "OmniSensorGenericLidarCoreAPI"
RTX = "isaacsim.sensors.experimental.rtx"
EXPECTED_API = {
    "camera": f"{RTX}.CameraSensor",
    "depth_camera": f"{RTX}.SingleViewDepthCameraSensor",
    "2d_lidar": f"{RTX}.LidarSensor",
    "3d_lidar": f"{RTX}.LidarSensor",
    "imu": "isaacsim.sensors.experimental.physics.IMUSensor",
}


@pytest.fixture
def stage():
    from pxr import Usd

    return Usd.Stage.CreateInMemory()


def _schemas(prim, *names, operation="explicitItems"):
    from pxr import Sdf

    if operation == "explicitItems":
        schemas = Sdf.TokenListOp.CreateExplicit(list(names))
    else:
        schemas = Sdf.TokenListOp()
        setattr(schemas, operation, list(names))
    prim.SetMetadata("apiSchemas", schemas)


def _elevations(prim, state, values):
    from pxr import Sdf, Vt

    name = f"omni:sensor:Core:emitterState:{state}:elevationDeg"
    prim.CreateAttribute(name, Sdf.ValueTypeNames.FloatArray).Set(Vt.FloatArray(values))


def _assert_sensors(stage, *expected):
    from isaac_devkit.sensor_dispatch import SensorInfo, classify_sensors

    assert classify_sensors(stage) == [
        SensorInfo(path, kind, EXPECTED_API[kind], has_api)
        for path, kind, has_api in expected
    ]


@pytest.fixture
def extension_manager(monkeypatch):
    manager = Mock()
    manager.is_extension_enabled.return_value = False
    app = SimpleNamespace(get_extension_manager=lambda: manager)
    monkeypatch.setitem(sys.modules, "omni.kit.app", SimpleNamespace(get_app=lambda: app))
    return manager


def test_enables_rtx_extension(extension_manager):
    from isaac_devkit.sensor_dispatch import enable_rtx_extension

    enable_rtx_extension()
    extension_manager.set_extension_enabled_immediate.assert_called_once_with(RTX, True)


def test_skips_enabled_rtx_extension(extension_manager):
    from isaac_devkit.sensor_dispatch import enable_rtx_extension

    extension_manager.is_extension_enabled.return_value = True
    enable_rtx_extension()
    extension_manager.set_extension_enabled_immediate.assert_not_called()


def test_rtx_enable_failure_raises(extension_manager):
    from isaac_devkit.sensor_dispatch import enable_rtx_extension

    extension_manager.set_extension_enabled_immediate.return_value = False
    with pytest.raises(RuntimeError, match=RTX):
        enable_rtx_extension()


def test_sensor_types_and_official_api():
    from isaac_devkit.sensor_dispatch import OFFICIAL_API, SENSOR_TYPES

    assert SENSOR_TYPES == ("camera", "depth_camera", "2d_lidar", "3d_lidar", "imu")
    assert OFFICIAL_API == EXPECTED_API


def test_sensor_info_is_a_frozen_dataclass():
    from isaac_devkit.sensor_dispatch import SensorInfo

    assert [field.name for field in fields(SensorInfo)] == [
        "path", "type", "official_api", "has_omni_sensor_api",
    ]
    info = SensorInfo("/a", "imu", EXPECTED_API["imu"], False)
    with pytest.raises(FrozenInstanceError):
        info.type = "camera"


@pytest.mark.parametrize(
    "operation", ["explicitItems", "prependedItems", "appendedItems", "addedItems"]
)
def test_raw_schemas_and_sorted_sensor_paths(stage, operation):
    # The default prim excludes /Render. Author sensors in reverse path order.
    robot = stage.DefinePrim("/World/Robot", "Xform")
    stage.SetDefaultPrim(stage.GetPrimAtPath("/World"))
    link = robot.GetPath().AppendChild("link")
    stage.DefinePrim(link.AppendChild("z"), "IsaacImuSensor")
    lidar = stage.DefinePrim(link.AppendChild("y"), "OmniLidar")
    rgb = stage.DefinePrim(link.AppendChild("x"), "Camera")
    depth = stage.DefinePrim(link.AppendChild("w"), "Camera")
    preview = stage.DefinePrim("/Render/Preview", "RenderProduct")
    preview.CreateRelationship("camera").SetTargets([rgb.GetPath()])
    product = stage.DefinePrim("/Render/Product", "RenderProduct")
    product.CreateRelationship("camera").SetTargets([depth.GetPath()])

    _schemas(lidar, OMNI, LIDAR, operation=operation)
    _elevations(lidar, "s000", [0.0])
    _schemas(rgb, OMNI, operation=operation)
    _schemas(depth, OMNI, operation=operation)
    _schemas(product, DEPTH, operation=operation)

    _assert_sensors(
        stage,
        ("/World/Robot/link/w", "depth_camera", True),
        ("/World/Robot/link/x", "camera", True),
        ("/World/Robot/link/y", "2d_lidar", True),
        ("/World/Robot/link/z", "imu", False),
    )


@pytest.mark.parametrize(("product_type", "schema", "targets", "expected"), [
    ("RenderProduct", DEPTH, ["/World/Robot/link/a"], "depth_camera"),
    ("RenderProduct", DEPTH, ["/World/other"], "camera"),
    ("RenderProduct", DEPTH, ["/World/Robot/link/a", "/World/other"], "camera"),
    ("RenderProduct", DEPTH, [], "camera"),
    ("RenderProduct", OMNI, ["/World/Robot/link/a"], "camera"),
    ("Xform", DEPTH, ["/World/Robot/link/a"], "camera"),
], ids=["depth-target", "other-target", "multiple-targets", "no-target", "wrong-schema", "wrong-type"])
def test_camera_without_omni_sensor_api(stage, product_type, schema, targets, expected):
    camera = stage.DefinePrim("/World/Robot/link/a", "Camera")
    product = stage.DefinePrim("/Render/Product", product_type)
    _schemas(product, schema)
    product.CreateRelationship("camera").SetTargets(targets)
    _assert_sensors(stage, (str(camera.GetPath()), expected, False))


@pytest.fixture
def robot_and_camera_layer(stage):
    from pxr import Sdf, Usd

    layer = Sdf.Layer.CreateAnonymous()
    asset = Usd.Stage.Open(layer)
    asset.DefinePrim("/Robot", "Xform")
    asset.DefinePrim("/Robot/Camera", "Camera")

    robot = stage.DefinePrim("/World/Robot", "Xform")
    product = stage.DefinePrim("/Render", "RenderProduct")
    _schemas(product, DEPTH)
    product.CreateRelationship("camera").SetTargets(["/World/Robot/Camera"])
    return robot, layer


def test_depth_camera_in_referenced_robot(stage, robot_and_camera_layer):
    robot, layer = robot_and_camera_layer
    robot.GetReferences().AddReference(layer.identifier, "/Robot")
    _assert_sensors(stage, ("/World/Robot/Camera", "depth_camera", False))


def test_depth_camera_in_loaded_robot_payload(stage, robot_and_camera_layer):
    robot, layer = robot_and_camera_layer
    robot.GetPayloads().AddPayload(layer.identifier, "/Robot")
    _assert_sensors(stage, ("/World/Robot/Camera", "depth_camera", False))


def test_depth_camera_absent_from_unloaded_robot_payload(stage, robot_and_camera_layer):
    robot, layer = robot_and_camera_layer
    robot.GetPayloads().AddPayload(layer.identifier, "/Robot")
    stage.Unload(robot.GetPath())
    assert not stage.GetPrimAtPath("/World/Robot/Camera")
    _assert_sensors(stage)


@pytest.mark.parametrize(("states", "expected"), [
    ([[0.0]], "2d_lidar"),
    ([list(range(-15, 16, 2))], "3d_lidar"),
    ([[0.0] * 128], "2d_lidar"),
    ([[-4.0, -4.0], [4.0, 4.0]], "3d_lidar"),
    ([[0.0], [0.0000001]], "2d_lidar"),
], ids=["single", "16-elevations", "128-coplanar", "different-states", "float-noise"])
def test_lidar_uses_authored_elevations(stage, states, expected):
    from pxr import Sdf

    lidar = stage.DefinePrim("/rangefinder", "OmniLidar")
    _schemas(lidar, LIDAR)
    for index, values in enumerate(states):
        _elevations(lidar, f"s{index:03d}", values)
    # Identical descriptive fields across both geometries cannot distinguish them.
    lidar.CreateAttribute("omni:sensor:modelName", Sdf.ValueTypeNames.String).Set("planar")
    for field in ("numberOfChannels", "numberOfEmitters"):
        lidar.CreateAttribute(f"omni:sensor:Core:{field}", Sdf.ValueTypeNames.Int).Set(1)
    lidar.CreateAttribute("omni:sensor:Core:scanType", Sdf.ValueTypeNames.Token).Set("rotary")
    _assert_sensors(stage, ("/rangefinder", expected, False))


@pytest.mark.parametrize(("has_core", "elevations", "reason"), [
    (False, [0.0, 1.0], r"OmniSensorGenericLidarCoreAPI|core.*(api|schema)"),
    (True, None, "elevation"),
    (True, [], "elevation"),
], ids=["missing-core-api", "missing-attribute", "empty-array"])
def test_undetermined_lidar_reports_path_and_reason(stage, has_core, elevations, reason):
    from pxr import Sdf, Vt

    lidar = stage.DefinePrim("/World/Robot/link/ambiguous", "OmniLidar")
    _schemas(lidar, LIDAR if has_core else OMNI)
    lidar.CreateAttribute("omni:sensor:Core:elevationDeg", Sdf.ValueTypeNames.FloatArray).Set(
        Vt.FloatArray([0.0])
    )
    if elevations is not None:
        _elevations(lidar, "s000", elevations)

    from isaac_devkit.exceptions import IsaacDevkitError, SensorTypeError
    from isaac_devkit.sensor_dispatch import classify_sensors

    assert issubclass(SensorTypeError, ValueError)
    assert issubclass(SensorTypeError, IsaacDevkitError)
    with pytest.raises(SensorTypeError) as caught:
        classify_sensors(stage)
    message = str(caught.value)
    assert str(lidar.GetPath()) in message
    assert re.search(reason, message, re.IGNORECASE), message


def test_non_sensor_types_are_skipped_even_with_sensor_names_and_schemas(stage):
    for path, type_name in [("/imu", "Xform"), ("/depth_camera", "Mesh"), ("/lidar", "OmniRadar")]:
        _schemas(stage.DefinePrim(path, type_name), OMNI)
    _assert_sensors(stage)


def test_empty_stage(stage):
    _assert_sensors(stage)


def test_module_imports_with_pxr_blocked():
    result = subprocess.run(
        [sys.executable, "-B", "-c",
         "import sys\nsys.modules['pxr'] = None\nimport isaac_devkit.sensor_dispatch"],
        cwd=FRAMEWORK, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr


def test_module_documents_dispatch_sources():
    source = MODULE.read_text()
    doc = ast.get_docstring(ast.parse(source)) or ""
    for citation in ("physics_sensor_rules", "_sensor_base", "isaac#426", "asset_converter#22"):
        assert citation in doc
    assert "#602" in source
    for start, end in [(970, 1012), (223, 225), (1099, 1137), (120, 143)]:
        assert re.search(rf"\b{start}\s*[-–]\s*{end}\b", source), (start, end)


def test_module_has_no_module_level_isaac_imports():
    pending = [ast.parse(MODULE.read_text())]
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.partition(".")[0] not in {"omni", "isaacsim"}, alias.name
        elif isinstance(node, ast.ImportFrom):
            assert (node.module or "").partition(".")[0] not in {"omni", "isaacsim"}, node.module
        pending.extend(ast.iter_child_nodes(node))


def test_both_hosted_pytest_install_commands_include_usd_core():
    script = (ROOT / "test/assert_pytest_baseline.sh").read_text().replace("\\\n", " ")
    commands = [
        shlex.split(line, comments=True) for line in script.splitlines()
        if line.lstrip().startswith("pip install ")
    ]
    assert len(commands) == 2
    for command in commands:
        assert any(re.fullmatch(r"usd-core(?:[=<>!~].+)?", arg) for arg in command), command
