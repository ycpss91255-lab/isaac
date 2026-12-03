"""Measure headless Jetbot RGB output in Python mode (isaac#390)."""

import argparse
import math
import os
import sys
import time
from pathlib import Path

_PYTEST_DIR = Path(__file__).resolve().parents[1] / "pytest"
sys.path.insert(0, str(_PYTEST_DIR))

from _output_hub_runner import _build_stage, _CAMERA, _HEIGHT, _WIDTH  # noqa: E402

_WARMUP = 30
_STEPS = 300


def _warm_up_rgb(step, first_rgb_at, warmup_ticks, wait_sec, clock=time.monotonic):
    """Wait for a callback within wait_sec of the first native color render.

    Each step returns the monotonic time of that first render, or None while
    RTX is starting. first_rgb_at() returns the timestamp recorded by the
    callback. The enclosing Kit subprocess timeout bounds renderer startup.
    """
    if not math.isfinite(wait_sec) or wait_sec < 0:
        raise ValueError("RGB wait must be a finite, nonnegative number of seconds")
    ticks = 0
    first_tick = -1
    while True:
        rendered_at = step()
        received_at = first_rgb_at()
        if first_tick == -1 and received_at is not None:
            first_tick = ticks
        ticks += 1
        if rendered_at is None or ticks < warmup_ticks:
            continue
        deadline = rendered_at + wait_sec
        if received_at is not None and received_at <= deadline:
            return ticks, first_tick
        if clock() >= deadline:
            return ticks, -1


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--robot-usd", required=True)
    args = parser.parse_args()

    os.environ["ISAAC_LIVESTREAM"] = "0"
    os.environ["ISAAC_OUTPUT_MODE"] = "python"
    sys.path.insert(0, str(Path(args.repo_root).resolve() / "framework"))
    from isaac_devkit.output import CameraOutput, setup_output
    from isaacsim import SimulationApp

    app = SimulationApp({
        "headless": True,
        "extra_args": ["--enable", "isaacsim.core.nodes"],
    })
    import carb.eventdispatcher
    import omni.graph.core as og
    import omni.hydratexture
    import omni.replicator.core as rep
    import omni.timeline

    _build_stage(args.robot_usd)
    out = setup_output(cameras=[CameraOutput("rgb", _CAMERA, _WIDTH, _HEIGHT)])
    # Replicator reuses the CameraSensor's product for this camera/resolution.
    texture = rep.create.render_product(_CAMERA, (_WIDTH, _HEIGHT)).hydra_texture
    first_render_at = None
    first_rgb_at = None
    rgb_count = 0

    def on_drawable_changed(event):
        nonlocal first_render_at
        if first_render_at is None and texture.get_aov_info(
            event["result_handle"], "LdrColor"
        ):
            first_render_at = time.monotonic()

    def count_rgb(_frame):
        nonlocal first_rgb_at, rgb_count
        if rgb_count == 0:
            first_rgb_at = time.monotonic()
        rgb_count += 1

    subscription = carb.eventdispatcher.get_eventdispatcher().observe_event(
        observer_name="Jetbot RGB warm-up",
        event_name=omni.hydratexture.GLOBAL_EVENT_DRAWABLE_CHANGED,
        filter=texture.get_event_key(),
        on_event=on_drawable_changed,
    )
    out.register(count_rgb, kinds=["rgb"])
    start_time = time.monotonic()
    omni.timeline.get_timeline_interface().play()

    def step():
        app.update()
        out.step(time.monotonic())
        return first_render_at

    warmup_steps, first_rgb_tick = _warm_up_rgb(
        step, lambda: first_rgb_at, _WARMUP,
        float(os.environ.get("MODE_RGB_WAIT_SEC", "300")),
    )
    del subscription
    durations_ms = []
    for _ in range(_STEPS):
        start = time.perf_counter()
        step()
        durations_ms.append((time.perf_counter() - start) * 1000)

    mean_ms = sum(durations_ms) / _STEPS
    p95_ms = sorted(durations_ms)[math.ceil(0.95 * _STEPS) - 1]
    ros2_nodes = sum(
        node.get_type_name().startswith("isaacsim.ros2.bridge.")
        for graph in (og.get_all_graphs_and_subgraphs() or ())
        for node in graph.get_nodes()
    )
    print(f"[MODE RGB] count={rgb_count}", flush=True)
    print(f"[MODE RGB_FIRST] tick={first_rgb_tick}", flush=True)
    rgb_sec = first_rgb_at - start_time if first_rgb_at is not None else None
    print(f"[MODE STARTUP] render_sec={first_render_at - start_time:.6f} "
          f"rgb_sec={rgb_sec}", flush=True)
    print(f"[MODE ROS2_NODES] count={ros2_nodes}", flush=True)
    print(f"[MODE STEP] warmup={warmup_steps} steps={_STEPS} "
          f"mean_ms={mean_ms} p95_ms={p95_ms}", flush=True)
    print("[MODE EXIT CLEAN]", flush=True)
    app.close()


if __name__ == "__main__":
    try:
        _main()
    except Exception as exc:
        print(f"[MODE RAISED] {type(exc).__name__}: {exc}", flush=True)
        raise
