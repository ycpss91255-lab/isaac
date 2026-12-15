from __future__ import annotations

import importlib
import os
import signal
import sys
import traceback
from pathlib import Path
from typing import Any, Optional

from isaac_devkit.scene import _is_remote_uri


def load_io_plugin(spec: str, *, source=None):
    from isaac_devkit.config import valid_io_plugin

    key = f"{source}: io.plugin" if source is not None else "io.plugin"
    expected = f"{key} received {spec!r}, expected module:function"
    if not spec or not valid_io_plugin(spec):
        raise RuntimeError(expected)
    module_name, func_name = spec.split(":")
    try:
        func = importlib.import_module(module_name)
    except ImportError as exc:
        raise RuntimeError(f"{expected} (module {module_name!r} import failed: {exc})") from exc
    for name in func_name.split("."):
        func = getattr(func, name, None)
        if func is None:
            break
    if not callable(func):
        raise RuntimeError(f"{expected} (callable {func_name!r} not found in module {module_name!r})")
    return func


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


def parse_livestream_simulation_app(settings, *, extra_args):
    from isaac_devkit.stream import stream_kit_args

    config = {"headless": True, "extra_args": extra_args}
    if os.environ.get("ISAAC_STAGE") == "stream":
        config["hide_ui"] = settings.stream_ui == "scene"
        config["extra_args"] = stream_kit_args(settings) + extra_args
        return config, "/isaac-sim/apps/isaacsim.exp.full.streaming.kit"
    return config, None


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
        engine = settings.physics_engine
        config, experience = parse_livestream_simulation_app(
            settings,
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
            self._run_io_plugin(stage, settings)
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

    def _run_io_plugin(self, stage: Any, settings) -> None:
        spec = settings.io_plugin
        if not spec:
            return
        plugin = load_io_plugin(spec, source=settings.io_source)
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
