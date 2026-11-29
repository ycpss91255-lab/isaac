"""Measure output-hub lidar returns from a stationary USD wall (isaac#578)."""

import argparse
import sys
import traceback
from pathlib import Path

import numpy as np


def _wall_scene(stage, config_dir):
    from pxr import Gf, UsdGeom

    from isaac_devkit.output import Lidar2dOutput, Lidar3dOutput, setup_output
    from isaac_devkit.sensors import load_config, setup_sensor

    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.Xform.Define(stage, "/World")
    # The thin cube spans x=[8, 8.02], y=[3, 5], z=[1, 2] in metres.
    wall = UsdGeom.Cube.Define(stage, "/World/Wall")
    wall.CreateSizeAttr(1.0)
    wall.AddTranslateOp().Set(Gf.Vec3d(8.01, 4, 1.5))
    wall.AddScaleOp().Set(Gf.Vec3f(0.02, 2, 1))

    def mount(filename, xyz):
        config = load_config(config_dir / filename)
        config["mount"]["parent_prim"] = "/World"
        config["mount"]["pose"] = {"xyz": xyz, "rpy": [0, 0, 0]}
        return setup_sensor(config, stage)

    return setup_output(
        {"ISAAC_OUTPUT_MODE": "python"},
        lidars_3d=[Lidar3dOutput("cloud", mount("ouster_os1.yaml", [0, 0, 0]))],
        lidars_2d=[Lidar2dOutput("scan", mount("example_rotary_2d.yaml", [0, 4, 1.5]))],
    )


def _measure(app, output):
    import omni.timeline

    clouds = []
    scans = []

    def record_cloud(frame):
        # Only the wall lies in this range band. Norm is invariant under
        # swaps and sign flips, so this cut cannot hide a reflected axis.
        distance = np.linalg.norm(frame.data, axis=1)
        hits = frame.data[(distance > 6) & (distance < 12)]
        if hits.size:
            clouds.append(hits)

    def record_scan(frame):
        ranges = frame.data["ranges"]
        forward = np.abs(frame.data["angles"]) <= np.deg2rad(1.0)
        hits = ranges[forward & (ranges > 0)]
        if hits.size:
            scans.append(hits)

    output.register(record_cloud, kinds=["lidar_3d"])
    output.register(record_scan, kinds=["lidar_2d"])
    omni.timeline.get_timeline_interface().play()
    for step in range(300):
        app.update()
        output.step(float(step))
        if sum(map(len, clouds)) >= 100 and sum(map(len, scans)) >= 5:
            break

    if clouds:
        points = np.concatenate(clouds)
        x, y, z = np.median(points, axis=0)
        p95 = np.percentile(np.abs(points[:, 0] - 8.0), 95)
        print(f"[WALL CLOUD] n={len(points)} x={x} y={y} z={z} p95_dx={p95}", flush=True)
    if scans:
        ranges = np.concatenate(scans)
        print(f"[WALL SCAN] n={len(ranges)} median_range={np.median(ranges)}", flush=True)


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True, type=Path)
    root = parser.parse_args().repo_root
    sys.path.insert(0, str(root / "framework"))
    from _kit_boot import time_kit_boot

    with time_kit_boot() as SimulationApp:
        app = SimulationApp({"headless": True})
    try:
        import omni.usd

        context = omni.usd.get_context()
        context.new_stage()
        output = _wall_scene(context.get_stage(), root / "src/config/lidar")
        _measure(app, output)
        print("[WALL EXIT CLEAN]", flush=True)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()


if __name__ == "__main__":
    _main()
