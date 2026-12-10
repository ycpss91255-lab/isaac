"""Evidence capture driver for isaac#811 (kept outside main).

Usage (inside the headless container, via the repo's own launcher):
    just run scene <usd-url> --ground --driver evidence-tools/capture_driver.py

Records the Nova Carter front_hawk left camera (rgb + depth) and the XT_32 3D
lidar for CAPTURE_SECONDS of simulated time and writes raw arrays to
~/work/evidence-out/capture.npz.
"""
import os
import time
from pathlib import Path

import numpy as np

from isaac_devkit.driver import IsaacDriver
from isaac_devkit.output import CameraOutput, Lidar3dOutput, setup_output

CAMERA = "/nova_carter/chassis_link/sensors/front_hawk/left/camera_left"
LIDAR = "/nova_carter/chassis_link/sensors/XT_32/PandarXT_32_10hz"
CAPTURE_SECONDS = float(os.environ.get("CAPTURE_SECONDS", "5"))
WALL_LIMIT = 240.0
OUT = Path.home() / "work" / "evidence-out"


class CaptureDriver(IsaacDriver):
    BOOT_EXTENSIONS = (
        *IsaacDriver.BOOT_EXTENSIONS,
        "isaacsim.sensors.experimental.physics",
        "isaacsim.sensors.experimental.rtx",
    )

    def setup(self, stage):
        import carb.settings

        settings = carb.settings.get_settings()
        settings.set("/rtx/post/histogram/enabled", True)
        settings.set("/rtx/post/tonemap/filmIso", float(os.environ.get("FILM_ISO", "20")))
        self.rgb, self.depth, self.lidar = [], [], []
        self.output = setup_output(
            cameras=[
                CameraOutput("rgb", CAMERA, 640, 480, False),
                CameraOutput("depth", CAMERA, 640, 480, True),
            ],
            lidars_3d=[Lidar3dOutput("lidar", LIDAR)],
        )
        self.output.register(lambda f: self.rgb.append((f.stamp, np.array(f.data))), ["rgb"])
        self.output.register(lambda f: self.depth.append((f.stamp, np.array(f.data))), ["depth"])
        self.output.register(lambda f: self.lidar.append((f.stamp, np.array(f.data))), ["lidar_3d"])

    def main(self):
        for _ in range(int(os.environ.get("WARMUP", "90"))):
            self._app.update()
        self.rgb.clear(); self.depth.clear(); self.lidar.clear()
        start = time.monotonic()
        first_rgb = None
        while not self._should_quit and self._app.is_running():
            self._app.update()
            self.output.step()
            if self.rgb and first_rgb is None:
                first_rgb = self.rgb[0][0]
            if first_rgb is not None and self.rgb[-1][0] - first_rgb >= CAPTURE_SECONDS:
                break
            if time.monotonic() - start > WALL_LIMIT:
                break
        OUT.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            OUT / "capture.npz",
            rgb=np.stack([d for _, d in self.rgb]) if self.rgb else np.zeros(0),
            rgb_t=np.array([t for t, _ in self.rgb]),
            depth=np.stack([d for _, d in self.depth]) if self.depth else np.zeros(0),
            depth_t=np.array([t for t, _ in self.depth]),
            lidar=np.array([d for _, d in self.lidar], dtype=object),
            lidar_t=np.array([t for t, _ in self.lidar]),
        )
        print(f"[capture] rgb={len(self.rgb)} depth={len(self.depth)} lidar={len(self.lidar)}", flush=True)
