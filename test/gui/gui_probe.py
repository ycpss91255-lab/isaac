import json
from pathlib import Path
import sys
import time

CUBE_MENU = "Create/Shape/Cube"


def wait_for_gui(sample, advance, rebuild_menus, *, timeout=600, clock=time.monotonic):
    start = clock()
    state = (False, False, False)
    while clock() - start < timeout:
        state = sample()
        if all(state):
            return clock() - start
        if not state[0]:
            rebuild_menus()
        advance()
    raise TimeoutError(f"就緒逾時 after {timeout}s (Cube menu, Stage, Viewport)={state}")


def exercise_desktop(app, ready, result, menu, started):
    import omni.kit.app
    import omni.usd
    from omni.kit.async_engine import run_coroutine

    manager = omni.kit.app.get_app().get_extension_manager()
    for extension in ("omni.kit.ui_test", "isaacsim.test.utils"):
        manager.set_extension_enabled_immediate(extension, True)

    import omni.kit.menu.utils as kit_menus
    import omni.kit.ui_test as ui_test
    from isaacsim.core.simulation_manager import SimulationManager
    from isaacsim.test.utils import menu_utils
    from pxr import UsdGeom

    context = omni.usd.get_context()

    def sample():
        return (
            CUBE_MENU in menu_utils.list_menu_paths(max_depth=3),
            ui_test.find("Stage") is not None and context.get_stage() is not None,
            ui_test.find("Viewport") is not None,
        )

    def advance():
        for _ in range(10):
            app.update()

    wait_for_gui(sample, advance, kit_menus.rebuild_menus)
    elapsed = round(time.monotonic() - started, 2)
    ready.write_text(json.dumps(elapsed))
    print(f"GUI ready in {elapsed}s; triggering {menu}", flush=True)
    stage = context.get_stage()
    before = [str(prim.GetPath()) for prim in stage.Traverse()]
    action = run_coroutine(menu_utils.trigger_menu_item(menu))
    while not action.done():
        app.update()
    action.result()
    deadline = time.monotonic() + 30
    while True:
        after = [str(prim.GetPath()) for prim in stage.Traverse() if prim.IsA(UsdGeom.Cube)]
        if set(after).difference(before) or time.monotonic() >= deadline:
            break
        app.update()
    result.write_text(json.dumps({
        "prim_paths_before": before,
        "cube_paths_after": after,
        "physics_engine": SimulationManager.get_active_physics_engine(),
    }))


def main():
    from isaacsim import SimulationApp

    from isaac_devkit.config import load_config, parse_config_arg
    from isaac_devkit.driver import physics_engine_kit_args

    settings = load_config()
    _, (ready, result, menu) = parse_config_arg(sys.argv[1:])
    del sys.argv[1:]
    started = time.monotonic()
    app = SimulationApp(
        {"headless": True, "hide_ui": False,
         "extra_args": physics_engine_kit_args(settings.physics_engine) + settings.kit_extra_args},
        experience="/isaac-sim/apps/isaacsim.exp.full.kit",
    )
    try:
        exercise_desktop(app, Path(ready), Path(result), menu, started)
    except Exception as exc:
        Path(result).write_text(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
    finally:
        app.close()


if __name__ == "__main__":
    main()
