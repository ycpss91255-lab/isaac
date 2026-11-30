"""Read RTX lidar returns after setup_sensor loads a custom USD or a picoScan100 variant."""

import argparse
import sys
import traceback
from pathlib import Path

from _kit_boot import time_kit_boot

FAR_RANGE_ATTR = "omni:sensor:Core:farRangeM"
CUSTOM_RANGE_M = 17.25


def _export_custom_lidar(ctx, asset):
    from isaacsim.sensors.experimental.rtx import Lidar

    ctx.new_stage()
    scratch = ctx.get_stage()
    # NVIDIA's Lidar.create supports authoring Core attributes on the asset.
    # https://docs.isaacsim.omniverse.nvidia.com/6.2.0/sensors/isaacsim_sensors_rtx_lidar.html
    lidar = Lidar.create(
        "/CustomLidar", config="Example_Rotary_2D", attributes={FAR_RANGE_ATTR: CUSTOM_RANGE_M}
    )
    scratch.SetDefaultPrim(lidar.prims[0])
    # Flatten the composed sensor so the test file carries its emitter arrays.
    if not scratch.Flatten().Export(str(asset)):
        raise RuntimeError(f"Failed to export {asset}")
    ctx.close_stage()


def _read_points(app, path):
    import numpy as np
    import omni.timeline
    from isaacsim.sensors.experimental.rtx import LidarSensor, parse_generic_model_output_data

    # NVIDIA extension source: isaacsim.sensors.experimental.rtx/impl/lidar_sensor.py
    sensor = LidarSensor(path, annotators=["generic-model-output"])
    timeline = omni.timeline.get_timeline_interface()
    timeline.play()
    try:
        for _ in range(120):
            app.update()
            data, _ = sensor.get_data("generic-model-output")
            if data is None or data.size == 0:
                continue
            gmo = parse_generic_model_output_data(data)
            if gmo.numElements:
                ranges = np.asarray(gmo.z)
                hits = np.count_nonzero(np.isfinite(ranges) & (ranges > 0))
                if hits:
                    return hits
        raise AssertionError(f"No lidar returns from {path} after 120 updates")
    finally:
        timeline.stop()


def run(args, app):
    import omni.usd
    from pxr import Gf, UsdGeom

    from isaac_devkit.output_python import _resolve_lidar_path
    from isaac_devkit.sensors import load_config, setup_sensor

    ctx = omni.usd.get_context()
    cfg = load_config(args.yaml)
    custom = "usd_path" in cfg["sensor"]
    if custom:
        _export_custom_lidar(ctx, cfg["sensor"]["usd_path"])

    ctx.new_stage()
    stage = ctx.get_stage()
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.Xform.Define(stage, "/World/Robot/base_link")
    # Targets on either side give the planar scans a surface at sensor height.
    for name, x in (("Left", -5.0), ("Right", 5.0)):
        target = UsdGeom.Cube.Define(stage, f"/World/{name}")
        target.CreateSizeAttr(4.0)
        target.AddTranslateOp().Set(Gf.Vec3d(x, 0.0, 0.0))

    root = setup_sensor(cfg, stage)
    path = _resolve_lidar_path(stage, root)
    if custom:
        far_range = stage.GetPrimAtPath(path).GetAttribute(FAR_RANGE_ATTR).Get()
        assert far_range == CUSTOM_RANGE_M, f"{path} loaded with farRangeM={far_range}"
    else:
        # A matching default on the referenced asset would also give a composed
        # selection. Require a selection authored on this stage by setup_sensor.
        spec = stage.GetEditTarget().GetPrimSpecForScenePath(root)
        for name, expected in cfg["sensor"]["variant"].items():
            variants = stage.GetPrimAtPath(root).GetVariantSet(name)
            assert expected in variants.GetVariantNames(), f"Missing {name} variant {expected}"
            assert spec.variantSelections[name] == expected, f"Missing {name} selection on {root}"
            assert variants.GetVariantSelection() == expected, f"Wrong {name} variant on {root}"

    return _read_points(app, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--yaml", required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))

    with time_kit_boot() as SimulationApp:
        app = SimulationApp({
            "headless": True,
            "extra_args": ["--enable", "isaacsim.sensors.experimental.rtx"],
        })
    try:
        points = run(args, app)
        print(f"[LIDAR POINTS] {points}", flush=True)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()
