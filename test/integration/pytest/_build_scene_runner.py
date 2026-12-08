"""Kit-side runner: spawn a Jetbot + cube scene via the framework build_scene
adapter (#152, ADR-0018 decisions 1 + 3).

Not a pytest test (leading underscore so pytest skips collection). Boots a
headless ``SimulationApp``, builds an in-memory scene around the official
Jetbot (robot) and NVIDIA cube (``mobility: dynamic`` object) USDs passed
on the CLI (fetched by the pytest layer through ``test/test_assets.py``,
#325 -- no repo-bundled scaffold files), and calls
the framework ``isaac_devkit.scene.build_scene`` via Core Experimental,
then reports the spawned prims as marker lines. This is the dedicated GPU
coverage for the adapter.

Marker lines (the pytest layer asserts on these)::

    [ADAPTER MODEL_PATH] root=<root>         relative mode only
    [ADAPTER PRIM] path=<p> valid=<bool>     ground / light / robot root
    [ADAPTER OBJECT] path=<p> valid=<bool> rigidbody=<bool>
    [ADAPTER VARIANT] Physics=<selection> right_outer_finger_joint=<type>
    [ADAPTER CHASSIS] valid=<bool>           Jetbot articulation body
    [ADAPTER OK] ground=<bool> light=<bool> robot=<bool> objects=<N>
    [EXIT CLEAN]
    [RAISED] <type>: <msg>

CLI::

    /isaac-sim/python.sh _build_scene_runner.py --repo-root <repo> \\
        --robot-usd <absolute-jetbot-path> --object-usd <absolute-cube-path>

    /isaac-sim/python.sh _build_scene_runner.py --repo-root <repo> \\
        --model-path-root <root> --robot-rel <relative-jetbot-path> \\
        --object-rel <relative-cube-path>
"""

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

    # Relative model paths exercise the MODEL_PATH search. Absolute paths bypass it.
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

    # Disable livestreaming for the headless scene check.
    os.environ["ISAAC_LIVESTREAM"] = "0"

    from _kit_boot import time_kit_boot

    with time_kit_boot() as SimulationApp:
        app = SimulationApp({"headless": True})
    # Default to failure so any escape that skips both branches below still
    # exits non-zero (the pytest layer asserts returncode == 0).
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

        # The Jetbot USD has a defaultPrim (/jetbot), so the adapter's
        # USD reference brings in the referenced content and its
        # articulation body lands at /World/Robot/chassis (the Jetbot has no
        # base_link). Asserted strictly by the test.
        chassis = _valid("/World/Robot/chassis")
        print(f"[ADAPTER CHASSIS] valid={chassis}", flush=True)

        # The spawned orientation is what a quaternion-order mistake shows up
        # in: the scene dict says rpy [0,0,0], so every spawned prim must
        # carry an IDENTITY orient. Sending (w,x,y,z) into a spawner that
        # documents (x,y,z,w) writes (0,1,0,0) instead -- 180 degrees about X,
        # the whole scene upside-down. Structure assertions cannot see that;
        # this can.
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
        # Full traceback to stdout (the pytest layer captures stdout; stderr
        # gets truncated in the CompletedProcess repr) so a spawn failure
        # reports its exact frame.
        print("[TRACEBACK]\n" + traceback.format_exc(), flush=True)
        exit_code = 1
    finally:
        # Deterministic teardown (isaac#248 round 9). Do NOT fall through to
        # SimulationApp.close(): under Isaac Sim 6.0.1, in a cold/headless CI
        # container the Omniverse Hub connector cannot launch -- the base
        # image bakes HUB__CACHE__PATH=/var/cache/hub (root-owned, unwritable
        # by the container user) and HUB__ARGS__DETECT_ONLY=true, so the hub
        # child exits 1 ("Permission denied ... without writing file
        # /tmp/hub-<user>-<hash>.config.json") and carb.omniclient spins a
        # background reconnect task that keeps retrying. If that task is still
        # in flight when close() drains Kit, carb aborts the process with
        #   TaskGroup::~TaskGroup(): Assertion (empty()) failed:
        #   Destroying busy TaskGroup!  ->  SIGABRT, returncode 1
        # even though the adapter work already finished ([ADAPTER OK] /
        # [EXIT CLEAN]). Warm local runs miss the race because the retry loop
        # has backed off by shutdown; CI hits it deterministically. close()
        # already _exit(0)s on success anyway (Isaac's fast-shutdown path), so
        # an explicit os._exit reaches the same clean exit deterministically
        # while skipping the asserting carb teardown. This throwaway
        # subprocess holds nothing that needs graceful release -- the OS
        # reclaims the GPU context and threads on exit -- and asset access is
        # unaffected because the Isaac assets root resolves over HTTPS (S3),
        # not through Hub. Flush first so the pytest layer still parses every
        # marker line off stdout.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)


if __name__ == "__main__":
    _main()
