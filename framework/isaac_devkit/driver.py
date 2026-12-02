"""IsaacDriver base class -- lifecycle-only pattern (ADR-0009).

Subclass contract:

    from isaac_devkit.driver import IsaacDriver

    class MyDriver(IsaacDriver):
        USD = "/path/in/container/to/robot.usda"  # absolute, e.g. under the sim_asset mount

        def setup(self, stage):
            self.stage = stage

        def main(self):
            while not self._should_quit and self._app.is_running():
                # per-tick work
                self._app.update()

        def shutdown(self):
            # close files and release application resources
            pass

    if __name__ == "__main__":
        MyDriver().run()

The base class starts Kit with ``isaacsim.SimulationApp``, installs signal
handlers, opens the stage, applies scene defaults, starts the timeline,
and closes the app. The subclass owns the main loop (ADR-0009).

Launch configuration and path resolution can be tested on the host.
Kit imports are local to the methods that use them.
"""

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


# ---------------------------------------------------------------------------
# Pure-Python helpers (host-runnable, no Isaac Sim dependency).
# ---------------------------------------------------------------------------


def load_io_plugin(spec: str):
    """Resolve an ``ISAAC_IO_PLUGIN`` value (``module:function``) to a callable.

    Raises ``RuntimeError`` with a message naming the variable on a bad
    format, an unimportable module, or a missing / non-callable function.
    """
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
    """Translate the ``ISAAC_LIVESTREAM`` env value into SimulationApp kwargs.

    Values follow the docker stage convention introduced in
    `ycpss91255-lab/isaac#28`:

    - unset / empty / ``"0"`` -> headless, no streaming. Used by the
      ``headless`` Docker stage where Kit boots without a window or
      WebRTC publisher.
    - ``"1"`` -> native streaming. Kit's legacy streaming protocol.
    - ``"2"`` -> WebRTC streaming with raytraced lighting.

    Raising on unknown values rather than silently defaulting catches
    typos in compose / .env files at boot time instead of producing a
    confused-looking idle container.
    """
    if env_value is None or env_value == "" or env_value == "0":
        return {"headless": True}
    if env_value == "1":
        return {"headless": False, "livestream": 1}
    if env_value == "2":
        return {
            "headless": False,
            "livestream": 2,
            "renderer": "RaytracedLighting",
        }
    raise ValueError(
        f"unsupported ISAAC_LIVESTREAM value {env_value!r}; "
        "expected one of '', '0', '1', '2'"
    )


def _host_setting(name: str) -> Optional[str]:
    """Read a launch setting from the caller, then from the host handoff."""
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
    """Resolve SimulationApp's hide_ui from the caller or the host handoff.

    Raises:
        ValueError: If the selected stream picture is unknown.
    """
    value = _host_setting("ISAAC_STREAM_UI")
    if value in (None, "", "scene"):
        return True
    if value == "ui":
        return False
    raise ValueError(f"invalid ISAAC_STREAM_UI {value!r} (expected scene, ui)")


def _validate_physics_engine(engine: str) -> str:
    if engine not in ("physx", "newton"):
        raise ValueError(
            f"invalid ISAAC_PHYSICS_ENGINE {engine!r} (expected physx, newton)"
        )
    return engine


def resolve_physics_engine() -> str:
    """Resolve the configured physics engine, defaulting to PhysX."""
    engine = _host_setting("ISAAC_PHYSICS_ENGINE") or "physx"
    return _validate_physics_engine(engine)


def physics_engine_kit_args(engine: str) -> list[str]:
    """Build the Kit arguments that select the engine at startup."""
    _validate_physics_engine(engine)
    args = [f"--/exts/isaacsim.core.simulation_manager/default_engine={engine}"]
    if engine == "newton":
        args.extend(["--enable", "isaacsim.physics.newton"])
    return args


def verify_active_physics_engine(configured: str, active: str) -> None:
    """Raise RuntimeError if Kit started with a different physics engine."""
    if active != configured:
        raise RuntimeError(
            f"Configured physics engine {configured!r}, but Kit started {active!r}"
        )


def parse_livestream_simulation_app(
    env_value: Optional[str], *, extra_args: Optional[list[str]] = None,
) -> tuple[Dict[str, Any], Optional[str]]:
    """Return the headless launch config and optional streaming Kit experience.

    Modes 1 and 2 both select NVIDIA's bundled WebRTC experience,
    ``isaacsim.exp.full.streaming.kit``. Mode 1 formerly used native streaming.
    An endpoint in extra_args takes precedence over PUBLIC_IP and host.yaml.
    """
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
    """Resolve a streaming endpoint from PUBLIC_IP or the shared host.yaml resolver."""
    # Kit defines primaryStream/publicIp in
    # /isaac-sim/extscache/omni.kit.livestream.app-*/config/extension.toml:70,76.
    # An explicit ISAAC_KIT_EXTRA_ARGS endpoint under either name takes precedence.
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
    """Build ordered Kit ``--enable <ext>`` pairs for SimulationApp's extra_args."""
    args: list = []
    for ext in extensions or ():
        args += ["--enable", ext]
    return args


def resolve_repo_relative_usd(usd_path: str, *, module_file: str) -> Path:
    """Resolve the driver's USD path to an absolute ``Path``.

    Set ``USD`` to an absolute path inside the container, for example under
    the sim_asset mount. Relative paths resolve under ``<repo_root>/src``,
    so use one only when the asset exists there.
    """
    if not usd_path:
        raise ValueError(
            "Set the USD class attribute to an absolute path inside the container."
        )
    p = Path(usd_path)
    if p.is_absolute():
        return p
    # framework/isaac_devkit/driver.py -> parents[2] = repo root.
    repo_root = Path(module_file).resolve().parents[2]
    return repo_root / "src" / usd_path


# ---------------------------------------------------------------------------
# Lifecycle base class.
# ---------------------------------------------------------------------------


class IsaacDriver:
    """Lifecycle-only base class for Isaac Sim standalone drivers (ADR-0009).

    Class attributes:
        ``USD`` -- path inside the container to the USD that ``run()`` opens
        after Kit boots. Deprecated in favor of ``SCENE`` (ADR-0017
        section 9). Set this for drivers that open a USD directly.
        ``SCENE`` -- repo-relative path to a scene YAML (ADR-0017 A7
        contract surface). Used by scene-based drivers.

    Override surface:
        ``setup(stage)`` -- post-stage-open initialization.
        ``main()``        -- the loop. Default: ``app.update()`` until
                             ``_should_quit`` flips or Kit reports
                             ``is_running()`` is False.
        ``shutdown()``    -- pre-close cleanup.

    Internals (subclass should not override):
        ``_on_signal``, ``_open_stage``, ``_ensure_scene_defaults``,
        ``_play_timeline`` -- pieces of the ``run()`` recipe.
    """

    USD: str = ""
    SCENE: str = ""

    # External plugins can specify additional Kit extensions via ISAAC_KIT_EXTRA_ARGS.
    BOOT_EXTENSIONS: tuple = ("isaacsim.core.nodes",)

    def __init__(self) -> None:
        self._should_quit: bool = False
        self._app: Any = None

    # -- Entry point ---------------------------------------------------------

    def run(self) -> None:
        """Walk the lifecycle: init Kit, open stage, set up, loop, shut down.

        Construct SimulationApp before importing stage APIs. Kit installs
        signal handlers during startup, so register ours after construction.
        """
        livestream = os.environ.get("ISAAC_LIVESTREAM")
        user_args = os.environ.get("ISAAC_KIT_EXTRA_ARGS", "").split()
        engine = resolve_physics_engine()
        config, experience = parse_livestream_simulation_app(
            livestream,
            extra_args=(
                boot_extension_kit_args(self.BOOT_EXTENSIONS)
                + physics_engine_kit_args(engine)
                + user_args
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
            # Kit installs its own handlers during startup.
            signal.signal(signal.SIGINT, self._on_signal)
            signal.signal(signal.SIGTERM, self._on_signal)
            stage = self._open_stage()
            self._ensure_scene_defaults(stage)
            self._run_io_plugin(stage)
            self._play_timeline()
            self.setup(stage)
            self.main()
            self.shutdown()
        finally:
            # SimulationApp.close(exit_code=...) preserves the status and can
            # terminate the process, so print and flush the traceback first.
            failed = sys.exc_info()[0] is not None
            if failed:
                traceback.print_exc()
            sys.stdout.flush()
            sys.stderr.flush()
            self._app.close(exit_code=1 if failed else 0)

    # -- Subclass hooks ------------------------------------------------------

    def setup(self, stage: Any) -> None:
        """Post-stage-open hook. Default is a no-op."""

    def main(self) -> None:
        """Main loop. Default ticks until ``_should_quit`` or Kit stops."""
        while not self._should_quit and self._app.is_running():
            self._app.update()

    def shutdown(self) -> None:
        """Pre-close cleanup hook. Default is a no-op."""

    # -- Internals -----------------------------------------------------------

    def _on_signal(self, signum: int, _frame: Any) -> None:
        print(
            f"[isaac_driver] signal {signum} received; requesting shutdown",
            flush=True,
        )
        self._should_quit = True

    def _open_stage(self) -> Any:
        """Open the USD stage and wait for its sublayers to load."""
        import omni.usd
        from isaacsim.core.experimental.utils.stage import is_stage_loading, open_stage

        abs_path = resolve_repo_relative_usd(self.USD, module_file=__file__)
        open_error = (
            f"open_stage failed for {abs_path}; check the path "
            "is reachable from inside the container"
        )
        try:
            opened, stage = open_stage(str(abs_path))
        except ValueError as exc:
            raise RuntimeError(open_error) from exc
        if not opened or stage is None:
            raise RuntimeError(open_error)

        # open_stage doesn't wait, and is_stage_loading only counts pending files.
        ctx = omni.usd.get_context()
        update_limit = 600
        for updates in range(update_limit + 1):
            loading = is_stage_loading()
            if not loading and ctx.get_stage_state() == omni.usd.StageState.OPENED:
                return stage
            if updates == update_limit:
                break
            self._app.update()
        reason = "still loading" if loading else "never reached OPENED"
        raise RuntimeError(f"stage at {abs_path} {reason} after {update_limit} updates")

    def _run_io_plugin(self, stage: Any) -> None:
        """Call the ``ISAAC_IO_PLUGIN`` hook once, before the timeline plays.

        No-op when the variable is unset or empty (isaac#423). Format,
        import and lookup errors raise here, i.e. at startup.
        """
        spec = os.environ.get("ISAAC_IO_PLUGIN", "")
        if not spec:
            return
        plugin = load_io_plugin(spec)
        default_prim = stage.GetDefaultPrim()
        robot_prim = str(default_prim.GetPath()) if default_prim else "/World"
        config = {
            "usd_path": str(
                resolve_repo_relative_usd(self.USD, module_file=__file__)
            ),
            "robot_prim": robot_prim,
        }
        plugin(stage, robot_prim, config)

    def _ensure_scene_defaults(self, stage: Any) -> None:
        """Add a SunLight if the scene does not already bring a light.

        ADR-0009 calls for a SunLight + GroundPlane default. GroundPlane
        creation through ``omni.kit.commands.CreateGroundPlane`` is
        Kit-version-sensitive and deferred to a follow-up; SunLight via
        ``UsdLux.DistantLight`` is stable across 5.x and is enough to
        keep viewport-less debug renders readable.

        ADR-0018: ``scene.build_scene`` now spawns a distant light at
        ``/World/light`` via the ``sim_utils`` adapter. This default is
        opt-out so the scene never ends up with two SunLights -- if a
        light already exists at ``/World/light`` or ``/World/SunLight``,
        skip. (The example driver consolidation is #154.)
        """
        from pxr import UsdLux

        for existing in ("/World/light", "/World/SunLight"):
            if stage.GetPrimAtPath(existing).IsValid():
                return
        UsdLux.DistantLight.Define(stage, "/World/SunLight")

    def _play_timeline(self) -> None:
        """Enable warm start, start playback at 60 Hz, and warm up ten steps (#447)."""
        import carb.settings
        import omni.timeline
        from isaacsim.core.experimental.utils.app import play, update_app

        # A physics backend can replace the package-level SimulationManager.
        # /isaac-sim/exts/isaacsim.core.simulation_manager/isaacsim/core/simulation_manager/impl/simulation_manager.py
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
        # 1e10 seconds is effectively infinite for any drive scenario.
        timeline.set_end_time(1e10)
        # /isaac-sim/exts/isaacsim.core.experimental.utils/isaacsim/core/experimental/utils/impl/app.py
        play()
        update_app(steps=10)
