"""Standalone-with-livestream smoke driver.

Boots SimulationApp with WebRTC livestream on, builds a tiny scene
(one cube + ground + light) programmatically, spins for ~30 seconds,
then exits cleanly.

Run from the checkout mounted in the stream container:

    just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py

Open the printed browser viewer URL while the scene is running.

A clean run prints "[smoke] DONE" and exits with code 0. SIGINT exits
early but still cleanly. The acceptance contract for issue
ycpss91255-lab/isaac#19 is: this script boots SimulationApp with
the WebRTC experience, the client can connect during the spin loop, and
python.sh exits 0.
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from isaac_devkit.driver import (
    parse_livestream_simulation_app,
    physics_engine_kit_args,
    resolve_physics_engine,
    verify_active_physics_engine,
)
from isaacsim import SimulationApp

SMOKE_DURATION_SEC = 30.0
TICK_LOG_EVERY = 60

SCRIPT_DIR = Path(__file__).resolve().parent
LOG_PATH = SCRIPT_DIR / "standalone_livestream_smoke.log"

engine = resolve_physics_engine()
config, experience = parse_livestream_simulation_app(
    "2", extra_args=physics_engine_kit_args(engine)
)
sim_app = SimulationApp(config, experience=experience)

# Imports below must come after SimulationApp() — they load Kit-side modules.
import omni.usd  # noqa: E402
from isaacsim.core.simulation_manager import SimulationManager  # noqa: E402
from pxr import Gf, UsdGeom, UsdLux  # noqa: E402

verify_active_physics_engine(engine, SimulationManager.get_active_physics_engine())

stop_requested = False


def _log(msg: str) -> None:
    print(msg, flush=True)
    try:
        with LOG_PATH.open("a") as f:
            f.write(msg + "\n")
    except OSError:
        pass


def _handle_sigint(_signum, _frame) -> None:
    global stop_requested
    stop_requested = True
    _log("[smoke] SIGINT — requesting clean exit")


signal.signal(signal.SIGINT, _handle_sigint)
signal.signal(signal.SIGTERM, _handle_sigint)


def _build_scene() -> None:
    ctx = omni.usd.get_context()
    ctx.new_stage()
    stage = ctx.get_stage()

    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)

    ground = UsdGeom.Cube.Define(stage, "/World/Ground")
    ground.CreateSizeAttr(1.0)
    UsdGeom.Xformable(ground).AddTranslateOp().Set(Gf.Vec3d(0.0, 0.0, -0.05))
    UsdGeom.Xformable(ground).AddScaleOp().Set(Gf.Vec3f(10.0, 10.0, 0.1))

    cube = UsdGeom.Cube.Define(stage, "/World/Cube")
    cube.CreateSizeAttr(1.0)
    UsdGeom.Xformable(cube).AddTranslateOp().Set(Gf.Vec3d(0.0, 0.0, 0.5))

    light = UsdLux.DistantLight.Define(stage, "/World/Light")
    light.CreateIntensityAttr(3000.0)

    _log("[smoke] scene built: /World/Cube + /World/Ground + /World/Light")


def main() -> int:
    try:
        LOG_PATH.unlink()
    except FileNotFoundError:
        pass

    _log(f"[smoke] SimulationApp booted (hide_ui={config['hide_ui']})")
    viewer_url = subprocess.check_output(
        [
            "bash", "-c", '. "$1" && resolve_viewer_url "$2"', "bash",
            os.environ.get("HOST_YAML_LIB") or "/usr/local/lib/host_yaml.sh",
            os.environ.get("HOST_YAML_FILE") or "/etc/host.yaml",
        ],
        text=True,
    ).strip()
    _log(f"[smoke] Browser viewer: {viewer_url}")

    _build_scene()

    _log(f"[smoke] entering spin loop ({SMOKE_DURATION_SEC:.0f}s budget)")
    start = time.monotonic()
    ticks = 0
    while sim_app.is_running():
        if stop_requested:
            _log("[smoke] stop requested — breaking loop")
            break
        elapsed = time.monotonic() - start
        if elapsed >= SMOKE_DURATION_SEC:
            _log(f"[smoke] reached {SMOKE_DURATION_SEC:.0f}s budget — exiting")
            break
        sim_app.update()
        ticks += 1
        if ticks % TICK_LOG_EVERY == 0:
            _log(f"[smoke] tick {ticks} @ {elapsed:.1f}s")

    elapsed = time.monotonic() - start
    _log(f"[smoke] DONE — {ticks} ticks in {elapsed:.1f}s")
    return 0


exit_code = main()
sim_app.close()
sys.exit(exit_code)
