from __future__ import annotations

import importlib
import os
import re
import signal
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

from isaac_devkit.scene import _is_remote_uri


def load_io_plugin(spec: str):
    parts = spec.split(":")
    if len(parts) != 2 or not all(p and p == p.strip() and " " not in p
                                  for p in parts):
        raise RuntimeError(
            f"ISAAC_IO_PLUGIN={spec!r} is malformed; expected "
            "module:function (e.g. my_pkg.io:setup_io)"
        )
    module_name, func_name = parts
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise RuntimeError(
            f"ISAAC_IO_PLUGIN: module {module_name!r} import failed: {exc}"
        ) from exc
    func = getattr(module, func_name, None)
    if not callable(func):
        raise RuntimeError(
            f"ISAAC_IO_PLUGIN: callable {func_name!r} not found in module "
            f"{module_name!r}"
        )
    return func


def parse_livestream_env(env_value: Optional[str]) -> Dict[str, Any]:
    config, experience = parse_livestream_simulation_app(env_value)
    if experience is not None:
        config["extra_args"].extend(["--enable", "omni.kit.livestream.app"])
    if env_value == "2":
        config["renderer"] = "RaytracedLighting"
    return config


def _host_setting(name: str) -> Optional[str]:
    if name in os.environ:
        return os.environ[name]
    path = (
        os.environ.get("ISAAC_PORTS_ENV_FILE") or "/etc/isaac/livestream-ports.env"
    )
    try:
        with open(path, encoding="utf-8") as settings:
            for line in settings:
                if line.startswith(f"{name}="):
                    return line.rstrip("\n").partition("=")[2]
    except FileNotFoundError:
        pass
    return None


def resolve_stream_hide_ui() -> bool:
    value = _host_setting("ISAAC_STREAM_UI")
    if value in (None, "", "scene"):
        return True
    if value == "ui":
        return False
    raise ValueError(f"invalid ISAAC_STREAM_UI {value!r} (expected scene, ui)")


def resolve_physics_engine() -> str:
    from isaac_devkit.config import load_config

    return load_config().physics_engine


def physics_engine_kit_args(engine: str) -> list[str]:
    from isaac_devkit.config import ENGINES

    if engine not in ENGINES:
        raise ValueError(f"invalid physics.engine {engine!r}, expected one of {', '.join(ENGINES)}")
    args = [f"--/exts/isaacsim.core.simulation_manager/default_engine={engine}"]
    if engine == "newton":
        args.extend(["--enable", "isaacsim.physics.newton"])
    return args


def verify_active_physics_engine(configured: str, active: str) -> None:
    if active != configured:
        raise RuntimeError(
            f"Configured physics engine {configured!r}, but Kit started {active!r}"
        )


def parse_livestream_simulation_app(
    env_value: Optional[str], *, extra_args: Optional[list[str]] = None,
) -> tuple[Dict[str, Any], Optional[str]]:
    if env_value not in (None, "", "0", "1", "2"):
        raise ValueError(
            f"unsupported ISAAC_LIVESTREAM value {env_value!r}; "
            "expected one of '', '0', '1', '2'"
        )
    config: Dict[str, Any] = {"headless": True}
    if env_value in ("1", "2"):
        config["hide_ui"] = resolve_stream_hide_ui()
        args = extra_args or []
        config["extra_args"] = args + livestream_public_endpoint_args(
            env_value, user_args=args
        )
        return config, "/isaac-sim/apps/isaacsim.exp.full.streaming.kit"
    if extra_args is not None:
        config["extra_args"] = extra_args
    return config, None


def livestream_public_endpoint_args(
    env_value: Optional[str], environ=None, host_yaml_file=None, user_args=()
) -> list[str]:
    endpoint = "--/exts/omni.kit.livestream.app/primaryStream/publicIp"
    legacy_endpoint = "--/app/livestream/publicEndpointAddress"
    if env_value not in ("1", "2") or any(
        arg.partition("=")[0] in (endpoint, legacy_endpoint) for arg in user_args
    ):
        return []

    env = os.environ if environ is None else environ
    public_ip = env.get("PUBLIC_IP")
    if not public_ip:
        path = Path(host_yaml_file or env.get("HOST_YAML_FILE") or "/etc/host.yaml")
        if not path.is_file():
            return []
        library = env.get("HOST_YAML_LIB") or "/usr/local/lib/host_yaml.sh"
        result = subprocess.run(
            ["bash", "-c", '. "$1" && resolve_public_ip "$2"', "bash", library, path],
            env=env,
            stdout=subprocess.PIPE,
            text=True,
        )
        if result.returncode:
            raise ValueError(
                f"Could not resolve public_ip from {path} (exit {result.returncode})"
            )
        public_ip = result.stdout.strip()
    elif not re.fullmatch(r"[A-Za-z0-9.-]+", public_ip):
        raise ValueError(f"Invalid PUBLIC_IP value {public_ip!r} (expected A-Za-z0-9.-)")
    return [f"{endpoint}={public_ip}"] if public_ip else []


def boot_extension_kit_args(extensions) -> list:
    args: list = []
    for ext in extensions or ():
        args += ["--enable", ext]
    return args


def resolve_repo_relative_usd(usd_path: str, *, module_file: str) -> Path:
    if not usd_path:
        raise ValueError(
            "Set the USD class attribute to an absolute path inside the container."
        )
    p = Path(usd_path)
    if p.is_absolute():
        return p
    repo_root = Path(module_file).resolve().parents[2]
    return repo_root / usd_path


def resolve_scene_usd(usd_path: str | Path, *, module_file: str | None = None) -> str:
    value = str(usd_path)
    if _is_remote_uri(value):
        return value
    if module_file is not None:
        return str(resolve_repo_relative_usd(value, module_file=module_file))
    return str(Path(usd_path).resolve())


def align_stage_time_codes(stage: Any) -> Optional[float]:
    from pxr import Usd, UsdPhysics

    rate = 60
    for prim in stage.Traverse():
        if prim.IsA(UsdPhysics.Scene):
            rate = prim.GetAttribute("physxScene:timeStepsPerSecond").Get() or 60
            break

    if stage.GetRootLayer().HasTimeCodesPerSecond():
        tps = stage.GetTimeCodesPerSecond()
        if tps != rate:
            print(
                f"[isaac_driver] Warning: timeCodesPerSecond={tps:g} differs from the "
                f"physics step rate of {rate:g} Hz, so timeline seconds may differ from physics seconds.",
                flush=True,
            )
        return None

    with Usd.EditContext(stage, stage.GetSessionLayer()):
        stage.SetTimeCodesPerSecond(rate)
    print(f"[isaac_driver] Set session layer timeCodesPerSecond={rate:g}", flush=True)
    return rate


def _warn_unselected_physics_variants(stage: Any) -> None:
    for prim in stage.Traverse():
        sets = prim.GetVariantSets()
        if not sets.HasVariantSet("Physics"):
            continue
        physics = sets.GetVariantSet("Physics")
        if not physics.GetVariantSelection():
            print(
                f"[isaac_driver] Warning: {prim.GetPath()} has no Physics variant "
                f"selected. Available variants: {', '.join(physics.GetVariantNames())}",
                flush=True,
            )


def _print_scene_summary(stage: Any, playing: bool) -> None:
    from pxr import UsdPhysics

    prim_count = 0
    articulation_count = 0
    for prim in stage.Traverse():
        prim_count += 1
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            articulation_count += 1

    default_prim = stage.GetDefaultPrim()
    default_path = default_prim.GetPath() if default_prim else "<none>"
    print(
        f"[isaac_driver] scene usd={stage.GetRootLayer().identifier} "
        f"defaultPrim={default_path} prims={prim_count} "
        f"articulations={articulation_count} playing={playing}",
        flush=True,
    )


class IsaacDriver:
    USD: str = ""
    ground: bool = False

    BOOT_EXTENSIONS: tuple = ("isaacsim.core.nodes",)

    def __init__(self) -> None:
        self._should_quit: bool = False
        self._app: Any = None

    def run(self) -> None:
        from isaac_devkit.config import launch_arguments, load_config

        with launch_arguments():
            self._run_with_settings(load_config())

    def _run_with_settings(self, settings) -> None:
        livestream = os.environ.get("ISAAC_LIVESTREAM")
        engine = settings.physics_engine
        config, experience = parse_livestream_simulation_app(
            livestream,
            extra_args=(
                boot_extension_kit_args(self.BOOT_EXTENSIONS)
                + physics_engine_kit_args(engine)
                + settings.kit_extra_args
            ),
        )

        from isaacsim import SimulationApp

        if experience is None:
            self._app = SimulationApp(config)
        else:
            self._app = SimulationApp(config, experience)

        try:
            from isaacsim.core.simulation_manager import SimulationManager

            verify_active_physics_engine(
                engine, SimulationManager.get_active_physics_engine()
            )
            signal.signal(signal.SIGINT, self._on_signal)
            signal.signal(signal.SIGTERM, self._on_signal)
            stage = self._open_stage()
            self._ensure_scene_defaults(stage)
            self._run_io_plugin(stage)
            self._align_timeline(stage)
            self._play_timeline()
            self.setup(stage)
            try:
                self.main()
            except BaseException:
                try:
                    self.shutdown()
                except BaseException:
                    traceback.print_exc(chain=False)
                raise
            self.shutdown()
        finally:
            failed = sys.exc_info()[0] is not None
            if failed:
                traceback.print_exc()
            sys.stdout.flush()
            sys.stderr.flush()
            self._app.close(exit_code=1 if failed else 0)

    def setup(self, stage: Any) -> None:
        pass

    def main(self) -> None:
        while not self._should_quit and self._app.is_running():
            self._app.update()

    def shutdown(self) -> None:
        pass

    def _on_signal(self, signum: int, _frame: Any) -> None:
        print(
            f"[isaac_driver] signal {signum} received; requesting shutdown",
            flush=True,
        )
        self._should_quit = True

    def _open_stage(self) -> Any:
        import omni.usd
        from isaacsim.core.experimental.utils.stage import is_stage_loading, open_stage

        usd_path = resolve_scene_usd(self.USD, module_file=__file__)
        open_error = (
            f"open_stage failed for {usd_path}; check the path "
            "is reachable from inside the container"
        )
        try:
            opened, stage = open_stage(usd_path)
        except ValueError as exc:
            raise RuntimeError(open_error) from exc
        if not opened or stage is None:
            raise RuntimeError(open_error)

        ctx = omni.usd.get_context()
        update_limit = 600
        for updates in range(update_limit + 1):
            loading = is_stage_loading()
            if not loading and ctx.get_stage_state() == omni.usd.StageState.OPENED:
                _warn_unselected_physics_variants(stage)
                return stage
            if updates == update_limit:
                break
            self._app.update()
        reason = "still loading" if loading else "never reached OPENED"
        raise RuntimeError(f"stage at {usd_path} {reason} after {update_limit} updates")

    def _run_io_plugin(self, stage: Any) -> None:
        spec = os.environ.get("ISAAC_IO_PLUGIN", "")
        if not spec:
            return
        plugin = load_io_plugin(spec)
        default_prim = stage.GetDefaultPrim()
        robot_prim = str(default_prim.GetPath()) if default_prim else "/World"
        config = {
            "usd_path": resolve_scene_usd(self.USD, module_file=__file__),
            "robot_prim": robot_prim,
        }
        plugin(stage, robot_prim, config)

    def _ensure_scene_defaults(self, stage: Any) -> None:
        from pxr import UsdLux

        if self.ground:
            from isaac_devkit.scene_ground import add_ground

            add_ground(stage)
        for existing in ("/World/light", "/World/SunLight"):
            if stage.GetPrimAtPath(existing).IsValid():
                return
        UsdLux.DistantLight.Define(stage, "/World/SunLight")

    def _align_timeline(self, stage: Any) -> None:
        rate = align_stage_time_codes(stage)
        if rate is not None:
            import omni.timeline

            omni.timeline.get_timeline_interface().set_time_codes_per_second(rate)

    def _play_timeline(self) -> None:
        import carb.settings
        import omni.timeline
        import omni.usd
        from isaacsim.core.experimental.utils.app import play, update_app

        package = "isaacsim.core.simulation_manager"
        for module_name in (f"{package}.impl.simulation_manager", package):
            try:
                module = importlib.import_module(module_name)
            except ImportError:
                continue
            manager = getattr(module, "SimulationManager", None)
            if hasattr(manager, "enable_default_callbacks"):
                manager.enable_default_callbacks(enable_warm_start=True)
                break
        else:
            print("[isaac_driver] Warning: warm-start callback unavailable", flush=True)

        settings = carb.settings.get_settings()
        settings.set("/app/runLoops/main/rateLimitEnabled", True)
        settings.set("/app/runLoops/main/rateLimitFrequency", 60)
        settings.set("/app/player/useFixedTimeStepping", True)

        timeline = omni.timeline.get_timeline_interface()
        timeline.set_looping(False)
        timeline.set_end_time(1e10)
        play()
        update_app(steps=10)
        _print_scene_summary(omni.usd.get_context().get_stage(), timeline.is_playing())
