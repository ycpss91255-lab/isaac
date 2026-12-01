"""Headless Kit runner for the stage completion and error contracts in #588."""

import json
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from _kit_boot import time_kit_boot


def write_sublayer_chain(directory):
    from pxr import Usd

    for name, child in (("sub2", None), ("sub1", "sub2"), ("root", "sub1")):
        stage = Usd.Stage.CreateNew(str(directory / f"{name}.usda"))
        stage.DefinePrim(f"/{name}", "Xform")
        layer = stage.GetRootLayer()
        if child:
            layer.subLayerPaths.append(f"{child}.usda")
        layer.Save()
    return directory / "root.usda"


def snapshot(ctx, updates):
    """Read the composed layer stack without opening any missing layer."""
    from pxr import Sdf

    state = ctx.get_stage_state()
    status = ctx.get_stage_loading_status()
    stage = ctx.get_stage()
    resolved = []
    unresolved = []

    def visit(parent):
        for path in parent.subLayerPaths:
            identifier = Sdf.ComputeAssetPathRelativeToLayer(parent, path)
            if identifier in stack:
                resolved.append(identifier)
                visit(stack[identifier])
            else:
                unresolved.append(identifier)

    if stage:
        stack = {layer.identifier: layer for layer in stage.GetLayerStack(False)}
        visit(stage.GetRootLayer())
    return {
        "stage_state": str(state),
        "stage_loading_status": list(status),
        "sublayer_count": len(resolved),
        "resolved_sublayers": resolved,
        "unresolved_sublayers": unresolved,
        "app_updates": updates,
    }


def check_driver(app, directory):
    import omni.usd
    from isaacsim.core.experimental.utils import stage as stage_utils
    from isaac_devkit.driver import IsaacDriver

    ctx = omni.usd.get_context()
    root = write_sublayer_chain(directory)
    driver = IsaacDriver()
    driver._app = app
    driver.USD = str(root)
    official_open = stage_utils.open_stage
    report = {}

    def observed_open(*args, **kwargs):
        result = official_open(*args, **kwargs)
        report["official_return"] = snapshot(ctx, update.call_count)
        return result

    with patch.object(app, "update", wraps=app.update) as update:
        with patch.object(stage_utils, "open_stage", observed_open):
            stage = driver._open_stage()
            final = snapshot(ctx, update.call_count)
    report["driver_return"] = final
    report["wait_updates"] = final["app_updates"] - report["official_return"]["app_updates"]
    print(json.dumps(report), flush=True)
    assert final["stage_state"] == str(omni.usd.StageState.OPENED), final
    assert final["stage_loading_status"][2] == 0, final
    assert final["unresolved_sublayers"] == [], final
    assert final["resolved_sublayers"] == [str(directory / f"sub{i}.usda") for i in (1, 2)], final
    assert stage == ctx.get_stage()
    for path in ("/root", "/sub1", "/sub2"):
        assert stage.GetPrimAtPath(path).IsValid(), path

    txt = directory / "unsupported.txt"
    txt.write_text("unsupported extension\n", encoding="utf-8")
    driver.USD = str(txt)
    try:
        driver._open_stage()
    except RuntimeError as exc:
        assert str(txt) in str(exc) and "check the path is reachable" in str(exc), str(exc)
        assert isinstance(exc.__cause__, ValueError), repr(exc.__cause__)
    else:
        raise AssertionError(f"_open_stage accepted {txt}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))
    with time_kit_boot() as SimulationApp:
        app = SimulationApp({"headless": True})
    try:
        with TemporaryDirectory() as tmp:
            check_driver(app, Path(tmp))
        print("[OPEN STAGE CHECKS PASSED]", flush=True)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()
