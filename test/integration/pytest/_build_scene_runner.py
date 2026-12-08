import argparse
import os
import sys
from pathlib import Path


def _main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--robot-usd")
    parser.add_argument("--object-usd")
    parser.add_argument("--model-path-root")
    parser.add_argument("--robot-rel")
    parser.add_argument("--object-rel")
    args = parser.parse_args()

    relative_args = (args.model_path_root, args.robot_rel, args.object_rel)
    if any(value is not None for value in relative_args):
        if not all(relative_args):
            parser.error("--model-path-root, --robot-rel and --object-rel are required together")
        if Path(args.robot_rel).is_absolute() or Path(args.object_rel).is_absolute():
            parser.error("--robot-rel and --object-rel must be relative paths")
        os.environ["MODEL_PATH"] = args.model_path_root
        robot_usd = args.robot_rel
        object_usd = args.object_rel
        print(f"[ADAPTER MODEL_PATH] root={args.model_path_root}", flush=True)
    else:
        if not args.robot_usd or not args.object_usd:
            parser.error("--robot-usd and --object-usd are required in absolute mode")
        robot_usd = str(Path(args.robot_usd).resolve())
        object_usd = str(Path(args.object_usd).resolve())

    repo_root = Path(args.repo_root).resolve()
    framework_dir = repo_root / "framework"
    if str(framework_dir) not in sys.path:
        sys.path.insert(0, str(framework_dir))

    os.environ["ISAAC_LIVESTREAM"] = "0"

    from _kit_boot import time_kit_boot

    with time_kit_boot() as SimulationApp:
        _app = SimulationApp({"headless": True})
    exit_code = 1
    try:
        import omni.usd
        from isaacsim.storage.native import get_assets_root_path
        from pxr import UsdPhysics

        from isaac_devkit.scene import build_scene

        grid = get_assets_root_path() + "/Isaac/Environments/Grid/default_environment.usd"
        scene = {
            "environment": {"ground_plane": True, "ground_overrides": {"usd_path": grid}},
            "robot": {
                "name": "jetbot",
                "model": robot_usd,
                "pose": {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]},
            },
            "objects": [
                {
                    "model": object_usd,
                    "pose": {"xyz": [1.0, 0.0, 0.5], "rpy": [0.0, 0.0, 0.0]},
                    "mobility": "dynamic",
                },
                {
                    "model": (
                        "/isaac-sim/exts/isaacsim.asset.transformer.rules/data/tests/"
                        "ur10e/Robotiq/2F-85/Robotiq_2F_85.usda"
                    ),
                    "pose": {"xyz": [2.0, 0.0, 0.5], "rpy": [0.0, 0.0, 0.0]},
                    "variant": {"Physics": "Physx_Loop"},
                },
            ],
        }

        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is None:
            ctx.new_stage()
            stage = ctx.get_stage()

        build_scene(scene, stage, repo_root)

        gripper = stage.GetPrimAtPath("/World/Objects/Robotiq_2F_85_1_0")
        selected = gripper.GetVariantSet("Physics").GetVariantSelection()
        finger_joint = gripper.GetChild("Joints").GetChild("right_outer_finger_joint")
        print(
            f"[ADAPTER VARIANT] Physics={selected} right_outer_finger_joint={finger_joint.GetTypeName()}",
            flush=True,
        )

        def _valid(path: str) -> bool:
            return bool(stage.GetPrimAtPath(path).IsValid())

        ground = _valid("/World/ground")
        light = _valid("/World/light")
        robot = _valid("/World/Robot")
        for path in ("/World/ground", "/World/light", "/World/Robot"):
            print(f"[ADAPTER PRIM] path={path} valid={_valid(path)}", flush=True)

        chassis = _valid("/World/Robot/chassis")
        print(f"[ADAPTER CHASSIS] valid={chassis}", flush=True)

        from pxr import UsdGeom

        for path in ("/World/Robot", "/World/light"):
            prim = stage.GetPrimAtPath(path)
            quat = None
            if prim.IsValid():
                for op in UsdGeom.Xformable(prim).GetOrderedXformOps():
                    if op.GetOpName().endswith("orient"):
                        q = op.Get()
                        img = q.GetImaginary()
                        quat = (q.GetReal(), img[0], img[1], img[2])
                        break
            print(f"[ADAPTER ORIENT] path={path} quat={quat}", flush=True)

        objects_root = stage.GetPrimAtPath("/World/Objects")
        obj_children = (
            list(objects_root.GetChildren()) if objects_root.IsValid() else []
        )
        for prim in obj_children:
            p = str(prim.GetPath())
            has_rb = bool(prim.HasAPI(UsdPhysics.RigidBodyAPI))
            print(
                f"[ADAPTER OBJECT] path={p} valid=True rigidbody={has_rb}",
                flush=True,
            )

        ground_collider = stage.GetPrimAtPath("/World/ground/GroundPlane/CollisionPlane")
        for prim in [ground_collider, *obj_children]:
            print(
                f"[ADAPTER COLLIDER] path={prim.GetPath()} schemas={','.join(prim.GetAppliedSchemas())}",
                flush=True,
            )

        print(
            f"[ADAPTER OK] ground={ground} light={light} robot={robot} "
            f"objects={len(obj_children)}",
            flush=True,
        )
        print("[EXIT CLEAN]", flush=True)
        exit_code = 0
    except Exception as exc:  # noqa: BLE001
        import traceback

        print(f"[RAISED] {type(exc).__name__}: {exc}", flush=True)
        print("[TRACEBACK]\n" + traceback.format_exc(), flush=True)
        exit_code = 1
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)


if __name__ == "__main__":
    _main()
