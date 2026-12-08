def _ground_frame(stage):
    from pxr import Gf, UsdGeom

    z_up = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
    up = Gf.Vec3d.ZAxis() if z_up else Gf.Vec3d.YAxis()
    robot = stage.GetDefaultPrim()
    pose = UsdGeom.XformCache().GetLocalToWorldTransform(robot) if robot else Gf.Matrix4d(1)
    origin = pose.ExtractTranslation()
    heading = pose.TransformDir(Gf.Vec3d.XAxis())
    forward = heading - up * Gf.Dot(heading, up)
    if forward.Normalize() < 1e-8:
        forward = Gf.Vec3d.XAxis()
    units = 1.0 / UsdGeom.GetStageMetersPerUnit(stage)
    frame = Gf.Matrix4d(1)
    frame.SetRow3(0, forward * units)
    frame.SetRow3(1, Gf.Cross(up, forward) * units)
    frame.SetRow3(2, up * units)
    frame.SetTranslateOnly(origin - up * Gf.Dot(origin, up))
    return frame


def add_ground(stage):
    from pxr import Usd, UsdGeom, UsdLux, UsdPhysics

    with Usd.EditContext(stage, stage.GetSessionLayer()):
        root_name = "/SceneGround"
        suffix = 0
        while stage.GetPrimAtPath(root_name):
            suffix += 1
            root_name = f"/SceneGround{suffix}"
        environment = UsdGeom.Xform.Define(stage, root_name)
        environment.AddTransformOp().Set(_ground_frame(stage))
        root = environment.GetPath()
        floor = UsdGeom.Mesh.Define(stage, root.AppendChild("Floor"))
        floor.CreatePointsAttr([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)])
        floor.CreateFaceVertexCountsAttr([4])
        floor.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
        floor.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        UsdPhysics.CollisionAPI.Apply(floor.GetPrim())

        for index, (x, y) in enumerate(((2, 0), (3, 1), (4, -1)), start=1):
            box = UsdGeom.Cube.Define(stage, root.AppendChild(f"Box{index}"))
            box.CreateSizeAttr(1)
            box.AddTranslateOp().Set((x, y, 0.5))
            UsdPhysics.CollisionAPI.Apply(box.GetPrim())

        prims = stage.Traverse(Usd.TraverseInstanceProxies())
        if not any(prim.HasAPI(UsdLux.LightAPI) for prim in prims):
            sun = UsdLux.DistantLight.Define(stage, root.AppendChild("Sun"))
            sun.CreateIntensityAttr(1500.0)
            sun.AddRotateYOp().Set(-45.0)
            dome = UsdLux.DomeLight.Define(stage, root.AppendChild("Dome"))
            dome.CreateIntensityAttr(400.0)
