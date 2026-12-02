"""Measure output-hub lidar returns from a stationary USD wall (isaac#578)."""

import argparse
import sys
import traceback
from pathlib import Path

import numpy as np


def _wall_scene(stage, config_dir):
    import omni.replicator.core as rep
    from pxr import Gf, UsdGeom, UsdRender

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

    cloud_path = mount("ouster_os1.yaml", [0, 0, 0])
    scan_path = mount("example_rotary_2d.yaml", [0, 3.25, 1.5])
    output = setup_output(
        {"ISAAC_OUTPUT_MODE": "python"},
        lidars_3d=[Lidar3dOutput("cloud", cloud_path)],
        lidars_2d=[Lidar2dOutput("scan", scan_path)],
    )
    # The OS1 asset composes its OmniLidar below the mount. Read the official
    # annotator on that sensor's render product to compare the very same tick.
    products = {
        str(prim.GetPath()): UsdRender.Product(prim).GetCameraRel().GetTargets()
        for prim in stage.TraverseAll() if prim.IsA(UsdRender.Product)
    }
    matching = [path for path, cameras in products.items()
                if any(camera.HasPrefix(cloud_path) for camera in cameras)]
    assert len(matching) == 1, (cloud_path, products)
    annotator = rep.AnnotatorRegistry.get_annotator("GenericModelOutput", device="cpu")
    annotator.attach(matching[0])
    return output, annotator


def _measure(app, output, annotator, destination):
    import omni.timeline
    from isaacsim.sensors.experimental.rtx import parse_generic_model_output_data

    samples = {}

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
        if np.count_nonzero(hit) >= 5:
            samples["ranges"] = frame.data["ranges"][hit].copy()
            samples["angles"] = frame.data["angles"][hit].copy()

    output.register(record_cloud, kinds=["lidar_3d"])
    output.register(record_scan, kinds=["lidar_2d"])
    omni.timeline.get_timeline_interface().play()
    for step in range(300):
        app.update()
        output.step(float(step))
        if "points" in samples and "ranges" in samples:
            break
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
        app = SimulationApp({"headless": True})
    try:
        import omni.usd

        context = omni.usd.get_context()
        context.new_stage()
        output, annotator = _wall_scene(context.get_stage(), root / "src/config/lidar")
        _measure(app, output, annotator, args.samples)
        print("[WALL EXIT CLEAN]", flush=True)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()


if __name__ == "__main__":
    _main()
