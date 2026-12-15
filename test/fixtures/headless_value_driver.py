import json
import os
from functools import partial

from isaac_devkit.scene_outputs import OutputSceneDriver


def rgb_pixels(prim, frame):
    pixels = frame.data
    spatial_std = pixels.std(axis=(0, 1)).max()
    print(json.dumps(dict(kind="rgb_pixels", prim=prim, stamp=frame.stamp,
                          mean=float(pixels.mean()), std=float(spatial_std))), flush=True)


class HeadlessValueDriver(OutputSceneDriver):
    def __init__(self):
        super().__init__("nova_carter.usd", ("joint_state", "rgb", "depth", "imu", "lidar_3d", "lidar_2d"))
        self.USD = ""
        self.rounds = 0

    def setup(self, stage):
        from pxr import UsdPhysics

        super().setup(stage)
        self.targets = []
        for side in ("left", "right"):
            prim = stage.GetPrimAtPath(f"/nova_carter/joint_wheel_{side}")
            self.targets.append(UsdPhysics.DriveAPI.Get(prim, "angular").GetTargetVelocityAttr())
        for path, output, frames in self.outputs:
            if "joint_state" in frames:
                output.register(partial(self.command_wheels, path), ["joint_state"])
            if "rgb" in frames:
                output.register(partial(rgb_pixels, path), ["rgb"])

    def command_wheels(self, prim, frame):
        self.rounds += 1
        if self.rounds == 4 and os.environ.get("ISAAC_CI_WHEEL_COMMAND", "1") != "0":
            for target in self.targets:
                target.Set(60.0)
        left, right = (target.Get() for target in self.targets)
        print(json.dumps(dict(kind="wheel_command", prim=prim, stamp=frame.stamp,
                              left=left, right=right)), flush=True)
