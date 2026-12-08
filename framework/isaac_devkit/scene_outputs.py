import json
import time

import numpy as np

from isaac_devkit.default_driver import DefaultSceneDriver
from isaac_devkit.output import (
    CameraOutput, ImuOutput, JointOutput, Lidar2dOutput, Lidar3dOutput, setup_output,
)
from isaac_devkit.sensor_dispatch import classify_sensors


def _scene_sources(stage, kinds):
    from pxr import UsdPhysics

    if "joint_state" in kinds:
        for prim in stage.Traverse():
            if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
                path = str(prim.GetPath())
                yield "joint_state", path, {"joint": JointOutput(path)}

    if set(kinds) == {"joint_state"}:
        return
    sensor_kinds = {"camera": "rgb", "depth_camera": "depth", "imu": "imu",
                    "2d_lidar": "lidar_2d", "3d_lidar": "lidar_3d"}
    session_layers = set(stage.GetLayerStack()) - set(stage.GetLayerStack(False))
    for sensor in classify_sensors(stage):
        kind = sensor_kinds[sensor.type]
        path = sensor.path
        if kind not in kinds:
            continue
        if all(spec.layer in session_layers for spec in stage.GetPrimAtPath(path).GetPrimStack()):
            continue
        if kind in ("rgb", "depth"):
            config = {"cameras": [CameraOutput(path, path, 640, 480, kind == "depth")]}
        elif kind == "imu":
            config = {"imu": ImuOutput(path, path)}
        elif kind == "lidar_2d":
            config = {"lidars_2d": [Lidar2dOutput(path, path)]}
        else:
            config = {"lidars_3d": [Lidar3dOutput(path, path)]}
        yield kind, path, config


def _summary(frame):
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
    BOOT_EXTENSIONS = (*DefaultSceneDriver.BOOT_EXTENSIONS,
                       "isaacsim.sensors.experimental.physics", "isaacsim.sensors.experimental.rtx")

    def __init__(self, usd_path, kinds):
        super().__init__(usd_path)
        self.kinds = kinds
        self.outputs = {}
        self.frames = {}

    def setup(self, stage):
        for kind, path, config in _scene_sources(stage, self.kinds):
            key = (kind, path)
            output = setup_output(**config)
            output.register(lambda frame, key=key: self.frames.update({key: frame}), [kind])
            self.outputs[key] = output
        available = {kind for kind, path in self.outputs}
        for kind in self.kinds:
            if kind not in available:
                print(json.dumps(dict(kind=kind, status="無此輸出"), ensure_ascii=False), flush=True)

    def main(self):
        next_sample = 0.0
        while not self._should_quit and self._app.is_running():
            self._app.update()
            now = time.monotonic()
            if now < next_sample:
                continue
            next_sample = now + 1.0
            for key, output in self.outputs.items():
                output.step()
                frame = self.frames.pop(key, None)
                kind, path = key
                record = dict(kind=kind, prim=path)
                if frame is None:
                    record["status"] = "waiting for sample"
                else:
                    record.update(stamp=frame.stamp, **_summary(frame))
                print(json.dumps(record, ensure_ascii=False), flush=True)
