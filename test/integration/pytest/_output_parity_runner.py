"""Compare legacy and experimental output readers on the same Jetbot ticks (#590)."""

import argparse
import os
import sys
import time
from collections import Counter
from pathlib import Path

from _kit_boot import time_kit_boot
from _output_hub_runner import (
    _CAMERA, _CHASSIS, _HEIGHT, _IMU, _STEPS, _WIDTH, _array_shape, _build_stage,
)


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


def _compare_ticks(app, legacy_sources, new_sources):
    import numpy as np
    import omni.timeline
    from isaac_devkit.output_hub import OutputHub

    legacy_hub, new_hub = OutputHub(), OutputHub()
    legacy_frames, new_frames = {}, {}
    legacy_hub.register(lambda frame: legacy_frames.update({frame.kind: frame.data}))
    new_hub.register(lambda frame: new_frames.update({frame.kind: frame.data}))

    counts = Counter()
    kinds = ("rgb", "depth", "joint_state", "imu")
    equal = dict.fromkeys(kinds, True)
    contiguous = {"rgb": True, "depth": True}
    shapes = {}
    seen = Counter()
    omni.timeline.get_timeline_interface().play()
    for tick in range(_STEPS * 2):  # RTX warm-up takes ~190 ticks on a cold run
        app.update()
        legacy_frames.clear()
        new_frames.clear()
        stamp = time.monotonic()
        legacy_hub.emit(stamp, legacy_sources)
        new_hub.emit(stamp, new_sources)
        for kind in kinds:
            seen["legacy", kind] += kind in legacy_frames
            seen["new", kind] += kind in new_frames
            if kind not in legacy_frames or kind not in new_frames:
                # Allow independent warm-up until the first paired reading.
                if counts[kind] and (kind in legacy_frames) != (kind in new_frames):
                    equal[kind] = False
                continue
            reference, current = legacy_frames[kind], new_frames[kind]
            counts[kind] += 1
            if kind in contiguous:
                expected_shape = (_HEIGHT, _WIDTH, 3) if kind == "rgb" else (_HEIGHT, _WIDTH)
                assert current.shape == expected_shape, (tick, kind, current.shape)
                shapes[kind] = _array_shape(current)
                contiguous[kind] &= current.flags.c_contiguous
                match = np.array_equal(reference, current)
            else:
                # Both hubs have normalized the joint and IMU fields to lists.
                match = reference == current
            if not match and equal[kind]:
                print(f"First {kind} mismatch at tick {tick}", flush=True)
            equal[kind] &= match

    for kind, tag in (("rgb", "RGB"), ("depth", "DEPTH"),
                      ("joint_state", "JOINT"), ("imu", "IMU")):
        passed = counts[kind] > 0 and equal[kind]
        frames = f" frames={counts[kind]}" if kind in contiguous else ""
        print(f"[PARITY {tag}] equal={int(passed)}{frames}", flush=True)
    print(f"[PARITY CONTIG] rgb={int(contiguous['rgb'] and counts['rgb'] > 0)} "
          f"depth={int(contiguous['depth'] and counts['depth'] > 0)}", flush=True)
    print(f"[PARITY SEEN] {dict(seen)}", flush=True)
    print(f"[PARITY SHAPE] rgb={shapes.get('rgb')} depth={shapes.get('depth')}", flush=True)


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--robot-usd", required=True)
    args = parser.parse_args()
    os.environ["ISAAC_LIVESTREAM"] = "0"
    os.environ["ISAAC_OUTPUT_MODE"] = "python"
    sys.path.insert(0, str(Path(args.repo_root).resolve() / "framework"))

    app = None
    try:
        from isaac_devkit.output import CameraOutput, ImuOutput, JointOutput
        from isaac_devkit.output_python import make_sources

        with time_kit_boot() as SimulationApp:
            app = SimulationApp({
                "headless": True,
                "extra_args": [
                    "--enable", "isaacsim.core.nodes",
                    "--enable", "isaacsim.sensors.experimental.physics",
                    "--enable", "isaacsim.sensors.experimental.rtx",
                ],
            })
        from isaacsim.sensors.experimental.physics import IMU

        stage = _build_stage(args.robot_usd)
        for _ in range(10):
            app.update()
        IMU.create(_IMU)
        cameras = [
            CameraOutput("hub_rgb", _CAMERA, _WIDTH, _HEIGHT),
            CameraOutput("hub_depth", _CAMERA, _WIDTH, _HEIGHT, True),
        ]
        joint, imu = JointOutput(_CHASSIS), ImuOutput("hub_imu", _IMU)
        legacy_sources = _legacy_sources(cameras, joint, imu)
        before = _camera_params(stage)
        new_sources = make_sources(cameras, joint, imu)
        after = _camera_params(stage)
        print("Camera parameters (horizontal aperture, vertical aperture, focal length)", flush=True)
        print(f"[PARITY CAMPARAMS] before={before} after={after} "
              f"changed={int(before != after)}", flush=True)

        _compare_ticks(app, legacy_sources, new_sources)
        print("[PARITY EXIT CLEAN]", flush=True)
    except Exception as exc:  # noqa: BLE001 -- Kit reports failures via markers
        import traceback

        traceback.print_exc()
        print(f"[PARITY RAISED] {type(exc).__name__}: {exc}", flush=True)
    finally:
        if app is not None:
            app.close()


if __name__ == "__main__":
    _main()
