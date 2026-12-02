"""Measure output-hub lidar returns from a stationary USD wall (isaac#578)."""

import argparse
import sys
import time
import traceback
from pathlib import Path

import numpy as np


def _wall_scene(stage):
    import omni.replicator.core as rep
    from pxr import Gf, UsdGeom, UsdRender

    from isaac_devkit.output import Lidar2dOutput, Lidar3dOutput, setup_output
    from _usd_sensor_fixtures import lidar

    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.Xform.Define(stage, "/World")
    # The thin cube spans x=[8, 8.02], y=[3, 5], z=[1, 2] in metres.
    wall = UsdGeom.Cube.Define(stage, "/World/Wall")
    wall.CreateSizeAttr(1.0)
    wall.AddTranslateOp().Set(Gf.Vec3d(8.01, 4, 1.5))
    wall.AddScaleOp().Set(Gf.Vec3f(0.02, 2, 1))

    cloud_path = "/World/Cloud"
    scan_path = "/World/ScanMount/Scan"
    lidar(stage, cloud_path, list(range(-15, 16, 2)))
    scan_mount = UsdGeom.Xform.Define(stage, "/World/ScanMount")
    scan_mount.AddTranslateOp().Set(Gf.Vec3d(0, 3.25, 1.5))
    lidar(stage, scan_path, [0])
    output = setup_output(
        {"ISAAC_OUTPUT_MODE": "python"},
        lidars_3d=[Lidar3dOutput("cloud", cloud_path)],
        lidars_2d=[Lidar2dOutput("scan", scan_path)],
    )
    # Read the official annotator on the same render product and simulation tick.
    products = {
        str(prim.GetPath()): UsdRender.Product(prim).GetCameraRel().GetTargets()
        for prim in stage.TraverseAll() if prim.IsA(UsdRender.Product)
    }
    matching = [path for path, cameras in products.items()
                if list(map(str, cameras)) == [cloud_path]]
    assert len(matching) == 1, (cloud_path, products)
    annotator = rep.AnnotatorRegistry.get_annotator("GenericModelOutput", device="cpu")
    annotator.attach(matching[0])
    return output, annotator


def _measure(app, output, annotator, destination):
    import omni.timeline
    from isaacsim.sensors.experimental.rtx import parse_generic_model_output_data

    samples = {}
    scans = []
    timeline = omni.timeline.get_timeline_interface()

    def record_cloud(frame):
        if "points" in samples or len(frame.data) < 100:
            return
        raw = annotator.get_data("cuda")
        if isinstance(raw, dict):
            raw = raw["data"]
        gmo = parse_generic_model_output_data(raw)
        xyz = np.column_stack((gmo.x, gmo.y, gmo.z))
        # The public cloud omits zero-range rows emitted by RTX (#591).
        samples["reference"] = xyz[np.any(xyz != 0, axis=1)]
        samples["points"] = frame.data.copy()

    def record_scan(frame):
        if "ranges" in samples:
            return
        hit = frame.data["ranges"] > 0
        if np.any(hit):
            scans.append((frame.stamp, frame.data["ranges"][hit], frame.data["angles"][hit]))
        # The first callback can contain only one sector of a rotary scan.
        # Collect across two 10 Hz revolutions after the first positive return.
        if scans and frame.stamp - scans[0][0] >= 0.2:
            samples["ranges"] = np.concatenate([ranges for _, ranges, _ in scans])
            samples["angles"] = np.concatenate([angles for _, _, angles in scans])

    output.register(record_cloud, kinds=["lidar_3d"])
    output.register(record_scan, kinds=["lidar_2d"])
    timeline.play()
    deadline = time.monotonic() + 240.0
    while "points" not in samples or "ranges" not in samples:
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Timed out waiting for wall returns, captured {sorted(samples)}")
        app.update()
        output.step(timeline.get_current_time())
    np.savez(destination, **samples)


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--samples", required=True, type=Path)
    args = parser.parse_args()
    root = args.repo_root
    sys.path.insert(0, str(root / "framework"))
    from _kit_boot import time_kit_boot

    with time_kit_boot() as SimulationApp:
        app = SimulationApp({
            "headless": True,
            "extra_args": ["--enable", "isaacsim.sensors.experimental.rtx"],
        })
    try:
        import omni.usd

        context = omni.usd.get_context()
        context.new_stage()
        output, annotator = _wall_scene(context.get_stage())
        _measure(app, output, annotator, args.samples)
        print("[WALL EXIT CLEAN]", flush=True)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()


if __name__ == "__main__":
    _main()
