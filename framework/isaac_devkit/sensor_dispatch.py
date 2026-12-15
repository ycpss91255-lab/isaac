import re
from collections.abc import Iterable
from dataclasses import dataclass

from .exceptions import SensorTypeError

_RTX = "isaacsim.sensors.experimental.rtx"
OFFICIAL_API = {
    "camera": f"{_RTX}.CameraSensor",
    "depth_camera": f"{_RTX}.SingleViewDepthCameraSensor",
    "2d_lidar": f"{_RTX}.LidarSensor",
    "3d_lidar": f"{_RTX}.LidarSensor",
    "imu": "isaacsim.sensors.experimental.physics.IMUSensor",
}
SENSOR_TYPES = tuple(OFFICIAL_API)
_USD_TYPE_NAMES = {
    "camera": "Camera",
    "depth_camera": "Camera",
    "2d_lidar": "OmniLidar",
    "3d_lidar": "OmniLidar",
    "imu": "IsaacImuSensor",
}


@dataclass(frozen=True)
class SensorInfo:
    path: str
    type: str
    official_api: str
    has_omni_sensor_api: bool


def enable_rtx_extension():
    from omni.kit.app import get_app

    manager = get_app().get_extension_manager()
    if manager.is_extension_enabled(_RTX):
        return
    if not manager.set_extension_enabled_immediate(_RTX, True):
        raise RuntimeError(f"failed to enable Kit extension {_RTX!r}")


def _schemas(prim):
    schemas = prim.GetMetadata("apiSchemas")
    return schemas.GetAppliedItems() if schemas is not None else ()


def _depth_camera_paths(stage):
    from pxr import UsdRender

    paths = set()
    for prim in stage.Traverse():
        if prim.GetTypeName() != "RenderProduct":
            continue
        if "OmniSensorDepthSensorSingleViewAPI" in _schemas(prim):
            targets = UsdRender.Product(prim).GetCameraRel().GetTargets()
            if len(targets) == 1:
                paths.add(targets[0])
    return paths


def _lidar_type(prim, schemas):
    if "OmniSensorGenericLidarCoreAPI" not in schemas:
        raise SensorTypeError(f"{prim.GetPath()} is missing OmniSensorGenericLidarCoreAPI")

    elevations = []
    for attr in prim.GetAuthoredAttributes():
        if re.fullmatch(r"omni:sensor:Core:emitterState:[^:]+:elevationDeg", attr.GetName()):
            elevations.extend(attr.Get() or ())
    if not elevations:
        raise SensorTypeError(f"{prim.GetPath()} has no authored emitter elevations")
    return "3d_lidar" if max(elevations) - min(elevations) > 1e-6 else "2d_lidar"


def classify_sensors(stage, *, types: Iterable[str] | None = None) -> list[SensorInfo]:
    requested = set(SENSOR_TYPES if types is None else types)
    usd_types = {_USD_TYPE_NAMES[sensor_type] for sensor_type in requested}
    depth_paths = _depth_camera_paths(stage) if "Camera" in usd_types else set()
    sensors = []
    for prim in stage.Traverse():
        type_name = prim.GetTypeName()
        if type_name not in usd_types:
            continue
        path = prim.GetPath()
        schemas = _schemas(prim)
        if type_name == "Camera":
            kind = "depth_camera" if path in depth_paths else "camera"
        elif type_name == "OmniLidar":
            kind = _lidar_type(prim, schemas)
        else:
            kind = "imu"
        if kind in requested:
            sensors.append(SensorInfo(str(path), kind, OFFICIAL_API[kind], "OmniSensorAPI" in schemas))
    return sorted(sensors, key=lambda sensor: sensor.path)
