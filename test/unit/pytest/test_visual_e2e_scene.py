import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

pytestmark = pytest.mark.core


def test_scene_authors_visible_cube_and_selects_camera(stub_module, load_ci_script, capsys):
    from pxr import Usd, UsdGeom, UsdLux, UsdShade

    stage = Usd.Stage.CreateInMemory()
    ctx = Mock()
    ctx.get_stage.return_value = stage
    viewport = SimpleNamespace(camera_path=None)
    app = Mock(next_update_async=AsyncMock())
    app.is_app_ready.side_effect = [False, True]
    stub_module("omni.kit.app").get_app = lambda: app
    stub_module("omni.usd").get_context = lambda: ctx
    stub_module("omni.kit.viewport.utility").get_active_viewport = lambda: viewport

    async def start_scene():
        before = asyncio.all_tasks()
        load_ci_script("visual_e2e/scene/min_scene.py")
        task, = asyncio.all_tasks() - before
        await task

    asyncio.run(start_scene())
    ctx.new_stage.assert_called_once_with()
    assert "scene ready (build attempts=1)" in capsys.readouterr().out
    assert stage.GetDefaultPrim().GetPath() == "/World"
    assert UsdGeom.GetStageUpAxis(stage) == "Z"
    assert UsdGeom.GetStageMetersPerUnit(stage) == 1.0
    for name, color in [("RedCube", (1, 0, 0)), ("Floor", (0.5, 0.5, 0.5))]:
        prim = stage.GetPrimAtPath(f"/World/{name}")
        assert prim.IsA(UsdGeom.Cube)
        mat, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
        shader, _, _ = mat.ComputeSurfaceSource()
        assert tuple(shader.GetInput("diffuseColor").Get()) == color
    assert UsdLux.DomeLight.Get(stage, "/World/Dome").GetIntensityAttr().Get() > 0
    assert viewport.camera_path == "/World/Cam"
    assert UsdGeom.Camera.Get(stage, viewport.camera_path)
