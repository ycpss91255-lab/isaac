"""Kit-side runner for the OutputHub GPU delivery test (isaac#365).

Run with Isaac's python:

    /isaac-sim/python.sh _output_hub_runner.py \\
        --repo-root <repo> --robot-usd <official jetbot.usd> --scene-usd <temporary scene.usda>

Builds a ground + the official Jetbot, adds a sky-facing camera, IMU and
two lidars, calls ``setup_output`` in python mode, registers one callback
per kind, steps the app and prints marker lines (Kit's ``app.close`` calls
``_exit(0)``, so the test asserts on markers, not the exit code):

    [HUB RGB] count=N dtype=... shape=...
    [HUB DEPTH] count=N dtype=... shape=...
    [HUB DEPTH_EMPTY] count=N total=T finite=F inf=K zero=Z nan=M
    [HUB JOINT] count=N names=K
    [HUB IMU] count=N orientation_len=4
    [HUB LIDAR3D] count=N dtype=... shape=...
    [HUB LIDAR3D_GEOM] points=N finite=F ground=G ground_z_mean_abs=... ground_z_max_abs=... ground_z_rms=... range_min=... range_max=...
    [HUB LIDAR2D] count=N dtype=... shape=... angles_dtype=... angles_shape=...
    [HUB FRESHNESS] <callback counts before, during, and after physics-only steps>
    [HUB EXIT CLEAN]
    [HUB RAISED] <exception>
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from functools import partial
from pathlib import Path

_ROBOT = "/World/Robot"
_CHASSIS = f"{_ROBOT}/chassis"
_CAMERA = "/World/HubCam"
_IMU = f"{_CHASSIS}/HubImu"
_WIDTH, _HEIGHT = 640, 480
_STEPS = 300
WARMUP_TIMEOUT_SEC = 780


def _build_stage(robot_usd, stage=None):
    from pxr import Gf, UsdGeom, UsdLux, UsdPhysics

    if stage is None:
        import omni.usd

        omni.usd.get_context().new_stage()
        stage = omni.usd.get_context().get_stage()
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.Xform.Define(stage, "/World")
    UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    UsdLux.DistantLight.Define(stage, "/World/Sun").GetIntensityAttr().Set(
        3000.0
    )
    ground = UsdGeom.Cube.Define(stage, "/World/Ground")
    ground.GetSizeAttr().Set(1.0)
    xf = UsdGeom.Xformable(ground.GetPrim())
    xf.AddTranslateOp().Set(Gf.Vec3d(0, 0, -0.5))
    xf.AddScaleOp().Set(Gf.Vec3f(20, 20, 1))
    UsdPhysics.CollisionAPI.Apply(ground.GetPrim())
    stage.DefinePrim(_ROBOT).GetReferences().AddReference(robot_usd)
    cam = UsdGeom.Camera.Define(stage, _CAMERA)
    xf = UsdGeom.Xformable(cam.GetPrim())
    xf.AddTranslateOp().Set(Gf.Vec3d(0, 0, 5))
    xf.AddRotateXOp().Set(180)  # Point the camera's local -Z axis up.
    return stage


def _write_hub_scene(robot_usd, path):
    from pxr import Usd, UsdGeom
    from _usd_sensor_fixtures import camera, depth_product, imu, lidar

    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    _build_stage(robot_usd, stage)
    depth = camera(stage, "/World/HubDepth")
    depth.AddTranslateOp().Set((0, 0, 5))
    depth.AddRotateXOp().Set(180)
    depth_product(stage, depth.GetPath(), (_WIDTH, _HEIGHT))
    imu(stage, _IMU)
    mount = UsdGeom.Xform.Define(stage, f"{_CHASSIS}/HubLidars")
    mount.AddTranslateOp().Set((0, 0, 0.3))
    mount.AddRotateYOp().Set(15)  # Both scans intersect the ground.
    lidar(stage, f"{mount.GetPath()}/Cloud", list(range(-15, 16, 2)))
    lidar(stage, f"{mount.GetPath()}/Scan", [0])
    stage.GetRootLayer().Save()


def hub_sensor_paths(stage):
    """Return the authored hub sensors, excluding sensors on the robot asset."""
    from isaac_devkit.sensor_dispatch import classify_sensors

    return {
        info.type: info.path for info in classify_sensors(stage)
        if info.path in (_CAMERA, "/World/HubDepth", _IMU)
        or info.path.startswith(f"{_CHASSIS}/HubLidars/")
    }


def _array_shape(array):
    return "x".join(map(str, array.shape))


def _wait_for_sources(app, out, counts, kinds, *, deadline):
    """Stop at the first complete set of samples, or report what is missing."""
    renders = 0
    while time.monotonic() < deadline:
        app.update()
        out.step(time.monotonic())
        renders += 1
        if all(counts[kind] for kind in kinds):
            return renders
    missing = ", ".join(kind for kind in kinds if not counts[kind])
    raise TimeoutError(f"Warm-up ended after {renders} renders, waiting for {missing}")


def _check_render_pause(app, out, rendered_counts):
    """Count every RTX callback, including scans with zero returns."""
    from isaacsim.core.simulation_manager import SimulationManager

    kinds = ("rgb", "depth", "lidar_3d", "lidar_2d")
    counts = dict.fromkeys(kinds, 0)

    def record(frame):
        counts[frame.kind] += 1

    out.register(record, kinds=kinds)
    before = SimulationManager.get_num_physics_steps()
    for _ in range(8):
        SimulationManager.step(steps=1)
        out.step(time.monotonic())
    steps = SimulationManager.get_num_physics_steps() - before
    paused = counts.copy()
    for _ in range(60):
        app.update()
        out.step(time.monotonic())
        if all(counts[k] > paused[k] for k in kinds):
            break
    report = {
        "rendered": {k: rendered_counts[k] for k in kinds},
        "physics_steps": steps,
        "physics_only": paused,
        "resumed": {k: counts[k] - paused[k] for k in kinds},
    }
    print(f"[HUB FRESHNESS] {json.dumps(report)}", flush=True)


def _print_lidar_3d_geometry(points, local_to_world):
    """Report local ranges and world-space residuals from the ground plane."""
    import numpy as np

    # Gf.Matrix4d uses row vectors: [x, y, z, 1] * M translates by M[3, :3].
    matrix = np.asarray(local_to_world)
    world = points @ matrix[:3, :3] + matrix[3, :3]
    # The 1–9 m annulus clears the Jetbot and lies inside the 20 m slab.
    # Select by XY only so an incorrect height still contributes to the error.
    radius = np.linalg.norm(world[:, :2], axis=1)
    ground = np.abs(world[(radius >= 1.0) & (radius <= 9.0), 2])
    mean_abs = ground.mean() if ground.size else np.nan
    max_abs = ground.max() if ground.size else np.nan
    rms = np.sqrt(np.mean(ground**2)) if ground.size else np.nan
    ranges = np.linalg.norm(points, axis=1)
    finite = np.count_nonzero(np.isfinite(points).all(axis=1))
    print(
        f"[HUB LIDAR3D_GEOM] points={len(points)} finite={finite} "
        f"ground={ground.size} ground_z_mean_abs={mean_abs:.6f} "
        f"ground_z_max_abs={max_abs:.6f} ground_z_rms={rms:.6f} "
        f"range_min={ranges.min():.6f} range_max={ranges.max():.6f}",
        flush=True,
    )


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--robot-usd", required=True)
    parser.add_argument("--scene-usd", required=True)
    parser.add_argument("--warmup-deadline", type=float,
                        default=time.monotonic() + WARMUP_TIMEOUT_SEC,
                        help="absolute monotonic deadline for the fixture's warm-up")
    args = parser.parse_args()

    os.environ["ISAAC_LIVESTREAM"] = "0"
    os.environ["ISAAC_OUTPUT_MODE"] = "python"
    sys.path.insert(0, str(Path(args.repo_root).resolve() / "framework"))
    from _kit_boot import time_kit_boot

    try:
        from isaac_devkit.output import (
            CameraOutput,
            ImuOutput,
            JointOutput,
            Lidar2dOutput,
            Lidar3dOutput,
            setup_output,
        )

        with time_kit_boot() as SimulationApp:
            app = SimulationApp({
                "headless": True,
                "extra_args": [
                    "--enable", "isaacsim.core.nodes",
                    "--enable", "isaacsim.sensors.experimental.rtx",
                    "--enable", "isaacsim.sensors.experimental.physics",
                ],
            })
        import numpy as np
        import omni.timeline
        import omni.usd
        from pxr import Usd, UsdGeom

        _write_hub_scene(args.robot_usd, args.scene_usd)
        ctx = omni.usd.get_context()
        opened = ctx.open_stage(args.scene_usd)
        assert (opened[0] if isinstance(opened, tuple) else opened), (args.scene_usd, opened)
        for _ in range(10):
            app.update()
        stage = ctx.get_stage()
        paths = hub_sensor_paths(stage)
        cloud_xform = UsdGeom.Xformable(stage.GetPrimAtPath(paths["3d_lidar"]))
        out = setup_output(
            cameras=[
                CameraOutput("hub_rgb", paths["camera"], _WIDTH, _HEIGHT),
                CameraOutput("hub_depth", paths["depth_camera"], _WIDTH, _HEIGHT, True),
            ],
            joint=JointOutput(_CHASSIS),
            imu=ImuOutput("hub_imu", paths["imu"]),
            lidars_3d=[Lidar3dOutput("hub_cloud", paths["3d_lidar"])],
            lidars_2d=[Lidar2dOutput("hub_scan", paths["2d_lidar"])],
        )
        counts = Counter()
        latest = {}
        cloud_to_world = None

        def record(kind, frame):
            nonlocal cloud_to_world
            assert frame.kind == kind
            # Between scans a lidar may have no returns on this tick.
            if kind == "lidar_3d":
                if frame.data.size == 0:
                    return
                cloud_to_world = cloud_xform.ComputeLocalToWorldTransform(
                    Usd.TimeCode.Default()
                )
            if kind == "lidar_2d" and frame.data["ranges"].size == 0:
                return
            counts[kind] += 1
            latest[kind] = frame.data

        kinds = ("rgb", "depth", "joint_state", "imu", "lidar_3d", "lidar_2d")
        for kind in kinds:
            out.register(partial(record, kind), kinds=[kind])
        omni.timeline.get_timeline_interface().play()
        start = time.monotonic()
        renders = _wait_for_sources(app, out, counts, kinds, deadline=args.warmup_deadline)
        print(f"[HUB WARMUP] renders={renders} seconds={time.monotonic() - start:.3f}",
              flush=True)

        for tag, kind in (
            ("RGB", "rgb"), ("DEPTH", "depth"), ("LIDAR3D", "lidar_3d"),
        ):
            if counts[kind]:
                data = latest[kind]
                print(f"[HUB {tag}] count={counts[kind]} dtype={data.dtype} "
                      f"shape={_array_shape(data)}", flush=True)
            else:
                print(f"[HUB {tag}] count=0", flush=True)
        if counts["lidar_3d"]:
            _print_lidar_3d_geometry(latest["lidar_3d"], cloud_to_world)
        if counts["depth"]:
            depth = latest["depth"]
            print(
                f"[HUB DEPTH_EMPTY] count={counts['depth']} "
                f"total={depth.size} finite={np.count_nonzero(np.isfinite(depth))} "
                f"inf={np.count_nonzero(np.isposinf(depth))} "
                f"zero={np.count_nonzero(depth == 0)} "
                f"nan={np.count_nonzero(np.isnan(depth))}", flush=True,
            )
        if counts["lidar_2d"]:
            ranges = latest["lidar_2d"]["ranges"]
            angles = latest["lidar_2d"]["angles"]
            print(
                f"[HUB LIDAR2D] count={counts['lidar_2d']} "
                f"dtype={ranges.dtype} shape={_array_shape(ranges)} "
                f"angles_dtype={angles.dtype} "
                f"angles_shape={_array_shape(angles)}",
                flush=True,
            )
        else:
            print("[HUB LIDAR2D] count=0", flush=True)
        joint_count = counts["joint_state"]
        names = len(latest["joint_state"]["names"]) if joint_count else 0
        print(f"[HUB JOINT] count={joint_count} names={names}", flush=True)
        olen = len(latest["imu"]["orientation"]) if counts["imu"] else 0
        print(f"[HUB IMU] count={counts['imu']} orientation_len={olen}",
              flush=True)
        _check_render_pause(app, out, counts.copy())
        print("[HUB EXIT CLEAN]", flush=True)
        app.close()
    except Exception as exc:  # noqa: BLE001 -- surfaced as a marker
        import traceback

        traceback.print_exc()
        print(f"[HUB RAISED] {type(exc).__name__}: {exc}", flush=True)


if __name__ == "__main__":
    _main()
