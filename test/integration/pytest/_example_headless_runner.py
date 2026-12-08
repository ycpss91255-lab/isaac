"""Build an in-memory scene around the Jetbot USD supplied by the GPU test.

Report the chassis, joints, mounted camera prim and shutdown markers from Kit.
"""

import argparse
import ctypes
import os
import signal
import sys
from pathlib import Path

_ROBOT_PRIM = "/World/Robot"
_ROBOT_NAME = "jetbot"
# The Jetbot's articulation body; it has no ``base_link``.
_CHASSIS_PRIM = f"{_ROBOT_PRIM}/chassis"


def _build_scene_dict(robot_usd: str) -> dict:
    """In-memory scene: ground and the Jetbot."""
    from isaacsim.storage.native import get_assets_root_path

    grid = get_assets_root_path() + "/Isaac/Environments/Grid/default_environment.usd"
    return {
        "environment": {"ground_plane": True, "ground_overrides": {"usd_path": grid}},
        "robot": {
            "name": _ROBOT_NAME,
            "model": robot_usd,  # absolute path bypasses MODEL_PATH search
            "pose": {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]},
        },
    }


def _write_robot_with_camera(robot_usd, path):
    from pxr import Usd, UsdGeom
    from _usd_sensor_fixtures import camera

    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    robot = UsdGeom.Xform.Define(stage, "/jetbot").GetPrim()
    robot.GetReferences().AddReference(robot_usd)
    stage.SetDefaultPrim(robot)
    cam = camera(stage, "/jetbot/chassis/color")
    cam.AddTranslateOp().Set((0.1, 0, 0.1))
    stage.GetRootLayer().Save()


def _cuda_device_count() -> int:
    """Functional CUDA probe via the driver API (no torch dependency)."""
    cuda = ctypes.CDLL("libcuda.so.1")
    rc = cuda.cuInit(0)
    if rc != 0:
        raise RuntimeError(f"cuInit failed: rc={rc}")
    count = ctypes.c_int(0)
    rc = cuda.cuDeviceGetCount(ctypes.byref(count))
    if rc != 0:
        raise RuntimeError(f"cuDeviceGetCount failed: rc={rc}")
    return count.value


def _main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--robot-usd", required=True)
    parser.add_argument("--camera-robot-usd", required=True)
    args = parser.parse_args()

    os.environ["ISAAC_LIVESTREAM"] = "0"

    repo_root = Path(args.repo_root).resolve()
    framework_dir = repo_root / "framework"
    if str(framework_dir) not in sys.path:
        sys.path.insert(0, str(framework_dir))
    robot_usd = str(Path(args.robot_usd).resolve())

    try:
        from isaac_devkit.driver import (  # noqa: E402
            IsaacDriver,
            parse_livestream_env,
        )
        from isaac_devkit.usd_model import (  # noqa: E402
            _summarize_prim_records,
        )

        class _ExampleIntegrationDriver(IsaacDriver):
            """Build the Jetbot scene, then probe it in setup() / main()."""

            def __init__(self) -> None:
                super().__init__()
                self._robot_prim_path = _ROBOT_PRIM

            # -- Lifecycle (the SCENE shape the example driver walked) --

            def run(self) -> None:
                from _kit_boot import time_kit_boot

                kwargs = parse_livestream_env(
                    os.environ.get("ISAAC_LIVESTREAM")
                )
                with time_kit_boot() as SimulationApp:
                    self._app = SimulationApp(kwargs)
                signal.signal(signal.SIGINT, self._on_signal)
                signal.signal(signal.SIGTERM, self._on_signal)
                try:
                    import omni.usd
                    from isaac_devkit.scene import build_scene
                    from isaac_devkit.sensor_dispatch import classify_sensors

                    _write_robot_with_camera(robot_usd, args.camera_robot_usd)
                    scene = _build_scene_dict(args.camera_robot_usd)
                    stage = omni.usd.get_context().get_stage()

                    # The absolute robot.model path bypasses the MODEL_PATH search.
                    build_scene(scene, stage, repo_root)

                    for sensor in classify_sensors(stage):
                        if sensor.path == f"{_CHASSIS_PRIM}/color" and sensor.type == "camera":
                            print(f"[CAMERA PRIM] {sensor.path}", flush=True)
                    self._ensure_scene_defaults(stage)
                    self._play_timeline()
                    self.setup(stage)
                    self.main()
                    self.shutdown()
                except Exception as exc:  # noqa: BLE001
                    print(f"[RAISED] {type(exc).__name__}: {exc}", flush=True)
                    raise
                finally:
                    sys.stdout.flush()
                    sys.stderr.flush()
                    self._app.close()

            def setup(self, stage) -> None:
                import carb.settings

                log_path = carb.settings.get_settings().get("/log/file")
                print(f"[KIT LOG] path={log_path}", flush=True)
                print(f"[CUDA OK] devices={_cuda_device_count()}", flush=True)
                print("[BOOT OK]", flush=True)

                self._assert_l1(stage)

            # -- L1: model/structure assertions ----------------------

            def _assert_l1(self, stage) -> None:
                from pxr import Usd, UsdPhysics

                base_link_path = _CHASSIS_PRIM
                base_link = stage.GetPrimAtPath(base_link_path)
                valid = bool(base_link.IsValid())
                has_rb = bool(
                    valid and base_link.HasAPI(UsdPhysics.RigidBodyAPI)
                )
                print(
                    f"[L1 BASE_LINK OK] path={base_link_path} "
                    f"valid={valid} rigidbody={has_rb}",
                    flush=True,
                )

                # Fold the live committed-USD robot subtree into a
                # PrimSummary with the same pure summarizer the unit tests
                # exercise, then report the OBSERVED link/joint structure.
                # Report paths relative to the USD robot root.
                robot_root = stage.GetPrimAtPath(self._robot_prim_path)
                records = []
                for prim in Usd.PrimRange(robot_root):
                    path = str(prim.GetPath())
                    if path == self._robot_prim_path:
                        continue
                    records.append((path, prim.GetTypeName()))

                expected_root = f"/{_ROBOT_NAME}"
                prefix_len = len(self._robot_prim_path)
                rerooted = [
                    (expected_root + path[prefix_len:], type_name)
                    for path, type_name in records
                ]
                rerooted.insert(0, (expected_root, "Xform"))

                actual = _summarize_prim_records(rerooted, usd_path="")
                print(
                    f"[L1 COUNTS OK] links={len(actual.link_paths)} "
                    f"joints={actual.joint_count} root={actual.root_prim}",
                    flush=True,
                )

            def main(self) -> None:
                self._app.update()
                self._on_signal(signal.SIGINT, None)

            def shutdown(self) -> None:
                if self._should_quit:
                    print("[SIGINT SHUTDOWN OK]", flush=True)
                print("[EXIT CLEAN]", flush=True)

        _ExampleIntegrationDriver().run()
    except Exception as exc:  # noqa: BLE001
        print(f"[RAISED] {type(exc).__name__}: {exc}", flush=True)
        raise


if __name__ == "__main__":
    _main()
