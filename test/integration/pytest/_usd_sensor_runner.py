"""Load the pxr-authored stage and read each sensor through its #610 API."""

import argparse
import importlib
import json
import sys
import traceback
from pathlib import Path

from _kit_boot import time_kit_boot


def bind(info):
    from _usd_sensor_fixtures import RESOLUTION

    module, name = info.official_api.rsplit(".", 1)
    wrapper = getattr(importlib.import_module(module), name)
    if info.type == "imu":
        return wrapper(info.path)
    if info.type.endswith("_lidar"):
        return wrapper(info.path, annotators=["generic-model-output"])
    annotators = (
        ["rgb"] if info.type == "camera" else ["distance_to_image_plane", "depth_sensor_distance"]
    )
    # The Isaac wrapper takes (height, width), USD RenderProduct takes (width, height).
    return wrapper(info.path, resolution=RESOLUTION[::-1], annotators=annotators)


def read_sample(kind, sensor):
    import numpy as np

    if kind == "imu":
        reading = sensor.get_sensor_reading()
        if reading.is_valid:
            quaternion = [reading.orientation_w, reading.orientation_x,
                          reading.orientation_y, reading.orientation_z]
            return {"orientation_norm": float(np.linalg.norm(quaternion))}
        return None

    if kind.endswith("_lidar"):
        from isaacsim.sensors.experimental.rtx import parse_generic_model_output_data

        data, _ = sensor.get_data("generic-model-output")
        if data is None or not data.size:
            return None
        scan = parse_generic_model_output_data(data)
        # scanComplete needs BASIC auxiliary output. Hit ranges and elevations
        # are available in the default GMO buffer without auxiliary data.
        if not scan.numElements:
            return None
        # The authored rotary profile emits spherical (azimuth, elevation, range) data.
        assert "SPHERICAL" in str(scan.elementsCoordsType).upper(), scan.elementsCoordsType
        ranges = np.asarray(scan.z[:scan.numElements])
        hits = np.isfinite(ranges) & (ranges > 0)
        if hits.any():
            elevations = np.asarray(scan.y[:scan.numElements])[hits]
            return {"hits": int(hits.sum()), "elevations": np.unique(elevations.round(1)).tolist()}
        return None

    annotator = "rgb" if kind == "camera" else "distance_to_image_plane"
    image, _ = sensor.get_data(annotator)
    if image is None or not image.size:
        return None
    if kind == "camera":
        rgb = image.numpy()[..., :3]
        if rgb.any():
            return {"shape": list(rgb.shape), "max": int(rgb.max())}
    else:
        depth = image.numpy()
        center = float(depth[depth.shape[0] // 2, depth.shape[1] // 2].item())
        stereo, _ = sensor.get_data("depth_sensor_distance")
        if np.isfinite(center) and center > 0 and stereo is not None and stereo.size:
            return {"center_m": center, "shape": list(stereo.shape[:2]),
                    "product": str(sensor.render_product.GetPath())}
    return None


def run(app, path):
    import omni.timeline
    import omni.usd
    from _usd_sensor_fixtures import RIG, write_sensor_scene
    from isaac_devkit.sensor_dispatch import classify_sensors

    write_sensor_scene(path)
    ctx = omni.usd.get_context()
    opened = ctx.open_stage(str(path))
    assert (opened[0] if isinstance(opened, tuple) else opened), (path, opened)
    for _ in range(10):
        app.update()
    sensors = {}
    for info in classify_sensors(ctx.get_stage()):
        if info.path.startswith(RIG + "/"):
            assert info.type not in sensors, info
            sensors[info.type] = bind(info)

    timeline = omni.timeline.get_timeline_interface()
    timeline.play()
    samples = {}
    try:
        for _ in range(3300):
            app.update()
            for kind in sensors.keys() - samples.keys():
                sample = read_sample(kind, sensors[kind])
                if sample is not None:
                    samples[kind] = sample
            if samples.keys() == sensors.keys():
                break
    finally:
        timeline.stop()
    assert sensors.keys() == samples.keys(), f"No data from {sensors.keys() - samples.keys()}"
    print("[USD SENSOR DATA] " + json.dumps(samples), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("usd_path", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))
    with time_kit_boot() as SimulationApp:
        app = SimulationApp({
            "headless": True,
            "extra_args": ["--enable", "isaacsim.sensors.experimental.rtx",
                           "--enable", "isaacsim.sensors.experimental.physics"],
        })
    try:
        run(app, args.usd_path)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()
