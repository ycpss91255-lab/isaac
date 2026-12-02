"""Experimental RTX and physics sensor readers for Python output mode.

Isaac imports are function-local (ADR-0017 section 8 / ADR-0023). Each reader
returns data for OutputHub to normalize, or None when no new reading is ready.
"""

# Isaac Sim 6.2 sensor APIs: https://docs.isaacsim.omniverse.nvidia.com/6.2.0/
# Implementations in the Isaac Sim image:
# /isaac-sim/exts/isaacsim.sensors.experimental.rtx/**/camera_sensor.py
# /isaac-sim/exts/isaacsim.sensors.experimental.physics/**/joint_state_sensor.py
# /isaac-sim/exts/isaacsim.sensors.experimental.physics/**/imu_sensor.py


def make_sources(cameras, joint, imu, lidars_3d=(), lidars_2d=()):
    """Create annotators / sensors; return ``[(name, kind, reader)]``."""
    sources = []
    if cameras:
        from isaacsim.sensors.experimental.rtx import CameraSensor
        from omni.replicator.core import annotators as rep_annotators

        annotators_by_camera = {}
        camera_sources = []
        for cam in cameras:
            key = (cam.prim, cam.width, cam.height)
            kind = "depth" if cam.depth else "rgb"
            annotator = "distance_to_image_plane" if cam.depth else "rgb"
            annotators_by_camera.setdefault(key, {})[annotator] = None
            camera_sources.append((cam.name, kind, key, annotator))

        # One sensor per camera and resolution shares one render product, as in the legacy path.
        sensors = {}
        for key, annotators in annotators_by_camera.items():
            prim, width, height = key
            sensor = CameraSensor(prim, resolution=(height, width), annotators=list(annotators))
            clock = rep_annotators.get("rpFabricTime")
            clock.attach(str(sensor.render_product.GetPath()))
            sensors[key] = (sensor, clock)
        for name, kind, key, annotator in camera_sources:
            sensor, clock = sensors[key]
            sources.append((name, kind, _camera_reader(sensor, annotator, clock)))
    if joint is not None:
        from isaacsim.sensors.experimental.physics import JointStateSensor

        sensor = JointStateSensor(joint.prim)
        sources.append(("joint_state", "joint_state", _joint_reader(sensor)))
    if imu is not None:
        from isaacsim.sensors.experimental.physics import IMUSensor

        sensor = IMUSensor(imu.prim)
        sources.append((imu.name, "imu", _imu_reader(sensor)))
    if lidars_3d or lidars_2d:
        from isaac_devkit.sensors import _enable_extensions

        _enable_extensions("isaacsim.sensors.experimental.rtx")
        from isaacsim.core.experimental.utils import stage as stage_utils
        from isaacsim.sensors.experimental.rtx import LidarSensor
        from pxr import Sdf

        stage = stage_utils.get_current_stage(backend="usd")
        for kind, lidars in (("lidar_3d", lidars_3d), ("lidar_2d", lidars_2d)):
            for lidar in lidars:
                path = _resolve_lidar_path(stage, lidar.prim)
                if kind == "lidar_3d":
                    prim = stage.GetPrimAtPath(path)
                    token = Sdf.ValueTypeNames.Token
                    prim.CreateAttribute("omni:sensor:Core:elementsCoordsType", token).Set("CARTESIAN")
                    prim.CreateAttribute("omni:sensor:Core:outputFrameOfReference", token).Set("SENSOR")
                sensor = LidarSensor(path, annotators=["generic-model-output"])
                sources.append((lidar.name, kind, _lidar_reader(sensor, kind)))
    return sources


def _camera_reader(sensor, annotator, clock):
    from fractions import Fraction

    import numpy as np

    last_time = None

    def read():
        nonlocal last_time
        timing = clock.get_data()
        denominator = timing.get("fabricFrameTimeDenominator")
        numerator = timing.get("fabricFrameTimeNumerator")
        if not denominator or numerator is None:
            return None
        sample_time = Fraction(int(numerator), int(denominator))
        if sample_time == last_time:
            return None
        data, _ = sensor.get_data(annotator)
        if data is None:
            return None
        pixels = np.ascontiguousarray(data.numpy())
        last_time = sample_time
        return pixels

    return read


def _joint_reader(sensor):
    def read():
        reading = sensor.get_data()
        if not reading["is_valid"]:
            return None
        return {
            "names": list(reading["dof_names"]),
            "positions": reading["positions"],
            "velocities": reading["velocities"],
            "efforts": reading["efforts"],
        }

    return read


def _imu_reader(sensor):
    # An invalid get_data() reading retains the previous values and physics step.
    last_step = 0

    def read():
        nonlocal last_step
        reading = sensor.get_data()
        step = reading["physics_step"]
        if step == 0 or step == last_step:
            return None
        data = {
            "lin_acc": reading["linear_acceleration"],
            "ang_vel": reading["angular_velocity"],
            "orientation": reading["orientation"],
        }
        last_step = step
        return data

    return read


def _resolve_lidar_path(stage, path):
    """Return the path of the first OmniLidar at or below path."""
    from pxr import Usd

    root = stage.GetPrimAtPath(path)
    if root.IsValid():
        for prim in Usd.PrimRange(root):
            if prim.GetTypeName() == "OmniLidar":
                return str(prim.GetPath())
    raise ValueError(f"No OmniLidar prim found at or below {path}")


def _lidar_reader(sensor, kind):
    import numpy as np
    from isaacsim.sensors.experimental.rtx import parse_generic_model_output_data

    last_timestamp_ns = None

    def read():
        nonlocal last_timestamp_ns
        data, _info = sensor.get_data("generic-model-output")
        if data is None:
            return None
        gmo = parse_generic_model_output_data(data)
        if gmo.timestampNs == last_timestamp_ns:
            return None
        if kind == "lidar_2d":
            azimuth = np.deg2rad(gmo.x, dtype=np.float32)
            sample = {"ranges": np.array(gmo.z, dtype=np.float32), "angles": azimuth}
        else:
            points = np.column_stack((gmo.x, gmo.y, gmo.z)).astype(np.float32, copy=False)
            # RTX can flag a zero-range row as valid even with invalid-point dropping enabled.
            sample = points[points.any(axis=1)]
        last_timestamp_ns = gmo.timestampNs
        return sample

    return read
