"""Headless Kit runner for the stage completion and error contracts in #588."""

import json
import os
import sys
import time
import traceback
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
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


def snapshot(ctx, updates, payload_prim=None):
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
    sample = {
        "stage_state": str(state),
        "stage_loading_status": list(status),
        "sublayer_count": len(resolved),
        "resolved_sublayers": resolved,
        "unresolved_sublayers": unresolved,
        "app_updates": updates,
    }
    if payload_prim:
        sample["payload_prim"] = payload_prim
        sample["payload_composed"] = bool(stage and stage.GetPrimAtPath(payload_prim))
    return sample


def observe_driver_open(app, driver, report, payload_prim=None):
    import omni.usd
    from isaacsim.core.experimental.utils import stage as stage_utils

    ctx = omni.usd.get_context()
    official_open = stage_utils.open_stage
    is_loading = stage_utils.is_stage_loading
    report["loading_polls_true"] = 0

    def observed_open(*args, **kwargs):
        result = official_open(*args, **kwargs)
        report["official_return"] = snapshot(ctx, update.call_count, payload_prim)
        return result

    def observed_loading():
        loading = is_loading()
        if loading:
            report["loading_polls_true"] += 1
        return loading

    with (
        patch.object(app, "update", wraps=app.update) as update,
        patch.object(stage_utils, "open_stage", observed_open),
        patch.object(stage_utils, "is_stage_loading", observed_loading),
    ):
        try:
            stage = driver._open_stage()
            report["driver_return"] = snapshot(ctx, update.call_count, payload_prim)
        except Exception as exc:
            report["error"] = repr(exc)
            report["driver_error"] = snapshot(ctx, update.call_count, payload_prim)
            raise
        finally:
            if "official_return" in report:
                report["wait_updates"] = update.call_count - report["official_return"]["app_updates"]
            print(json.dumps(report), flush=True)
    return stage


@contextmanager
def delayed_payload_server(directory, requests):
    class DelayedHandler(SimpleHTTPRequestHandler):
        def send_head(self):
            # SimpleHTTPRequestHandler routes both HEAD and GET through send_head.
            requests.append(f"{self.command} {self.path}")
            time.sleep(1)
            return super().send_head()

    handler = partial(DelayedHandler, directory=str(directory))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/delayed.usda"
        finally:
            server.shutdown()
            thread.join()


def check_delayed_payload(app, driver, directory):
    """Check that the HTTP payload is composed when the driver returns."""
    import omni.usd

    served = directory / "http"
    served.mkdir()
    (served / "delayed.usda").write_text(
        '#usda 1.0\ndef Xform "Asset" {\n    def Xform "Child" {}\n}\n', encoding="utf-8",
    )
    requests = []
    with delayed_payload_server(served, requests) as url:
        # Write USDA directly so the driver issues the first payload request.
        root = directory / "payload_root.usda"
        root.write_text(
            f'#usda 1.0\ndef Xform "World" (\n    prepend payload = @{url}@</Asset>\n) {{}}\n',
            encoding="utf-8",
        )
        driver.USD = str(root)
        report = {"case": "delayed_payload", "payload_url": url, "http_requests": requests}
        stage = observe_driver_open(app, driver, report, payload_prim="/World/Child")
        final = report["driver_return"]
        assert stage == omni.usd.get_context().get_stage(), final
        assert final["stage_state"] == str(omni.usd.StageState.OPENED), final
        assert final["stage_loading_status"][2] == 0, final
        assert final["payload_composed"], final
        assert "GET /delayed.usda" in requests, report
    print("[HTTP PAYLOAD COMPOSED AT DRIVER RETURN]", flush=True)


def check_driver(app, directory):
    import omni.usd
    from isaac_devkit.driver import IsaacDriver

    ctx = omni.usd.get_context()
    driver = IsaacDriver()
    driver._app = app
    driver.USD = str(write_sublayer_chain(directory))
    report = {"case": "local_sublayers"}
    stage = observe_driver_open(app, driver, report)
    final = report["driver_return"]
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

    if os.environ.get("ISAAC_OPEN_STAGE_DELAYED_PAYLOAD") != "0":
        check_delayed_payload(app, driver, directory)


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
