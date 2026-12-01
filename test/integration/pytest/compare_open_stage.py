"""Manual #588 experiment. Run with /isaac-sim/python.sh compare_open_stage.py.

Both runs open the same local USD in one headless Kit session. Update counts
are cumulative within each run, starting after the empty stage has settled.
"""

import json
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from _kit_boot import time_kit_boot
from _open_stage_sublayers_runner import snapshot, write_sublayer_chain


def old_open_stage(ctx, abs_path, update, report):
    """From origin/main:framework/isaac_devkit/driver.py at c9e81a9a.

    The caller supplies the absolute path and the counted SimulationApp.update.
    The two samples bracket the original StageState wait.
    """
    import omni.usd

    if not ctx.open_stage(str(abs_path)):
        raise RuntimeError(
            f"open_stage returned False for {abs_path}; check the path "
            "is reachable from inside the container"
        )
    report["open_return"] = snapshot(ctx, update.call_count)
    for _ in range(600):
        if ctx.get_stage_state() == omni.usd.StageState.OPENED:
            break
        update()
    else:
        raise RuntimeError(f"stage at {abs_path} never reached OPENED")
    return ctx.get_stage()


def official_open_stage(ctx, abs_path, update, report):
    """PR #633's loading-only wait, for comparison with the old driver."""
    from isaacsim.core.experimental.utils.stage import is_stage_loading, open_stage

    opened, stage = open_stage(str(abs_path))
    report["open_return"] = snapshot(ctx, update.call_count)
    if not opened or stage is None:
        raise RuntimeError(f"open_stage failed for {abs_path}")
    updates = 0
    while is_stage_loading():
        if updates == 600:
            raise RuntimeError(f"stage at {abs_path} still loading after 600 updates")
        update()
        updates += 1
    return stage


def compare(app, root):
    import omni.usd

    ctx = omni.usd.get_context()
    results = {}
    for method in (old_open_stage, official_open_stage):
        assert ctx.new_stage(), "could not reset the USD context"
        for _ in range(600):
            if (ctx.get_stage_state() == omni.usd.StageState.OPENED
                    and ctx.get_stage_loading_status()[2] == 0):
                break
            app.update()
        else:
            raise RuntimeError("empty stage did not settle")

        report = {}
        with patch.object(app, "update", wraps=app.update) as update:
            method(ctx, root, update, report)
            report["wait_return"] = snapshot(ctx, update.call_count)
        results[method.__name__] = report
    return results


if __name__ == "__main__":
    with time_kit_boot() as SimulationApp:
        app = SimulationApp({"headless": True})
    try:
        with TemporaryDirectory() as tmp:
            results = compare(app, write_sublayer_chain(Path(tmp)))
        print(json.dumps(results), flush=True)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()
