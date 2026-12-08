"""Exercise the official camera tests with late or permanently empty frames."""

import asyncio
import builtins
import runpy
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

pytestmark = pytest.mark.core
ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "test/fixtures/official-camera-6.2.0.1"
PATCH = ROOT / "script/ci/patches/camera-readiness.patch"


def prepare(source_dir, overlay):
    subprocess.run(
        ["bash", PATCH.with_name("prepare_camera_tests.sh"), source_dir, overlay, PATCH],
        check=True, capture_output=True, text=True,
    )


@pytest.mark.parametrize(
    "filename", ["test_camera_sensor_pointcloud.py", "test_camera_view_sensor.py"],
)
def test_prepare_rejects_changed_official_file(tmp_path, filename):
    source_dir = tmp_path / "upstream"
    shutil.copytree(SOURCE, source_dir)
    with (source_dir / filename).open("a", encoding="utf-8") as changed:
        changed.write("\n")
    overlay = tmp_path / "overlay"
    overlay.mkdir()
    with pytest.raises(subprocess.CalledProcessError) as error:
        prepare(source_dir, overlay)
    assert f"{filename}: FAILED" in error.value.stdout
    assert not list(overlay.iterdir())


@pytest.fixture
def source(tmp_path):
    overlay = tmp_path / "overlay"
    overlay.mkdir()
    prepare(SOURCE, overlay)
    return overlay


class RenderClock:
    """Advance only on Kit updates, and fail a runaway poll deterministically."""

    def __init__(self):
        self.frame = 0
        self.closed = []

    async def update(self):
        self.frame += 1
        assert self.frame < 100, "waiting for valid data exceeded the update budget"


def load_suite(source, filename, clock):
    """Run the actual test module with its simulation dependencies stubbed."""
    sim = MagicMock()
    sim.kit.test.AsyncTestCase = unittest.TestCase
    sim.kit.app.get_app.return_value.next_update_async = clock.update
    stage = sim.usd.get_context.return_value
    stage.get_stage_loading_status.return_value = (0, 0, 0)
    stage.close_stage.side_effect = lambda: clock.closed.append("stage")
    sim.create_new_stage_async = AsyncMock()
    original_import = builtins.__import__

    def import_dependency(name, *args, **kwargs):
        if name.split(".")[0] in {"isaacsim", "omni", "carb", "cv2", "warp"}:
            return sim
        return original_import(name, *args, **kwargs)

    with patch("builtins.__import__", import_dependency):
        module = runpy.run_path(str(source / filename))
    return sim, module


async def run_case(case, test_method):
    await case.setUp()
    try:
        await test_method()
    finally:
        await case.tearDown()


@pytest.mark.parametrize("ready", [True, False], ids=["late", "missing"])
def test_pointcloud_at_both_attachments(source, monkeypatch, ready):
    clock = RenderClock()
    sim, module = load_suite(source, "test_camera_sensor_pointcloud.py", clock)
    camera = sim.Camera.return_value
    camera.get_resolution.return_value = (4, 4)
    camera.destroy.side_effect = lambda: clock.closed.append("camera")
    attached = []
    for attach in (camera.add_distance_to_image_plane_to_frame, camera.add_pointcloud_to_frame):
        attach.side_effect = lambda: attached.append(clock.frame)
    points = np.zeros((16, 3))
    camera.get_pointcloud.side_effect = lambda **_: (
        points if ready and clock.frame - attached[-1] >= 7 else np.array([])
    )
    monkeypatch.setattr(np, "load", lambda _: points)

    case = module["TestCameraSensorPointcloud"]()
    run = run_case(case, case.test_pointcloud_data_resolution_4_4)
    if ready:
        asyncio.run(run)
        assert attached[1] - attached[0] == 7
    else:
        with pytest.raises(AssertionError, match="shape mismatch"):
            asyncio.run(run)
    assert clock.closed == ["camera", "stage"]


@pytest.mark.parametrize("ready", [True, False], ids=["late", "missing"])
def test_non_square_view_waits_for_both_channels(source, ready):
    clock = RenderClock()
    sim, module = load_suite(source, "test_camera_view_sensor.py", clock)
    view = sim.CameraView.return_value
    view.prims = range(4)
    view.get_aspect_ratios.return_value = 320 / 240
    view.destroy.side_effect = lambda: clock.closed.append("camera view")
    started = []
    sim.timeline.get_timeline_interface.return_value.play.side_effect = lambda: started.append(clock.frame)

    def data(channel):
        elapsed = clock.frame - started[0]
        if ready and elapsed >= {"rgb": 6, "depth": 8}[channel]:
            return np.empty((4, 240, 320, 3 if channel == "rgb" else 1)), {}
        return np.array([]), {}

    view.get_data.side_effect = data
    case = module["TestCameraViewSensor"]()
    run = run_case(case, case.test_non_square_resolution)
    if ready:
        asyncio.run(run)
        # tearDown advances Kit once after closing the stage.
        assert clock.frame - started[0] == 9
    else:
        with pytest.raises(AssertionError, match="RGB batched shape"):
            asyncio.run(run)
    assert clock.closed == ["camera view", "stage"]
