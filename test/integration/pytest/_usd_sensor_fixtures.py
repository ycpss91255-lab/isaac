"""Author temporary sensor USDs with pxr, using the minimal profiles from asset_converter#22."""

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdRender

RIG = "/World/Robot"
DEPTH_PRODUCT = RIG + "/Products/Depth"
RESOLUTION = (320, 240)


def camera(stage, path):
    cam = UsdGeom.Camera.Define(stage, path)
    cam.CreateFocalLengthAttr(18.0)
    cam.CreateHorizontalApertureAttr(24.0)
    cam.CreateVerticalApertureAttr(18.0)
    cam.CreateClippingRangeAttr(Gf.Vec2f(0.05, 100.0))
    return cam


def depth_product(stage, camera_path, resolution=RESOLUTION):
    product = UsdRender.Product.Define(stage, DEPTH_PRODUCT)
    product.GetPrim().SetMetadata("apiSchemas", Sdf.TokenListOp.CreateExplicit(
        ["OmniSensorDepthSensorSingleViewAPI"]
    ))
    product.CreateCameraRel().SetTargets([camera_path])
    product.CreateResolutionAttr(Gf.Vec2i(*resolution))
    variables = []
    for name in ("DistanceToImagePlaneSD", "DepthSensorDistance"):
        var = UsdRender.Var.Define(stage, f"{RIG}/Products/Vars/{name}")
        var.CreateSourceNameAttr(name)
        variables.append(var.GetPath())
    product.CreateOrderedVarsRel().SetTargets(variables)


def imu(stage, path):
    prim = stage.DefinePrim(path, "IsaacImuSensor")
    prim.CreateAttribute("enabled", Sdf.ValueTypeNames.Bool).Set(True)
    for name in ("angularVelocityFilterWidth", "linearAccelerationFilterWidth", "orientationFilterWidth"):
        prim.CreateAttribute(name, Sdf.ValueTypeNames.Int).Set(1)


def lidar(stage, path, elevations):
    prim = stage.DefinePrim(path, "OmniLidar")
    prim.SetMetadata("apiSchemas", Sdf.TokenListOp.CreateExplicit(["OmniSensorGenericLidarCoreAPI"]))
    types = Sdf.ValueTypeNames
    count = len(elevations)
    rate = 3600 if count == 1 else 18000
    for name, sdf_type, value in (
        ("scanType", types.Token, "ROTARY"),
        ("scanRateBaseHz", types.UInt, 10),
        ("reportRateBaseHz", types.UInt, rate),
        ("patternFiringRateHz", types.UInt, rate),
        ("numberOfEmitters", types.UInt, count),
        ("numberOfChannels", types.UInt, count),
        ("nearRangeM", types.Float, 0.1),
        ("farRangeM", types.Float, 30.0),
        ("accumulateOutputs", types.Bool, True),
        ("emitterState:s001:azimuthDeg", types.FloatArray, [0.0] * count),
        ("emitterState:s001:elevationDeg", types.FloatArray, elevations),
        ("emitterState:s001:channelId", types.UIntArray, list(range(1, count + 1))),
        ("emitterState:s001:fireTimeNs", types.UIntArray, [0] * count),
    ):
        prim.CreateAttribute("omni:sensor:Core:" + name, sdf_type).Set(value)
    prim.CreateAttribute("omni:sensor:tickRate", types.Float).Set(10.0)


def write_sensor_scene(path, *, cameras_only=False):
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/World").GetPrim())
    # Both optical axes point straight down at a lit floor two metres away.
    mount = UsdGeom.Xform.Define(stage, RIG + "/Mount")
    mount.AddTranslateOp().Set((0, 0, 2))
    camera(stage, RIG + "/Mount/color")
    depth = camera(stage, RIG + "/Mount/depth")
    depth_product(stage, depth.GetPath())

    if cameras_only:
        stage.GetRootLayer().Save()
        return

    scene = UsdPhysics.Scene.Define(stage, "/World/Physics")
    scene.CreateGravityMagnitudeAttr(9.81)
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    UsdLux.DistantLight.Define(stage, "/World/Sun").CreateIntensityAttr(3000.0)

    floor = UsdGeom.Cube.Define(stage, "/World/Floor")
    floor.CreateSizeAttr(1)
    floor.AddTranslateOp().Set((0, 0, -0.5))
    floor.AddScaleOp().Set((20, 20, 1))
    UsdPhysics.CollisionAPI.Apply(floor.GetPrim())
    body = UsdGeom.Cube.Define(stage, RIG + "/Body")
    body.CreateSizeAttr(0.4)
    body.AddTranslateOp().Set((-2, 0, 0.2))
    UsdPhysics.CollisionAPI.Apply(body.GetPrim())
    UsdPhysics.RigidBodyAPI.Apply(body.GetPrim())
    imu(stage, RIG + "/Body/Imu")

    # A wall at x=4 spans every authored lidar elevation.
    wall = UsdGeom.Cube.Define(stage, "/World/Wall")
    wall.CreateSizeAttr(1)
    wall.AddTranslateOp().Set((4.5, 0, 2))
    wall.AddScaleOp().Set((1, 10, 5))
    lidar(stage, RIG + "/Mount/Scan", [0])
    lidar(stage, RIG + "/Mount/Cloud", list(range(-15, 16, 2)))
    stage.GetRootLayer().Save()
