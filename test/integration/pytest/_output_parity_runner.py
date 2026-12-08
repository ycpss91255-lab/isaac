import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from _output_hub_runner import (
    _CAMERA, _CHASSIS, _HEIGHT, _IMU, _STEPS, _WIDTH, _array_shape, _build_stage,
)

_IMAGE_KINDS = ("rgb", "depth")
_AA_OP = "/rtx/post/aa/op"


def _legacy_sources(cameras, joint, imu):
    """Frozen camera, joint and IMU source construction from before #590."""
    sources = []
    if cameras:
        import omni.replicator.core as rep

        for cam in cameras:
            product = rep.create.render_product(
                cam.prim, (cam.width, cam.height)
            )
            kind = "depth" if cam.depth else "rgb"
            annotator = rep.AnnotatorRegistry.get_annotator(
                "distance_to_image_plane" if cam.depth else "rgb"
            )
            annotator.attach([product])
            sources.append((cam.name, kind, _annotator_reader(annotator)))
    if joint is not None:
        from isaacsim.sensors.experimental.physics import JointStateSensor

        sensor = JointStateSensor(joint.prim)
        sources.append(("joint_state", "joint_state", _joint_reader(sensor)))
    if imu is not None:
        from isaacsim.sensors.experimental.physics import IMUSensor

        sensor = IMUSensor(imu.prim)
        sources.append((imu.name, "imu", _imu_reader(sensor)))
    return sources


def _annotator_reader(annotator):
    def read():
        data = annotator.get_data()
        if data is None or getattr(data, "size", 0) == 0:
            return None
        return data

    return read


def _joint_reader(sensor):
    def read():
        reading = sensor.get_sensor_reading()
        if not reading.is_valid:
            return None
        return {
            "names": list(reading.dof_names),
            "positions": list(reading.positions),
            "velocities": list(reading.velocities),
            "efforts": list(reading.efforts),
        }

    return read


def _imu_reader(sensor):
    def read():
        r = sensor.get_sensor_reading()
        if not r.is_valid:
            return None
        return {
            "lin_acc": [r.linear_acceleration_x, r.linear_acceleration_y,
                        r.linear_acceleration_z],
            "ang_vel": [r.angular_velocity_x, r.angular_velocity_y,
                        r.angular_velocity_z],
            "orientation": [r.orientation_w, r.orientation_x,
                            r.orientation_y, r.orientation_z],
        }

    return read


def _camera_params(stage):
    from pxr import UsdGeom

    camera = UsdGeom.Camera.Get(stage, _CAMERA)
    return (camera.GetHorizontalApertureAttr().Get(),
            camera.GetVerticalApertureAttr().Get(),
            camera.GetFocalLengthAttr().Get())


def _measure_raw_camera():
    from isaacsim.sensors.experimental.rtx import CameraSensor

    measurements = {}
    original_get_data = CameraSensor.get_data

    def get_data(sensor, *args, **kwargs):
        result = original_get_data(sensor, *args, **kwargs)
        data, _ = result
        if data is not None and args:
            array = data.numpy()
            measurement = measurements.setdefault(args[0], {"c_contiguous": True, "calls": 0})
            measurement["c_contiguous"] &= array.flags.c_contiguous
            measurement["shape"] = _array_shape(array)
            measurement["dtype"] = str(array.dtype)
            measurement["calls"] += 1
        return result

    CameraSensor.get_data = get_data
    return measurements


def _check_capture_aa(stage, settings):
    """Read the effective AA configuration for every product rendering HubCam."""
    from pxr import UsdRender

    products = {
        str(prim.GetPath()): (
            prim.GetAttribute("omni:rtx:post:aa:op").Get(),
            prim.GetAttribute("omni:rtx:post:aa:limitedOps").Get(),
        )
        for prim in stage.TraverseAll()
        if prim.IsA(UsdRender.Product)
        and _CAMERA in map(str, UsdRender.Product(prim).GetCameraRel().GetTargets())
    }
    op = settings.get(_AA_OP)
    limited = settings.get("/rtx-transient/post/aa/limitedOps")
    if (op, limited) != (0, False) or set(products.values()) != {("none", False)}:
        raise RuntimeError(f"AA readback op={op} limitedOps={limited} products={products}")
    return products


def _capture_ticks(app, sources, out_dir, compare_from, camera_before, camera_after, raw_camera):
    import carb.settings
    import numpy as np
    import omni.timeline
    import omni.usd
    from isaac_devkit.output_hub import OutputHub
    from isaacsim.core.simulation_manager import SimulationManager

    images = {kind: {} for kind in _IMAGE_KINDS}
    physics = {"joint_state": {}, "imu": {}}
    saved_frames = {}
    frames = {}
    hub = OutputHub()
    hub.register(lambda frame: frames.update({frame.kind: frame.data}))

    settings = carb.settings.get_settings()
    stage = omni.usd.get_context().get_stage()
    products = {}
    omni.timeline.get_timeline_interface().play()
    for tick in range(_STEPS * 2):  # RTX warm-up takes ~190 ticks on a cold run
        app.update()
        if tick >= compare_from:
            products = _check_capture_aa(stage, settings)
        frames.clear()
        # The frozen legacy readers only provide payloads. Use readout time
        # for those frames; parity compares payloads at each polled tick.
        hub.emit(SimulationManager.get_simulation_time(), sources,
                 physics_step=SimulationManager.get_num_physics_steps())
        for kind, data in frames.items():
            if kind in images:
                images[kind][tick] = {
                    "sha256": hashlib.sha256(data.tobytes()).hexdigest(),
                    "dtype": str(data.dtype),
                    "shape": _array_shape(data),
                    "c_contiguous": data.flags.c_contiguous,
                }
                if tick >= compare_from:
                    # The sensor can reuse the buffer on subsequent updates.
                    saved_frames[f"{kind}_{tick}"] = data.copy()
            else:
                # Convert any NumPy scalars left in the hub's lists to JSON values.
                physics[kind][tick] = {
                    field: np.asarray(values).tolist() for field, values in data.items()
                }

    aa_op = settings.get(_AA_OP)
    print(f"[PARITY AA] op={aa_op}", flush=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    np.savez(out_dir / "frames.npz", **saved_frames)
    (out_dir / "physics.json").write_text(json.dumps(physics), encoding="utf-8")
    metadata = {
        "images": images,
        "camera_before": camera_before,
        "camera_after": camera_after,
        "aa_op": aa_op,
        "product_aa": products,
        "raw_camera": raw_camera,
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")


def _compare_images(legacy_frames, new_frames, keys):
    import numpy as np

    mismatched = 0
    max_diff = float("nan")
    total_mean_abs_diff = total_frac_differing = 0.0
    for key in keys:
        reference, current = legacy_frames[key], new_frames[key]
        if reference.shape != current.shape:
            mismatched += 1
            total_mean_abs_diff = total_frac_differing = float("nan")
            continue
        different = reference != current
        has_difference = different.any()
        mismatched += int(has_difference or reference.dtype != current.dtype)
        difference = 0.0
        if has_difference:
            # Promote RGB before subtracting and skip equal depth infinities.
            with np.errstate(invalid="ignore"):
                delta = reference[different].astype(np.float64) - current[different]
            abs_delta = np.nan_to_num(np.abs(delta), nan=np.inf, posinf=np.inf)
            difference = abs_delta.max()
            total_mean_abs_diff += abs_delta.sum() / reference.size
            total_frac_differing += abs_delta.size / reference.size
        max_diff = np.fmax(max_diff, difference)
    frame_count = len(keys) or float("nan")
    return (mismatched, max_diff, total_mean_abs_diff / frame_count,
            total_frac_differing / frame_count)


def _compare(legacy_dir, new_dir):
    import numpy as np

    legacy_meta = json.loads((legacy_dir / "metadata.json").read_text(encoding="utf-8"))
    new_meta = json.loads((new_dir / "metadata.json").read_text(encoding="utf-8"))
    print(f"[PARITY AA] legacy_op={legacy_meta.get('aa_op')} new_op={new_meta.get('aa_op')}")
    max_diffs = {}
    first_frames = {}
    with (np.load(legacy_dir / "frames.npz") as legacy_frames,
          np.load(new_dir / "frames.npz") as new_frames):
        paired_keys = set(legacy_frames.files) & set(new_frames.files)
        for kind in _IMAGE_KINDS:
            keys = sorted(key for key in paired_keys if key.startswith(f"{kind}_"))
            if keys:
                first_key = min(keys, key=lambda key: int(key.rsplit("_", 1)[1]))
                first_frames[kind] = new_frames[first_key]
            mismatched, max_diff, mean_abs_diff, frac_differing = _compare_images(
                legacy_frames, new_frames, keys,
            )
            max_diffs[kind] = max_diff
            equal = bool(keys) and mismatched == 0
            print(f"[PARITY {kind.upper()}] equal={int(equal)} "
                  f"frames={len(keys)} mismatched={mismatched}")
            if kind == "rgb":
                print(f"[PARITY RGBDIFF] mean_abs_diff={mean_abs_diff:.6f} "
                      f"frac_differing={frac_differing:.6f} max_diff={max_diff}")

    rgb_nonzero = rgb_mean = rgb_std = depth_finite = 0.0
    depth_unique = 0
    rgb, depth = first_frames.get("rgb"), first_frames.get("depth")
    if rgb is not None and rgb.size:
        rgb_nonzero = np.count_nonzero(rgb) / rgb.size
        rgb_mean = rgb.mean()
        rgb_std = rgb.std()
    if depth is not None and depth.size:
        finite = np.isfinite(depth)
        depth_finite = np.count_nonzero(finite) / depth.size
        depth_unique = np.unique(depth[finite]).size
    print(f"[PARITY STATS] rgb_nonzero={rgb_nonzero:.6f} rgb_mean={rgb_mean:.6f} "
          f"rgb_std={rgb_std:.6f} "
          f"depth_finite={depth_finite:.6f} depth_unique={depth_unique}")

    legacy_physics = json.loads((legacy_dir / "physics.json").read_text(encoding="utf-8"))
    new_physics = json.loads((new_dir / "physics.json").read_text(encoding="utf-8"))
    for kind, tag in (("joint_state", "JOINT"), ("imu", "IMU")):
        legacy_readings, new_readings = legacy_physics[kind], new_physics[kind]
        ticks_equal = legacy_readings.keys() == new_readings.keys()
        ticks = legacy_readings.keys() & new_readings.keys()
        equal = ticks_equal and bool(ticks) and all(
            legacy_readings[t] == new_readings[t] for t in ticks
        )
        print(f"[PARITY {tag}] equal={int(equal)} frames={len(ticks)} "
              f"ticks_equal={int(ticks_equal)}")

    contiguous, shapes = {}, {}
    for kind in _IMAGE_KINDS:
        frames = new_meta["images"][kind].values()
        contiguous[kind] = int(bool(frames) and all(frame["c_contiguous"] for frame in frames))
        shapes[kind] = ",".join(sorted({frame["shape"] for frame in frames})) or "None"
    print(f"[PARITY CONTIG] rgb={contiguous['rgb']} depth={contiguous['depth']}")
    print(f"[PARITY SHAPE] rgb={shapes['rgb']} depth={shapes['depth']}")

    raw_camera = new_meta.get("raw_camera", {})
    raw_rgb = raw_camera.get("rgb", {})
    raw_depth = raw_camera.get("distance_to_image_plane", {})
    print(f"[PARITY RAW] rgb_c_contiguous={int(raw_rgb.get('c_contiguous', False))} "
          f"depth_c_contiguous={int(raw_depth.get('c_contiguous', False))} "
          f"rgb_shape={raw_rgb.get('shape')} depth_shape={raw_depth.get('shape')} "
          f"rgb_dtype={raw_rgb.get('dtype')} depth_dtype={raw_depth.get('dtype')}")

    legacy_before = tuple(legacy_meta["camera_before"])
    legacy_after = tuple(legacy_meta["camera_after"])
    new_before = tuple(new_meta["camera_before"])
    new_after = tuple(new_meta["camera_after"])
    print(f"[PARITY CAMPARAMS] legacy_before={legacy_before} legacy_after={legacy_after} "
          f"new_before={new_before} new_after={new_after} changed={int(new_after != new_before)}")
    print(f"[PARITY CAMDIFF] legacy_vs_new_after_equal={int(legacy_after == new_after)}")
    print(f"[PARITY MAXDIFF] rgb={max_diffs['rgb']} depth={max_diffs['depth']}")
    print("[PARITY COMPARE DONE]", flush=True)


def _capture(args):
    os.environ["ISAAC_LIVESTREAM"] = "0"
    sys.path.insert(0, str(args.repo_root.resolve() / "framework"))

    app = None
    try:
        from _kit_boot import time_kit_boot
        from isaac_devkit.output import CameraOutput, ImuOutput, JointOutput

        extra_args = [
            # Match the AA settings in omni.syntheticdata's sensors test suite.
            "--/rtx-transient/post/aa/limitedOps=false",
            "--/rtx-defaults/post/aa/op=0",
            "--/rtx/post/aa/op=0",
            "--enable", "isaacsim.core.nodes",
            "--enable", "isaacsim.sensors.experimental.physics",
        ]
        if args.mode == "new":
            extra_args.extend(["--enable", "isaacsim.sensors.experimental.rtx"])
        with time_kit_boot() as SimulationApp:
            app = SimulationApp({"headless": True, "anti_aliasing": 0, "extra_args": extra_args})
        from isaacsim.sensors.experimental.physics import IMU
        from pxr import Gf, UsdGeom

        stage = _build_stage(args.robot_usd)
        # The shared depth test points HubCam at the sky. For parity, point it
        # back down at the lit ground from 3 m above the stage origin.
        camera = UsdGeom.Xformable(stage.GetPrimAtPath(_CAMERA))
        ops = {op.GetOpType(): op for op in camera.GetOrderedXformOps()}
        if UsdGeom.XformOp.TypeTranslate not in ops:
            raise RuntimeError(f"{_CAMERA} is missing the expected translate xform op")
        if UsdGeom.XformOp.TypeRotateX not in ops:
            raise RuntimeError(f"{_CAMERA} is missing the expected rotateX xform op")
        ops[UsdGeom.XformOp.TypeTranslate].Set(Gf.Vec3d(0.0, 0.0, 3.0))
        ops[UsdGeom.XformOp.TypeRotateX].Set(0.0)
        for _ in range(10):
            app.update()
        IMU.create(_IMU)
        cameras = [
            CameraOutput("hub_rgb", _CAMERA, _WIDTH, _HEIGHT),
            CameraOutput("hub_depth", _CAMERA, _WIDTH, _HEIGHT, True),
        ]
        joint, imu = JointOutput(_CHASSIS), ImuOutput("hub_imu", _IMU)
        before = _camera_params(stage)
        raw_camera = {}
        if args.mode == "legacy":
            sources = _legacy_sources(cameras, joint, imu)
        else:
            from isaac_devkit.output_python import make_sources

            raw_camera = _measure_raw_camera()
            sources = make_sources(cameras, joint, imu)
        after = _camera_params(stage)

        _capture_ticks(app, sources, args.out_dir, args.compare_from, before, after, raw_camera)
        print("[PARITY EXIT CLEAN]", flush=True)
    except Exception as exc:  # noqa: BLE001 -- Kit reports failures via markers
        import traceback

        traceback.print_exc()
        print(f"[PARITY RAISED] {type(exc).__name__}: {exc}", flush=True)
    finally:
        if app is not None:
            app.close()


def _main():
    parser = argparse.ArgumentParser(
        description=(
            "Capture Jetbot output in separate Kit boots and compare saved ticks "
            "(#590). Run legacy and new with Isaac's python.sh. Run compare with any "
            "Python that has NumPy. CameraSensor can change the authored camera "
            "aperture, so each capture builds its own stage and uses one set of "
            "sources."
        )
    )
    parser.add_argument("--mode", choices=("legacy", "new", "compare"), required=True)
    parser.add_argument("--repo-root", type=Path)
    parser.add_argument("--robot-usd")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--compare-from", type=int, default=2 * _STEPS - 50,
                        help="first tick to save in frames.npz (default: %(default)s)")
    parser.add_argument("--legacy-dir", type=Path)
    parser.add_argument("--new-dir", type=Path)
    args = parser.parse_args()

    if args.mode == "compare":
        if args.legacy_dir is None or args.new_dir is None:
            parser.error("compare mode requires --legacy-dir and --new-dir")
        _compare(args.legacy_dir, args.new_dir)
    else:
        if args.repo_root is None or args.robot_usd is None or args.out_dir is None:
            parser.error(f"{args.mode} mode requires --repo-root, --robot-usd and --out-dir")
        if args.compare_from < 0:
            parser.error("--compare-from must be nonnegative")
        _capture(args)


if __name__ == "__main__":
    _main()
