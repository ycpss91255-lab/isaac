"""Experimental RTX and physics sensor readers for Python output callbacks.

臨時修補：待 IsaacSim#960 官方 API 提供逐影格／逐掃描的代表時間或步號。

Isaac imports are function-local (ADR-0017 section 8 / ADR-0023). Each reader
returns a timed Reading for OutputHub to normalize, or None when no new reading is ready.
"""

from isaac_devkit.output_hub import Reading

# 臨時修補：待 IsaacSim#960 官方 API
# https://github.com/isaac-sim/IsaacSim/issues/960
# 移除條件：支援的 Isaac Sim 版本提供逐影格／逐掃描的代表時間或步號。
# 移除步驟：相機與光達改讀官方值，刪除延遲常數與 _render_clock。
# 60 Hz moving-wall calibration: camera readouts lagged 1–3 steps and new
# lidar scans 4–6. The pooled medians below can err by ±1 step or more
# depending on the host and driver loop.
_CAMERA_LAG_STEPS = 2
_NEW_LIDAR_SCAN_LAG_STEPS = 5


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
        from isaac_devkit.sensor_dispatch import enable_rtx_extension

        enable_rtx_extension()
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


def _render_clock(lag_steps):
    """Estimate the rendered state at readout in the app.update() loop."""
    from isaacsim.core.simulation_manager import SimulationManager

    step = SimulationManager.get_num_physics_steps()
    lag = min(lag_steps, step)
    stamp = SimulationManager.get_simulation_time() - lag * SimulationManager.get_physics_dt()
    return max(0.0, stamp), step - lag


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
        stamp, step = _render_clock(_CAMERA_LAG_STEPS)
        last_time = sample_time
        return Reading(pixels, stamp, step, True)

    return read


def _joint_reader(sensor):
    def read():
        reading = sensor.get_data()
        if not reading["is_valid"]:
            return None
        data = {
            "names": list(reading["dof_names"]),
            "positions": reading["positions"],
            "velocities": reading["velocities"],
            "efforts": reading["efforts"],
        }
        return Reading(data, float(reading["time"]), int(reading["physics_step"]), False)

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
        return Reading(data, float(reading["time"]), int(step), False)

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


def _flat_scan_decoder(prim):
    """Build the fixed grid once from the resolved OmniLidar profile."""
    import numpy as np

    # 6.2 臨時修補，IsaacSim#957，官方等價 API 可用並通過同一組測試後移除。
    # https://github.com/isaac-sim/IsaacSim/issues/957
    # NVIDIA v6.2.0, OgnIsaacComputeRTXLidarFlatScan.cpp:144-169 (initialize):
    # rotary uses one turn at the firing rate; solid-state uses the emitter
    # span divided by the emitter count and shifts spans ending above 180°.
    def attribute(name):
        return prim.GetAttribute("omni:sensor:Core:" + name).Get()

    if attribute("scanType") == "SOLID_STATE":
        emitters = np.asarray(attribute("emitterState:s001:azimuthDeg"), dtype=np.float32)
        start, end = emitters.min(), emitters.max()
        span = end - start
        resolution = span / np.float32(emitters.size)
        if end > 180:
            start -= np.float32(180)
    else:
        start, span = np.float32(-180), np.float32(360)
        resolution = span * np.float32(attribute("scanRateBaseHz")) / np.float32(
            attribute("patternFiringRateHz")
        )
    if not np.isfinite(resolution) or not 0 < resolution <= span:
        raise ValueError(f"Invalid 2D lidar angular resolution at {prim.GetPath()}: {resolution}")

    # FlatScan.cpp:202,256 and FlatScan.ogn linearDepthData: truncate FoV/resolution to count
    # columns, ordered from the minimum azimuth in steps of horizontalResolution.
    count = int(span / resolution)
    angles = np.deg2rad(start + resolution * np.arange(count, dtype=np.float32))

    def decode(gmo):
        azimuth = np.asarray(gmo.x, dtype=np.float32)
        if not azimuth.size:
            return None  # FlatScan skips an empty GMO buffer.
        # FlatScan.cpp:259-281: prefill -1 m, truncate the float32 offset to
        # size_t, send overflowing indices to the final column, then write
        # distances in GMO input order (the final return in each column wins).
        indices = ((azimuth - start) / resolution).astype(np.intp)
        indices[(indices < 0) | (indices >= count)] = count - 1
        ranges = np.full(count, -1, dtype=np.float32)
        np.put(ranges, indices, gmo.z)
        return {"ranges": ranges, "angles": angles.copy()}

    return decode


def _lidar_reader(sensor, kind):
    import numpy as np
    from isaacsim.sensors.experimental.rtx import parse_generic_model_output_data

    flat_scan = _flat_scan_decoder(sensor.lidar.prims[0]) if kind == "lidar_2d" else None
    last_timestamp_ns = None

    def read():
        nonlocal last_timestamp_ns
        data, _info = sensor.get_data("generic-model-output")
        if data is None:
            return None
        gmo = parse_generic_model_output_data(data)
        if gmo.timestampNs == last_timestamp_ns:
            return None
        if flat_scan is not None:
            sample = flat_scan(gmo)
            if sample is None:
                return None
        else:
            points = np.column_stack((gmo.x, gmo.y, gmo.z)).astype(np.float32, copy=False)
            # RTX can flag a zero-range row as valid even with invalid-point dropping enabled.
            sample = points[points.any(axis=1)]
        stamp, step = _render_clock(_NEW_LIDAR_SCAN_LAG_STEPS)
        last_timestamp_ns = gmo.timestampNs
        return Reading(sample, stamp, step, True)

    return read
