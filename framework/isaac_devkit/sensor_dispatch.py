"""Classify authored USD sensors and identify their official Isaac Sim APIs.

The USD probes in isaac#602, recorded in isaac#426, distinguish lidar
scan planes by emitter elevation and find depth products across the stage.
asset_converter#22 documents the Isaac Sim 6.2.0.1 source for these rules.
physics_sensor_rules.py lines 120-143 require the lidar core API.
In _sensor_base.py, lines 223-225 apply missing schemas at runtime,
970-1012 match depth products by schema and camera target, and 1099-1137
attach the render texture.
"""

import re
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


@dataclass(frozen=True)
class SensorInfo:
    path: str
    type: str
    official_api: str
    has_omni_sensor_api: bool


def enable_rtx_extension():
    """Enable the RTX sensor API before importing its readers."""
    from omni.kit.app import get_app

    manager = get_app().get_extension_manager()
    if manager.is_extension_enabled(_RTX):
        return
    if not manager.set_extension_enabled_immediate(_RTX, True):
        raise RuntimeError(f"failed to enable Kit extension {_RTX!r}")


def _schemas(prim):
    # GetAppliedSchemas() omits schemas whose plugins are absent on the host.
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


def classify_sensors(stage) -> list[SensorInfo]:
    """Return sensors in prim path order, raising SensorTypeError for ambiguous lidars."""
    depth_paths = _depth_camera_paths(stage)
    sensors = []
    for prim in stage.Traverse():
        type_name = prim.GetTypeName()
        if type_name not in ("Camera", "OmniLidar", "IsaacImuSensor"):
            continue
        path = prim.GetPath()
        schemas = _schemas(prim)
        if type_name == "Camera":
            kind = "depth_camera" if path in depth_paths else "camera"
        elif type_name == "OmniLidar":
            kind = _lidar_type(prim, schemas)
        else:
            kind = "imu"
        sensors.append(SensorInfo(str(path), kind, OFFICIAL_API[kind], "OmniSensorAPI" in schemas))
    return sorted(sensors, key=lambda sensor: sensor.path)
