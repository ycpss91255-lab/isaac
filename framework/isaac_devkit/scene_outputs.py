import json
from collections import deque
from time import monotonic

from isaac_devkit.default_driver import DefaultSceneDriver
from isaac_devkit.output import (
    CameraOutput, ImuOutput, JointOutput, Lidar2dOutput, Lidar3dOutput, setup_output,
)
from isaac_devkit.sensor_dispatch import classify_sensors

_KIT_CAMERAS = {
    "/OmniverseKit_Persp", "/OmniverseKit_Front", "/OmniverseKit_Right", "/OmniverseKit_Top",
}
_SENSOR_KINDS = {
    "camera": ("rgb",),
    "depth_camera": ("rgb", "depth"),
    "imu": ("imu",),
    "2d_lidar": ("lidar_2d",),
    "3d_lidar": ("lidar_3d",),
}


def _scene_sources(stage, kinds):
    from pxr import UsdPhysics

    if "joint_state" in kinds:
        for prim in stage.Traverse():
            if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
                path = str(prim.GetPath())
                yield ("joint_state",), path, {"joint": JointOutput(path)}

    requested = set(kinds)
    sensor_types = {
        sensor_type for sensor_type, outputs in _SENSOR_KINDS.items()
        if not requested.isdisjoint(outputs)
    }
    if not sensor_types:
        return
    for sensor in classify_sensors(stage, types=sensor_types):
        selected = tuple(kind for kind in kinds if kind in _SENSOR_KINDS[sensor.type])
        path = sensor.path
        if not selected or path in _KIT_CAMERAS:
            continue
        if sensor.type in ("camera", "depth_camera"):
            config = {"cameras": [
                CameraOutput(path, path, 640, 480, kind == "depth") for kind in selected
            ]}
        elif sensor.type == "imu":
            config = {"imu": ImuOutput(path, path)}
        elif sensor.type == "2d_lidar":
            config = {"lidars_2d": [Lidar2dOutput(path, path)]}
        else:
            config = {"lidars_3d": [Lidar3dOutput(path, path)]}
        yield selected, path, config


def _summary(frame):
    import numpy as np

    data = frame.data
    if frame.kind == "joint_state":
        return dict(shape=[len(data["names"])], names=data["names"],
                    positions=[float(value) for value in data["positions"]])
    if frame.kind == "imu":
        return dict(shape={key: [len(values)] for key, values in data.items()}, **data)
    values = data["ranges"] if frame.kind == "lidar_2d" else data
    valid = values[values >= 0] if frame.kind == "lidar_2d" else values[np.isfinite(values)]
    return dict(shape=list(values.shape), count=int(valid.size),
                min=float(valid.min()) if valid.size else None,
                max=float(valid.max()) if valid.size else None)


class OutputSceneDriver(DefaultSceneDriver):
    BOOT_EXTENSIONS = (
        *DefaultSceneDriver.BOOT_EXTENSIONS,
        "isaacsim.sensors.experimental.physics",
        "isaacsim.sensors.experimental.rtx",
    )

    def __init__(self, usd_path, kinds):
        super().__init__(usd_path)
        self.kinds = kinds
        self.outputs = []

    def setup(self, stage):
        available = set()
        for kinds, path, config in _scene_sources(stage, self.kinds):
            output = setup_output(**config)
            frames_by_kind = {kind: deque(maxlen=1) for kind in kinds}
            for kind, frames in frames_by_kind.items():
                output.register(frames.append, [kind])
            self.outputs.append((path, output, frames_by_kind))
            available.update(kinds)
        for kind in self.kinds:
            if kind not in available:
                print(json.dumps(dict(kind=kind, status="無此輸出"), ensure_ascii=False), flush=True)

    def main(self):
        next_sample = 0.0
        while not self._should_quit and self._app.is_running():
            self._app.update()
            now = monotonic()
            if now < next_sample:
                continue
            next_sample = now + 1.0
            for path, output, frames_by_kind in self.outputs:
                output.step()
                for kind, frames in frames_by_kind.items():
                    record = dict(kind=kind, prim=path)
                    if frames:
                        frame = frames.pop()
                        record.update(stamp=frame.stamp, **_summary(frame))
                    else:
                        record["status"] = "waiting for sample"
                    print(json.dumps(record, ensure_ascii=False), flush=True)
