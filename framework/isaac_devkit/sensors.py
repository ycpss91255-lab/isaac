"""Create prims on the USD stage by sensor category and return the sensor or mount path.

Backward compatibility: ``load_config``, ``get_category``,
``validate_camera`` are re-exported from ``sensor_prim`` so existing
callers (scene.py, example drivers, shim scripts) continue to work.

Schema rules:
  - ADR-0006 (camera): isaac_physics_test:src/doc/adr/0006-per-sensor-yaml-camera-config.md
  - ADR-0010 L3 (lidar/imu): isaac_physics_test:src/doc/adr/0010-isaac-dev-kit-*.md

Usage from a SimulationApp standalone driver:

    from isaac_devkit.sensors import load_config, setup_sensor
    cfg = load_config(yaml_path)
    setup_sensor(cfg, stage)

Host-side functions (load_config, get_category, validate_camera) work
without Isaac Sim.  setup_sensor() requires Isaac Sim -- every ``omni.*``
/ ``pxr`` / ``isaacsim.*`` import is function-local so the module stays
host-importable (ADR-0017 section 8 / PRD A1).
"""

from pathlib import Path
from weakref import WeakKeyDictionary

# -- Backward-compatible re-exports from sensor_prim (layer a) --
from isaac_devkit.sensor_prim import (  # noqa: F401
    fov_to_aperture as _fov_to_aperture,
    get_category,
    load_config,
    mm_to_camera_stage_units,
    role_to_helper_type as _role_to_helper_type,
    validate_camera,
)

_STEREOLABS_EXTENSION_NAME = "sl.sensor.camera"
_STEREOLABS_EXTRA_PATH = "/isaac-sim/extra_exts/zed"

# CameraSensor destroys its render product on collection. Keep it for the stage lifetime.
# https://github.com/isaac-sim/IsaacSim/blob/release/6.2/source/extensions/isaacsim.sensors.experimental.rtx/python/impl/_sensor_base.py
_camera_sensors = WeakKeyDictionary()


def setup_sensor(cfg, stage):
    """Create the sensor on the stage and return its prim or mount path."""
    category = get_category(cfg)
    if category == "camera":
        return _setup_camera_dispatch(cfg, stage)
    if category == "lidar":
        return _setup_lidar(cfg, stage)
    if category == "imu":
        return _setup_imu(cfg, stage)
    raise ValueError(f"unsupported sensor.category: {category}")


def setup_sensors(stage, scene):
    """Build every sensor a scene declares (A7 contract entry, greenfield).

    ADR-0017 section 5: resolves each scene ``sensors[]`` entry through
    the three-tier catalog (user catalog -> base default catalog ->
    NVIDIA Isaac builtin profiles), and places it on the named robot link. Contract error surface:
    a catalog miss raises ``isaac_devkit.exceptions.SensorNotFoundError``;
    a missing placement link raises
    ``isaac_devkit.exceptions.LinkNotFoundError``.

    v1 (isaac#130) lands the shape only; the camera resolution path
    arrives with isaac#131.

    Args:
        stage: The USD stage to build sensors into.
        scene: A loaded scene dict (``isaac_devkit.scene.load_scene``).

    Raises:
        NotImplementedError: Always, until isaac#131 wires the camera
            path.
    """
    raise NotImplementedError(
        "setup_sensors: catalog/placement resolution is not implemented "
        "yet (lands with isaac#131); use load_config + setup_sensor for "
        "the per-sensor YAML path in the meantime."
    )


# -- Isaac Sim dispatchers (require container) --


def _enable_extensions(*names):
    """Enable missing Kit extensions and raise if any fails to load."""
    from isaacsim.core.experimental.utils.app import enable_extension, is_extension_enabled

    for name in names:
        if not is_extension_enabled(name) and not enable_extension(name):
            raise RuntimeError(f"failed to enable Kit extension {name!r}")


def _setup_camera_dispatch(cfg, stage):
    """Delegate to the camera framework below (ADR-0006)."""
    return setup_camera(cfg, stage)


def _setup_lidar(cfg, stage):
    """Create an RTX LiDAR sensor and return its prim path."""
    from isaac_devkit.sensor_prim import set_xform_pose

    parent_path = cfg["mount"]["parent_prim"]
    if not stage.GetPrimAtPath(parent_path).IsValid():
        raise ValueError(f"parent_prim does not exist: {parent_path}")

    sensor = cfg["sensor"]
    ros = cfg.get("ros")

    # Determine mount name: use frame_id_prefix from ros if available,
    # fall back to a default for prim-only mode.
    frame_id_prefix = ros["frame_id_prefix"] if ros else "lidar"
    mount_path = f"{parent_path}/{frame_id_prefix}_mount"
    mount_prim = stage.DefinePrim(mount_path, "Xform")
    set_xform_pose(mount_prim, cfg["mount"]["pose"])

    _enable_extensions("isaacsim.sensors.rtx")

    import omni.kit.commands
    lidar_name = "lidar"
    lidar_path = f"{mount_path}/{lidar_name}"

    if sensor["profile"] == "custom":
        omni.kit.commands.execute(
            "IsaacSensorCreateRtxLidar",
            path=f"/{lidar_name}",
            parent=mount_path,
            config=sensor["config_path"],
        )
    else:
        omni.kit.commands.execute(
            "IsaacSensorCreateRtxLidar",
            path=f"/{lidar_name}",
            parent=mount_path,
            config=sensor["profile"],
        )

    return lidar_path


def _setup_imu(cfg, stage):
    """Create an IMU sensor and return its prim path.

    Validates that parent_prim has RigidBodyAPI (physical constraint).
    In Isaac Sim 6.2, the IMU samples on each physics step.
    """
    from pxr import UsdPhysics

    from isaac_devkit.sensor_prim import set_xform_pose

    parent_path = cfg["mount"]["parent_prim"]
    parent_prim = stage.GetPrimAtPath(parent_path)
    if not parent_prim.IsValid():
        raise ValueError(f"parent_prim does not exist: {parent_path}")

    if not parent_prim.HasAPI(UsdPhysics.RigidBodyAPI):
        raise ValueError(
            f"IMU requires parent_prim with RigidBodyAPI, but "
            f"'{parent_path}' does not have it. IMU must be mounted "
            f"on a rigid body (L2 kinematic or L3 dynamic)."
        )

    sensor = cfg["sensor"]
    ros = cfg.get("ros")

    frame_id_prefix = ros["frame_id_prefix"] if ros else "imu"
    mount_path = f"{parent_path}/{frame_id_prefix}_mount"
    mount_prim = stage.DefinePrim(mount_path, "Xform")
    set_xform_pose(mount_prim, cfg["mount"]["pose"])

    _enable_extensions("isaacsim.sensors.experimental.physics")

    from isaacsim.sensors.experimental.physics import IMU

    filter_cfg = sensor.get("filter", {})
    imu = IMU.create(
        f"{mount_path}/imu_sensor",
        linear_acceleration_filter_size=filter_cfg.get("linear_acceleration", 10),
        angular_velocity_filter_size=filter_cfg.get("angular_velocity", 10),
        orientation_filter_size=filter_cfg.get("orientation", 10),
    )

    return str(imu.paths[0])


# -- Camera framework (former camera_setup.py, ADR-0006) --


def setup_camera(cfg, stage):
    """Create the camera and return its mount prim path."""
    validate_camera(cfg, source=cfg.get("_source", "<cfg>"))

    sensor_type = cfg["sensor"]["type"]

    if sensor_type == "realsense":
        return _setup_realsense(cfg, stage)
    if sensor_type == "custom":
        return _setup_custom(cfg, stage)
    if sensor_type == "zed":
        return _setup_zed(cfg, stage)
    raise ValueError(f"unsupported sensor.type: {sensor_type}")


def _set_camera_resolution(stage, camera, width, height):
    from isaacsim.sensors.experimental.rtx import CameraSensor

    # CameraSensor expects (height, width) and adjusts the vertical aperture.
    # https://github.com/isaac-sim/IsaacSim/blob/release/6.2/source/extensions/isaacsim.sensors.experimental.rtx/python/impl/camera_sensor.py
    runtimes = _camera_sensors.setdefault(stage, {})
    runtimes[camera.paths[0]] = CameraSensor(camera, resolution=(height, width))


def _set_camera_clipping(camera, range_m, stage):
    from pxr import UsdGeom

    if range_m and len(range_m) == 2:
        meters_per_unit = UsdGeom.GetStageMetersPerUnit(stage)
        near, far = range_m
        camera.set_clipping_ranges(float(near) / meters_per_unit, float(far) / meters_per_unit)


def _setup_realsense(cfg, stage):
    """Create the RealSense D455 mount and reference the camera asset.

    Layout:
        <parent_prim>/RealSenseMount        Xform with mount.pose applied
                     +-- RSD455 (from referenced rsd455.usd)
                         +-- Camera_OmniVision_OV9782_Color
                         +-- Camera_Pseudo_Depth
                         +-- Camera_OmniVision_OV9782_Left   (optional)
                         +-- Camera_OmniVision_OV9782_Right  (optional)
    """
    from pxr import Usd, UsdGeom, UsdPhysics, UsdRender

    from isaac_devkit.sensor_prim import resolve_asset_url, set_xform_pose

    parent_path = cfg["mount"]["parent_prim"]
    if not stage.GetPrimAtPath(parent_path).IsValid():
        raise ValueError(f"parent_prim does not exist: {parent_path}")

    mount_name = "RealSenseMount"
    mount_path = f"{parent_path}/{mount_name}"
    _enable_extensions("isaacsim.sensors.experimental.rtx")
    from isaacsim.sensors.experimental.rtx import RtxCamera

    asset_url = resolve_asset_url(cfg["sensor"]["asset_suffix"])
    RtxCamera.create(mount_path, usd_path=asset_url, reset_xform_op_properties=False)
    mount_prim = stage.GetPrimAtPath(mount_path)
    set_xform_pose(mount_prim, cfg["mount"]["pose"])

    rsd455_root = f"{mount_path}/RSD455"
    cameras = {
        "color": "Camera_OmniVision_OV9782_Color",
        "depth": "Camera_Pseudo_Depth",
        "ir_left": "Camera_OmniVision_OV9782_Left",
        "ir_right": "Camera_OmniVision_OV9782_Right",
    }
    rsd_prim = stage.GetPrimAtPath(rsd455_root)
    if rsd_prim.IsValid():
        UsdGeom.Xformable(rsd_prim).SetResetXformStack(True)
        for p in Usd.PrimRange(rsd_prim):
            if p.HasAPI(UsdPhysics.RigidBodyAPI):
                UsdPhysics.RigidBodyAPI(p).CreateRigidBodyEnabledAttr().Set(False)

    # CameraSensor adopts the resolution of a render product supplied by the asset.
    asset_products = {}
    for prim in Usd.PrimRange(mount_prim):
        if prim.IsA(UsdRender.Product):
            product = UsdRender.Product(prim)
            targets = product.GetCameraRel().GetTargets()
            if len(targets) == 1:
                asset_products.setdefault(str(targets[0]), product)

    for stream, name in cameras.items():
        depth_range = cfg["sensor"].get("depth_range_m") if stream == "depth" else None
        if not cfg["streams"].get(stream) and not depth_range:
            continue
        path = f"{rsd455_root}/{name}"
        prim = stage.GetPrimAtPath(path)
        if not prim.IsValid():
            continue
        override = cfg.get("overrides", {}).get(stream, {}) if cfg["streams"].get(stream) else {}
        camera = RtxCamera(path, tick_rate=override.get("fps"), reset_xform_op_properties=False)
        if depth_range:
            _set_camera_clipping(camera.camera, depth_range, stage)
        if "width" in override and "height" in override:
            width, height = override["width"], override["height"]
            if path in asset_products:
                asset_products[path].GetResolutionAttr().Set((width, height))
            # Restore the asset's vertical aperture (USD tenths of a stage unit).
            aperture = UsdGeom.Camera(prim).GetVerticalApertureAttr().Get()
            _set_camera_resolution(stage, camera, width, height)
            camera.camera.set_apertures(vertical_apertures=aperture / 10.0)

    return mount_path


def _setup_custom(cfg, stage):
    """Create each configured Camera prim under the mount.

    Layout:
        <parent_prim>/<frame_id_prefix>_mount      Xform with mount.pose
                     +-- <sensors[0].name>          Camera with intrinsics
                     +-- <sensors[1].name>          Camera with intrinsics
                     +-- ...
    """
    from pxr import UsdGeom

    from isaac_devkit.sensor_prim import set_xform_pose

    parent_path = cfg["mount"]["parent_prim"]
    if not stage.GetPrimAtPath(parent_path).IsValid():
        raise ValueError(f"parent_prim does not exist: {parent_path}")

    sensors = cfg["sensors"]
    ros = cfg.get("ros")

    frame_id_prefix = ros["frame_id_prefix"] if ros else "custom"

    mount_path = f"{parent_path}/{frame_id_prefix}_mount"
    mount_prim = stage.DefinePrim(mount_path, "Xform")
    set_xform_pose(mount_prim, cfg["mount"]["pose"])

    _enable_extensions("isaacsim.sensors.experimental.rtx")
    from isaacsim.sensors.experimental.rtx import RtxCamera

    meters_per_unit = UsdGeom.GetStageMetersPerUnit(stage)
    focal_mm = 18.0
    for entry in sensors:
        camera_path = f"{mount_path}/{entry['name']}"
        camera = RtxCamera(camera_path, tick_rate=entry.get("fps"))
        _set_camera_resolution(stage, camera, *entry["resolution"])
        set_xform_pose(stage.GetPrimAtPath(camera_path), entry["pose"])
        camera.camera.set_focal_lengths(mm_to_camera_stage_units(focal_mm, meters_per_unit))
        camera.camera.set_apertures(
            horizontal_apertures=mm_to_camera_stage_units(
                _fov_to_aperture(focal_mm, float(entry["hfov"])), meters_per_unit
            ),
            vertical_apertures=mm_to_camera_stage_units(
                _fov_to_aperture(focal_mm, float(entry["vfov"])), meters_per_unit
            ),
        )
        _set_camera_clipping(camera.camera, entry.get("range_m"), stage)

    return mount_path


def _setup_zed(cfg, stage):
    """Stereolabs ZED X via the official Isaac Sim extension.

    The extension is third-party and not bundled with the
    ycpss91255-lab/isaac container.  See src/doc/zed_install.md.

    Raises NotImplementedError -- prim creation depends on the
    Stereolabs SDK API surface and is deferred until end-to-end verification.
    """
    parent_path = cfg["mount"]["parent_prim"]
    if not stage.GetPrimAtPath(parent_path).IsValid():
        raise ValueError(f"parent_prim does not exist: {parent_path}")

    import omni.kit.app
    ext_mgr = omni.kit.app.get_app().get_extension_manager()
    if Path(_STEREOLABS_EXTRA_PATH).exists():
        ext_mgr.add_path(_STEREOLABS_EXTRA_PATH)

    if not ext_mgr.set_extension_enabled_immediate(_STEREOLABS_EXTENSION_NAME, True):
        raise RuntimeError(
            f"zed dispatch needs the Stereolabs ZED Isaac Sim extension "
            f"('{_STEREOLABS_EXTENSION_NAME}') but it was not found or could "
            f"not be enabled.  Install per doc/zed_install.md and retry."
        )

    raise NotImplementedError(
        "zed dispatch: Stereolabs extension loaded successfully but the "
        "prim creation step is deferred until end-to-end verification can "
        "happen against a real install.  In the meantime use realsense (D455) "
        "or custom (ZED-M baseline)."
    )
