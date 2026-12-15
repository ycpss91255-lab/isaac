import io
import re
import subprocess
import sys
import types
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "framework"))

from isaac_devkit import driver as id_mod  # noqa: E402

pytestmark = pytest.mark.core

OMWR_MODEL = "usd/robot/custom/omwr/omwr.usd"
STAGE_UPDATE_LIMIT = 600
HOST_YAML_LIB = REPO_ROOT / "script" / "host_yaml.sh"
PUBLIC_ENDPOINT_ARG = "--/exts/omni.kit.livestream.app/primaryStream/publicIp"
LEGACY_PUBLIC_ENDPOINT_ARG = "--/app/livestream/publicEndpointAddress"


def test_no_imports_from_legacy_driver_shim():
    pattern = r"\b(from[[:space:]]+isaac_driver[[:space:]]+import|import[[:space:]]+isaac_driver)\b"
    result = subprocess.run(
        [
            "git", "grep", "-nIE", pattern, "--", ".",
            ":(exclude,glob)**/CHANGELOG.md", ":(exclude,glob)**/adr/**",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stdout or result.stderr


class TestParseLivestreamEnv:
    def test_unset_returns_headless(self):
        assert id_mod.parse_livestream_env(None) == {"headless": True}

    def test_empty_string_returns_headless(self):
        assert id_mod.parse_livestream_env("") == {"headless": True}

    def test_zero_returns_headless(self):
        assert id_mod.parse_livestream_env("0") == {"headless": True}

    @pytest.mark.parametrize("mode", ["1", "2"])
    @pytest.mark.parametrize("picture, hidden", [("scene", True), ("ui", False)])
    def test_streaming_config_enables_webrtc(self, mode, picture, hidden, monkeypatch):
        monkeypatch.setenv("ISAAC_STREAM_UI", picture)
        monkeypatch.setenv("PUBLIC_IP", "192.0.2.8")
        config = id_mod.parse_livestream_env(mode)
        assert "livestream" not in config
        assert config["headless"] is True
        assert config["hide_ui"] is hidden
        args = config["extra_args"]
        assert args[args.index("--enable") + 1] == "omni.kit.livestream.app"
        assert f"{PUBLIC_ENDPOINT_ARG}=192.0.2.8" in args

    def test_unknown_value_raises(self):
        with pytest.raises(ValueError) as ei:
            id_mod.parse_livestream_env("3")
        assert "'3'" in str(ei.value)
        assert "'0'" in str(ei.value) or "'1'" in str(ei.value)

    def test_garbage_value_raises(self):
        with pytest.raises(ValueError):
            id_mod.parse_livestream_env("yes")


STREAM_EXPERIENCE = "/isaac-sim/apps/isaacsim.exp.full.streaming.kit"


class TestParseLivestreamSimulationApp:
    @pytest.fixture(autouse=True)
    def isolate_stream_config(self, monkeypatch, tmp_path, host_yaml):
        monkeypatch.delenv("ISAAC_STREAM_UI", raising=False)
        monkeypatch.setenv("ISAAC_PORTS_ENV_FILE", str(tmp_path / "missing.env"))

    @pytest.mark.parametrize("value", [None, "", "0", "1", "2"])
    def test_launch_config_and_experience(self, value, monkeypatch):
        monkeypatch.setenv("PUBLIC_IP", "192.0.2.8")
        config, experience = id_mod.parse_livestream_simulation_app(value)
        assert config["headless"] is True
        assert "disable_viewport_updates" not in config
        assert experience == (STREAM_EXPERIENCE if value in ("1", "2") else None)
        if experience is None:
            assert config == {"headless": True}
        else:
            assert config == {
                "headless": True,
                "hide_ui": True,
                "extra_args": [f"{PUBLIC_ENDPOINT_ARG}=192.0.2.8"],
            }

    @pytest.mark.parametrize("mode", ["1", "2"])
    def test_generated_args_omit_legacy_endpoint(self, monkeypatch, mode):
        monkeypatch.setenv("PUBLIC_IP", "192.0.2.8")
        config, _ = id_mod.parse_livestream_simulation_app(mode)
        assert all(LEGACY_PUBLIC_ENDPOINT_ARG not in arg for arg in config["extra_args"])

    @pytest.mark.parametrize("mode", ["1", "2"])
    def test_ui_includes_panels_in_stream(self, monkeypatch, mode):
        monkeypatch.setenv("ISAAC_STREAM_UI", "ui")
        config, _ = id_mod.parse_livestream_simulation_app(mode)
        assert config["hide_ui"] is False

    def test_streaming_modes_return_identical_config_and_experience(self):
        assert (
            id_mod.parse_livestream_simulation_app("1")
            == id_mod.parse_livestream_simulation_app("2")
        )

    @pytest.mark.parametrize("value", ["3", "yes"])
    def test_unknown_value_raises(self, value):
        with pytest.raises(ValueError, match=repr(value)):
            id_mod.parse_livestream_simulation_app(value)


@pytest.fixture
def host_yaml(tmp_path, monkeypatch):
    path = tmp_path / "host.yaml"
    monkeypatch.setenv("HOST_YAML_FILE", str(path))
    monkeypatch.setenv("HOST_YAML_LIB", str(HOST_YAML_LIB))
    monkeypatch.delenv("PUBLIC_IP", raising=False)
    return path


class TestLivestreamPublicEndpointArgs:
    @pytest.mark.parametrize("mode", ["1", "2"])
    @pytest.mark.parametrize("scalar", ["192.0.2.8", '"192.0.2.8"'])
    def test_matches_shell_resolver(self, host_yaml, mode, scalar):
        host_yaml.write_text(f"network:\n  public_ip: {scalar}  # stream host\n")
        resolved_ip = subprocess.run(
            ["bash", "-c", '. "$1" && resolve_public_ip "$2"', "bash",
             str(HOST_YAML_LIB), str(host_yaml)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        args = id_mod.livestream_public_endpoint_args(mode)
        assert args == [f"{PUBLIC_ENDPOINT_ARG}={resolved_ip}"]
        assert args == [f"{PUBLIC_ENDPOINT_ARG}=192.0.2.8"]

    def test_missing_file(self, host_yaml):
        assert id_mod.livestream_public_endpoint_args("2") == []

    def test_empty_value(self, host_yaml):
        host_yaml.write_text("network:\n  public_ip:\n")
        assert id_mod.livestream_public_endpoint_args("2") == []

    @pytest.mark.parametrize("mode", [None, "", "0"])
    def test_livestream_disabled(self, host_yaml, mode):
        host_yaml.write_text("network:\n  public_ip: 192.0.2.8\n")
        assert id_mod.livestream_public_endpoint_args(mode) == []

    @pytest.mark.parametrize("endpoint", [PUBLIC_ENDPOINT_ARG, LEGACY_PUBLIC_ENDPOINT_ARG])
    def test_manual_endpoint_takes_precedence(self, host_yaml, endpoint):
        host_yaml.write_text("network:\n  public_ip: 192.0.2.8\n")
        user_args = ["--/app/livestream/port=49100", f"{endpoint}=192.0.2.9"]
        assert id_mod.livestream_public_endpoint_args("2", user_args=user_args) == []

    def test_public_ip_env_overrides_yaml(self, host_yaml, monkeypatch):
        host_yaml.write_text("network:\n  public_ip: 192.0.2.8\n")
        monkeypatch.setenv("PUBLIC_IP", "192.0.2.9")
        assert id_mod.livestream_public_endpoint_args("2") == [
            f"{PUBLIC_ENDPOINT_ARG}=192.0.2.9",
        ]

    @pytest.mark.parametrize("value", ["bad ip!", "192.0.2. 8", "1.2.3.4;rm"])
    def test_invalid_public_ip_env_raises(self, value):
        with pytest.raises(ValueError):
            id_mod.livestream_public_endpoint_args("2", environ={"PUBLIC_IP": value})

    def test_invalid_yaml_ip_raises(self, host_yaml):
        host_yaml.write_text('network:\n  public_ip: "bad ip!"\n')
        with pytest.raises(ValueError):
            id_mod.livestream_public_endpoint_args("2")


class TestResolveRepoRelativeUsd:
    def test_relative_path_resolves_under_repo_root(self, tmp_path):
        repo_root = tmp_path / "myrepo"
        module_dir = repo_root / "framework" / "isaac_devkit"
        module_dir.mkdir(parents=True)
        fake_module = module_dir / "driver.py"
        fake_module.write_text("# stub")

        resolved = id_mod.resolve_repo_relative_usd(
            OMWR_MODEL,
            module_file=str(fake_module),
        )

        assert resolved == repo_root / OMWR_MODEL

    def test_absolute_path_returned_unchanged(self, tmp_path):
        abs_usd = tmp_path / "anywhere" / "fixture.usda"
        resolved = id_mod.resolve_repo_relative_usd(
            str(abs_usd),
            module_file=__file__,
        )
        assert resolved == abs_usd

    def test_empty_string_raises(self):
        with pytest.raises(ValueError) as ei:
            id_mod.resolve_repo_relative_usd("", module_file=__file__)
        message = str(ei.value)
        assert "USD" in message
        assert "absolute path" in message
        assert "<repo_root>/src" not in message
        assert OMWR_MODEL not in message

    def test_subclass_forgot_to_set_usd_raises(self):
        default_usd_value = id_mod.IsaacDriver.USD
        with pytest.raises(ValueError):
            id_mod.resolve_repo_relative_usd(
                default_usd_value, module_file=__file__,
            )


class TestConstructionWithoutKit:

    def test_default_attrs(self):
        driver = id_mod.IsaacDriver()
        assert driver._should_quit is False
        assert driver._app is None
        assert not hasattr(driver, "_app_launcher")

    def test_default_usd_is_empty(self):
        assert id_mod.IsaacDriver.USD == ""

    def test_signal_handler_flips_quit_flag(self):
        driver = id_mod.IsaacDriver()
        assert driver._should_quit is False
        driver._on_signal(2, None)
        assert driver._should_quit is True


class TestBootExtensionKitArgs:

    def test_single_extension(self):
        assert id_mod.boot_extension_kit_args(["isaacsim.sensors.rtx"]) == [
            "--enable",
            "isaacsim.sensors.rtx",
        ]

    def test_multiple_extensions_preserve_order(self):
        assert id_mod.boot_extension_kit_args(
            ("isaacsim.core.nodes", "isaacsim.sensors.rtx")
        ) == [
            "--enable",
            "isaacsim.core.nodes",
            "--enable",
            "isaacsim.sensors.rtx",
        ]

    def test_empty_is_noop(self):
        assert id_mod.boot_extension_kit_args(()) == []

    def test_none_is_noop(self):
        assert id_mod.boot_extension_kit_args(None) == []

    def test_default_boot_extensions(self):
        assert id_mod.IsaacDriver.BOOT_EXTENSIONS == ("isaacsim.core.nodes",)


class TestSceneAttrShape:

    def test_scene_attribute_is_absent(self):
        assert not hasattr(id_mod.IsaacDriver, "SCENE")


@pytest.fixture(autouse=True)
def driver_config(runtime_config):
    runtime_config(engine="physx")


def _install_simulation_app(monkeypatch, calls, *, active_engine="physx"):
    module = _module_factory(monkeypatch)
    timeline = types.SimpleNamespace(
        set_time_codes_per_second=lambda rate: calls.append(("timeline_rate", rate)),
    )
    module("timeline", module("omni")).get_timeline_interface = lambda: timeline

    class SimulationApp:
        def __init__(self, launch_config, experience=None):
            calls.append("simulation_app")
            self.config = deepcopy(launch_config)
            self.experience = experience
            self.argv_at_init = list(sys.argv)
            manager = types.ModuleType("isaacsim.core.simulation_manager")
            manager.SimulationManager = types.SimpleNamespace(
                get_active_physics_engine=Mock(return_value=active_engine),
            )
            core = types.ModuleType("isaacsim.core")
            core.simulation_manager = manager
            isaacsim.core = core
            monkeypatch.setitem(sys.modules, core.__name__, core)
            monkeypatch.setitem(sys.modules, manager.__name__, manager)

        def is_running(self):
            return False

        def close(self, *, exit_code):
            self.exit_code = exit_code
            calls.append("close")

    isaacsim = types.ModuleType("isaacsim")
    isaacsim.SimulationApp = SimulationApp
    monkeypatch.setitem(sys.modules, "isaacsim", isaacsim)
    monkeypatch.setattr(id_mod.signal, "signal", lambda *_: None)
    monkeypatch.delenv("ISAAC_LIVESTREAM", raising=False)
    monkeypatch.setenv("ISAAC_PORTS_ENV_FILE", "/no/such/livestream-ports.env")
    return SimulationApp


class _HostedDriver(id_mod.IsaacDriver):
    def _open_stage(self):
        from pxr import Usd

        stage = Usd.Stage.CreateInMemory()
        stage.SetTimeCodesPerSecond(60)
        return stage

    def _ensure_scene_defaults(self, stage):
        pass

    def _play_timeline(self):
        pass


def _module_factory(monkeypatch):
    def module(name, parent=None):
        full_name = f"{parent.__name__}.{name}" if parent else name
        fake = types.ModuleType(full_name)
        fake.__path__ = []
        monkeypatch.setitem(sys.modules, full_name, fake)
        if parent:
            setattr(parent, name, fake)
        return fake

    return module


class TestOpenStage:
    @pytest.fixture
    def stage_env(self, monkeypatch):
        from pxr import Usd

        module = _module_factory(monkeypatch)
        core = module("core", module("isaacsim"))
        utils = module("utils", module("experimental", core))
        stage_utils = module("stage", utils)
        stage = Usd.Stage.CreateInMemory()
        stage_utils.open_stage = Mock(
            spec=lambda usd_path: None, return_value=(True, stage),
        )
        stage_utils.is_stage_loading = Mock(return_value=False)

        usd = module("usd", module("omni"))
        usd.StageState = types.SimpleNamespace(OPENING="opening", OPENED="opened")
        ctx = types.SimpleNamespace(
            open_stage=Mock(return_value=True),
            get_stage_state=Mock(return_value=usd.StageState.OPENED),
            get_stage=lambda: stage,
        )
        usd.get_context = lambda: ctx
        driver = id_mod.IsaacDriver()
        driver.USD = OMWR_MODEL
        driver._app = types.SimpleNamespace(update=Mock())
        return driver, stage_utils, stage, usd

    @pytest.mark.parametrize(
        ("set_name", "selection", "expect_warning"),
        [("Physics", "", True), ("Physics", "none", False), ("Appearance", "", False)],
        ids=["unselected", "selected-none", "other-set"],
    )
    def test_physics_variant_warning(
        self, stage_env, capsys, set_name, selection, expect_warning
    ):
        driver, _, stage, _ = stage_env
        robot = stage.DefinePrim("/World/Robot", "Xform")
        variants = robot.GetVariantSets().AddVariantSet(set_name)
        names = ("custom_solver", "none", "physx")
        for name in names:
            variants.AddVariant(name)
        if selection:
            variants.SetVariantSelection(selection)

        driver._open_stage()

        output = capsys.readouterr()
        warnings = [
            line for line in (output.out + output.err).splitlines()
            if "warning" in line.lower() and "Physics" in line
        ]
        if expect_warning:
            assert len(warnings) == 1
            assert all(token in warnings[0] for token in ("/World/Robot", *names))
        else:
            assert warnings == []
        assert variants.GetVariantSelection() == selection

    def test_opens_absolute_usd_with_stage_utils(self, stage_env):
        driver, stage_utils, stage, usd = stage_env
        ctx = usd.get_context()
        expected_path = REPO_ROOT / OMWR_MODEL
        assert driver._open_stage() is stage
        stage_utils.open_stage.assert_called_once_with(str(expected_path))
        ctx.open_stage.assert_not_called()
        stage_utils.is_stage_loading.assert_called()

    @pytest.mark.parametrize(("usd", "expected_path"), [
        ("models/r.usd", str(REPO_ROOT / "models/r.usd")),
        ("https://assets.example.org/r.usd", "https://assets.example.org/r.usd"),
    ], ids=["repo-relative", "https"])
    def test_custom_driver_shares_usd_path_with_io_plugin(
        self, stage_env, monkeypatch, usd, expected_path
    ):
        class RobotDriver(id_mod.IsaacDriver):
            USD = usd

        _, stage_utils, _, _ = stage_env
        plugin = Mock()
        monkeypatch.setenv("ISAAC_IO_PLUGIN", "robot:setup")
        monkeypatch.setattr(id_mod, "load_io_plugin", Mock(return_value=plugin))

        driver = RobotDriver()
        driver._run_io_plugin(driver._open_stage())

        stage_utils.open_stage.assert_called_once_with(expected_path)
        plugin.assert_called_once()
        assert plugin.call_args.args[2]["usd_path"] == expected_path

    def test_waits_for_stage_state_opened(self, stage_env):
        driver, _, stage, usd = stage_env
        ctx = usd.get_context()

        def state_after_updates():
            assert ctx.get_stage_state.call_count <= STAGE_UPDATE_LIMIT + 1, "polled without progress"
            if driver._app.update.call_count < 3:
                return usd.StageState.OPENING
            return usd.StageState.OPENED

        ctx.get_stage_state.side_effect = state_after_updates
        assert driver._open_stage() is stage
        assert ctx.get_stage_state() == usd.StageState.OPENED
        assert driver._app.update.call_count >= 3

    def test_waits_for_sublayers_after_root_is_opened(self, stage_env):
        driver, stage_utils, stage, usd = stage_env
        usd.get_context().get_stage_state.return_value = usd.StageState.OPENED
        observed = []

        def is_stage_loading():
            stage_utils.open_stage.assert_called_once()
            loading = driver._app.update.call_count < 3
            observed.append(loading)
            assert len(observed) <= STAGE_UPDATE_LIMIT + 1, "polled without advancing the app"
            return loading

        stage_utils.is_stage_loading.side_effect = is_stage_loading
        assert driver._open_stage() is stage
        assert True in observed
        assert observed[-1] is False

    def test_failed_official_open_raises(self, stage_env):
        driver, stage_utils, _, _ = stage_env
        stage_utils.open_stage.return_value = (False, None)
        with pytest.raises(RuntimeError):
            driver._open_stage()
        stage_utils.open_stage.assert_called_once()

    def test_permanent_loading_times_out(self, stage_env):
        driver, stage_utils, _, usd = stage_env
        usd.get_context().get_stage_state.return_value = usd.StageState.OPENED

        def always_loading():
            polls = stage_utils.is_stage_loading.call_count
            assert polls <= STAGE_UPDATE_LIMIT + 1, "loading never timed out"
            return True

        stage_utils.is_stage_loading.side_effect = always_loading
        with pytest.raises(RuntimeError):
            driver._open_stage()
        stage_utils.open_stage.assert_called_once()
        assert stage_utils.is_stage_loading.call_count > 1
        assert 1 < driver._app.update.call_count <= STAGE_UPDATE_LIMIT

    def test_state_never_opened_times_out(self, stage_env):
        driver, _, _, usd = stage_env
        ctx = usd.get_context()

        def always_opening():
            assert ctx.get_stage_state.call_count <= STAGE_UPDATE_LIMIT + 1, "state never timed out"
            return usd.StageState.OPENING

        ctx.get_stage_state.side_effect = always_opening
        with pytest.raises(RuntimeError):
            driver._open_stage()
        assert 0 < driver._app.update.call_count <= STAGE_UPDATE_LIMIT

    def test_unsupported_extension_raises_runtime_error(self, stage_env, tmp_path):
        driver, stage_utils, _, _ = stage_env
        driver.USD = str(tmp_path / "unsupported.txt")
        error = ValueError("not USD open-able")
        stage_utils.open_stage.side_effect = error
        with pytest.raises(RuntimeError) as raised:
            driver._open_stage()
        assert driver.USD in str(raised.value)
        assert "check the path is reachable" in str(raised.value)
        assert raised.value.__cause__ is error


class TestAlignStageTimeCodes:
    @pytest.mark.parametrize(
        ("scenes", "expected"), [([120, 30], 120), ([None, 120], 60), ([], 60)],
        ids=["first-physics-scene", "missing-attribute", "no-physics-scene"],
    )
    def test_sets_session_rate(self, scenes, expected, capsys):
        from pxr import Sdf, Usd, UsdPhysics

        stage = Usd.Stage.CreateInMemory()
        for index, rate in enumerate(scenes):
            scene = UsdPhysics.Scene.Define(stage, f"/World/Scene{index}")
            if rate is not None:
                scene.GetPrim().CreateAttribute(
                    "physxScene:timeStepsPerSecond", Sdf.ValueTypeNames.Int,
                ).Set(rate)

        assert id_mod.align_stage_time_codes(stage) == expected
        assert stage.GetTimeCodesPerSecond() == expected
        assert stage.GetSessionLayer().timeCodesPerSecond == expected
        assert stage.GetSessionLayer().HasTimeCodesPerSecond()
        assert not stage.GetRootLayer().HasTimeCodesPerSecond()
        lines = capsys.readouterr().out.splitlines()
        assert len(lines) == 1
        assert all(token in lines[0] for token in ("session", "timeCodesPerSecond", str(expected)))

    @pytest.mark.parametrize("authored", [24, 30, 48, 60])
    def test_preserves_authored_rate(self, authored, capsys):
        from pxr import Usd

        stage = Usd.Stage.CreateInMemory()
        stage.SetTimeCodesPerSecond(authored)

        assert id_mod.align_stage_time_codes(stage) is None
        assert stage.GetRootLayer().timeCodesPerSecond == authored
        assert not stage.GetSessionLayer().HasTimeCodesPerSecond()
        lines = capsys.readouterr().out.splitlines()
        if authored != 60:
            assert len(lines) == 1
            warning = lines[0]
            assert "Warning" in warning
            assert f"timeCodesPerSecond={authored}" in warning
            assert "60 Hz" in warning
            assert f"{authored / 60:g}" not in warning
            assert "timeline seconds may differ from physics seconds" in warning
        else:
            assert lines == []


class TestPlayTimeline:
    def _play(
        self, monkeypatch, *, impl_missing=False,
        callback_sources=("impl", "package"), legacy_callback=False,
        stage=None, playing=True,
    ):
        from pxr import Usd

        events = []

        module = _module_factory(monkeypatch)

        settings = types.SimpleNamespace(
            set=lambda key, value: events.append(("set", key, value)),
        )
        module("settings", module("carb")).get_settings = lambda: settings
        timeline = types.SimpleNamespace(
            set_looping=lambda flag: events.append(("set_looping", flag)),
            set_end_time=lambda end: events.append(("set_end_time", end)),
            play=lambda: events.append(("timeline.play",)),
        )
        omni = module("omni")
        stage = Usd.Stage.CreateInMemory() if stage is None else stage
        context = types.SimpleNamespace(get_stage=lambda: stage)
        module("usd", omni).get_context = lambda: context
        timeline.is_playing = lambda: playing and ("update_app", 10) in events
        module("timeline", omni).get_timeline_interface = lambda: timeline

        def manager(source):
            class SimulationManager:
                if source in callback_sources:
                    @classmethod
                    def enable_default_callbacks(cls, *, enable_warm_start):
                        events.append(("warm_start", source, enable_warm_start))

                if legacy_callback:
                    @classmethod
                    def enable_warm_start_callback(cls, flag):
                        pytest.fail("Called deprecated enable_warm_start_callback")

            return SimulationManager

        core = module("core", module("isaacsim"))
        utils = module("utils", module("experimental", core))
        app_utils = module("app", utils)
        app_utils.play = lambda: events.append(("play",))
        app_utils.update_app = lambda *, steps: events.append(("update_app", steps))
        package = module("simulation_manager", core)
        package.SimulationManager = manager("package")
        impl = module("impl", package)
        if impl_missing:
            monkeypatch.setitem(sys.modules, f"{impl.__name__}.simulation_manager", None)
        else:
            module("simulation_manager", impl).SimulationManager = manager("impl")

        class TimelineDriver(id_mod.IsaacDriver):
            pass

        driver = TimelineDriver()
        driver._app = types.SimpleNamespace(
            update=lambda: events.append(("app.update",)),
        )
        driver._play_timeline()
        return events

    @pytest.mark.parametrize("has_robot", [True, False], ids=["robot", "no-default"])
    def test_scene_summary(self, monkeypatch, tmp_path, capsys, has_robot):
        from pxr import Usd, UsdPhysics

        path = tmp_path / "test scene.usda"
        stage = Usd.Stage.CreateNew(str(path))
        world = stage.DefinePrim("/World", "Xform")
        if has_robot:
            stage.SetDefaultPrim(world)
            for name in ("Left", "Right"):
                root = stage.DefinePrim(f"/World/{name}", "Xform")
                UsdPhysics.ArticulationRootAPI.Apply(root)

        self._play(monkeypatch, stage=stage, playing=has_robot)

        if has_robot:
            expected = "defaultPrim=/World prims=3 articulations=2 playing=True"
        else:
            expected = "defaultPrim=<none> prims=1 articulations=0 playing=False"
        assert capsys.readouterr().out.splitlines() == [
            f"[isaac_driver] scene usd={path} {expected}"
        ]

    def test_prefers_impl_warm_start(self, monkeypatch):
        events = self._play(monkeypatch, legacy_callback=True)
        assert [e for e in events if e[0] == "warm_start"] == [
            ("warm_start", "impl", True),
        ]

    def test_uses_package_warm_start_when_impl_missing(self, monkeypatch):
        events = self._play(monkeypatch, impl_missing=True)
        assert ("warm_start", "package", True) in events

    def test_skips_deprecated_impl_callback(self, monkeypatch):
        events = self._play(
            monkeypatch, callback_sources=("package",), legacy_callback=True,
        )
        assert [e for e in events if e[0] == "warm_start"] == [
            ("warm_start", "package", True),
        ]

    def test_warns_and_plays_when_callbacks_unavailable(self, monkeypatch, capsys):
        events = self._play(monkeypatch, callback_sources=(), legacy_callback=True)
        output = capsys.readouterr().out
        assert "[isaac_driver] Warning: warm-start callback unavailable" in output
        assert events[-2:] == [("play",), ("update_app", 10)]

    def test_sets_fixed_time_stepping_and_rate_limit(self, monkeypatch):
        events = self._play(monkeypatch)
        settings = dict(event[1:] for event in events if event[0] == "set")
        assert settings["/app/runLoops/main/rateLimitEnabled"] is True
        assert settings["/app/runLoops/main/rateLimitFrequency"] == 60
        assert settings["/app/player/useFixedTimeStepping"] is True

    def test_configures_and_plays_timeline_before_updates(self, monkeypatch):
        events = self._play(monkeypatch)
        assert ("set_looping", False) in events
        assert ("set_end_time", 1e10) in events
        assert [e[0] for e in events] == [
            "warm_start", "set", "set", "set", "set_looping", "set_end_time", "play",
            "update_app",
        ]

    def test_updates_app_once_with_ten_steps(self, monkeypatch):
        events = self._play(monkeypatch)
        assert [e for e in events if e[0] == "update_app"] == [("update_app", 10)]

    def test_never_updates_simulation_app_directly(self, monkeypatch):
        assert ("app.update",) not in self._play(monkeypatch)


class TestLifecycleOrderSpy:
    @pytest.mark.parametrize("authored", [False, True], ids=["align", "preserve"])
    def test_run_walks_lifecycle_in_order(self, monkeypatch, authored):
        from pxr import Sdf, Usd, UsdPhysics

        calls = []
        stage = Usd.Stage.CreateInMemory()
        if authored:
            stage.SetTimeCodesPerSecond(24)
        simulation_app = _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        monkeypatch.setattr(
            id_mod.signal, "signal",
            lambda signum, handler: calls.append((signum, handler)),
        )

        class _SpyDriver(id_mod.IsaacDriver):
            USD = OMWR_MODEL

            def _open_stage(self):
                calls.append("open_stage")
                return stage

            def _ensure_scene_defaults(self, stage):
                calls.append("ensure_scene_defaults")
                scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
                scene.GetPrim().CreateAttribute(
                    "physxScene:timeStepsPerSecond", Sdf.ValueTypeNames.Int,
                ).Set(120)

            def _play_timeline(self):
                calls.append(("play_timeline", stage.GetTimeCodesPerSecond()))

            def setup(self, stage):
                calls.append("setup")

            def main(self):
                calls.append("main")

            def shutdown(self):
                calls.append("shutdown")

        driver = _SpyDriver()
        driver.run()

        assert isinstance(driver._app, simulation_app)
        assert not hasattr(driver, "_app_launcher")
        assert calls == [
            "simulation_app",
            (id_mod.signal.SIGINT, driver._on_signal),
            (id_mod.signal.SIGTERM, driver._on_signal),
            "open_stage",
            "ensure_scene_defaults",
            *([] if authored else [("timeline_rate", 120)]),
            ("play_timeline", 24 if authored else 120),
            "setup",
            "main",
            "shutdown",
            "close",
        ]

    def test_in_flight_exception_reported_before_close(
        self, monkeypatch, capsys
    ):
        calls = []
        app = _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        stderr_at_close = []

        def close(self, *, exit_code):
            stderr_at_close.append(capsys.readouterr().err)
            calls.append("close")

        monkeypatch.setattr(app, "close", close)

        class _FailingDriver(_HostedDriver):
            def setup(self, stage):
                raise ModuleNotFoundError("No module named 'fake_missing_mod'")

        with pytest.raises(ModuleNotFoundError, match="fake_missing_mod"):
            _FailingDriver().run()

        assert calls[-1] == "close"
        assert len(stderr_at_close) == 1
        err = stderr_at_close[0]
        assert "Traceback (most recent call last)" in err
        assert "fake_missing_mod" in err

    @pytest.mark.parametrize("hook", ["setup", "main"])
    def test_hook_failure_flushes_output_and_closes_with_code_1(self, monkeypatch, hook):
        app = _install_simulation_app(monkeypatch, [])
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        driver = _HostedDriver()
        message = f"{hook} failed"
        stdout = io.BytesIO()
        stderr = io.BytesIO()
        codes = []

        def fail(*args):
            print("before failure")
            raise RuntimeError(message)

        def close(self, *, exit_code):
            assert b"before failure" in stdout.getvalue()
            error = stderr.getvalue().decode()
            assert "Traceback (most recent call last)" in error
            assert f"RuntimeError: {message}" in error
            codes.append(exit_code)

        monkeypatch.setattr(driver, hook, fail)
        monkeypatch.setattr(app, "close", close)
        monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(stdout, encoding="utf-8"))
        monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(stderr, encoding="utf-8"))
        with pytest.raises(RuntimeError, match=message):
            driver.run()
        assert codes == [1]

    def test_main_failure_still_runs_shutdown_and_keeps_original_error(
        self, monkeypatch, capsys
    ):
        calls = []
        _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)

        class _Driver(_HostedDriver):
            def setup(self, stage):
                calls.append("setup")

            def main(self):
                raise RuntimeError("main failed")

            def shutdown(self):
                calls.append("shutdown")

        driver = _Driver()
        with pytest.raises(RuntimeError, match="main failed"):
            driver.run()

        assert calls == ["simulation_app", "setup", "shutdown", "close"]
        assert driver._app.exit_code == 1

    def test_shutdown_failure_after_main_failure_keeps_main_error(
        self, monkeypatch, capsys
    ):
        calls = []
        _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)

        class _Driver(_HostedDriver):
            def main(self):
                raise RuntimeError("main failed")

            def shutdown(self):
                calls.append("shutdown")
                raise OSError("shutdown failed")

        driver = _Driver()
        with pytest.raises(RuntimeError, match="main failed"):
            driver.run()

        assert calls == ["simulation_app", "shutdown", "close"]
        assert driver._app.exit_code == 1
        assert "shutdown failed" in capsys.readouterr().err

    def test_setup_failure_does_not_run_shutdown(self, monkeypatch):
        calls = []
        _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)

        class _Driver(_HostedDriver):
            def setup(self, stage):
                raise RuntimeError("setup failed")

            def shutdown(self):
                calls.append("shutdown")

        with pytest.raises(RuntimeError, match="setup failed"):
            _Driver().run()

        assert calls == ["simulation_app", "close"]

    def test_clean_run_prints_no_traceback(self, monkeypatch, capsys):
        calls = []
        _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        driver = _HostedDriver()
        driver.run()
        assert calls == ["simulation_app", "close"]
        assert driver._app.exit_code == 0
        assert "Traceback" not in capsys.readouterr().err

    def test_sigterm_exits_loop_and_closes_with_code_0(self, monkeypatch, capsys):
        calls = []
        app = _install_simulation_app(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        driver = _HostedDriver()
        handlers = {}
        monkeypatch.setattr(id_mod.signal, "signal", handlers.__setitem__)

        def update(self):
            handler = handlers[id_mod.signal.SIGTERM]
            assert handler == driver._on_signal
            assert calls == ["simulation_app"]
            calls.append("update")
            handler(id_mod.signal.SIGTERM, None)

        monkeypatch.setattr(app, "is_running", lambda self: True)
        monkeypatch.setattr(app, "update", update, raising=False)
        driver.run()

        assert driver._should_quit
        assert calls == ["simulation_app", "update", "close"]
        assert driver._app.exit_code == 0
        assert "Traceback" not in capsys.readouterr().err


class TestSimulationAppLaunch:
    def test_run_appends_livestream_public_endpoint(self, monkeypatch, host_yaml, runtime_config):
        _install_simulation_app(monkeypatch, [])
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        monkeypatch.setenv("ISAAC_LIVESTREAM", "2")
        monkeypatch.setenv("ISAAC_STREAM_UI", "scene")
        runtime_config(engine="physx", extra_args=["--/app/livestream/port=49100"])
        host_yaml.write_text("network:\n  public_ip: 192.0.2.8\n")

        driver = _HostedDriver()
        driver.run()

        assert driver._app.config["extra_args"][-2:] == [
            "--/app/livestream/port=49100",
            f"{PUBLIC_ENDPOINT_ARG}=192.0.2.8",
        ]

    def test_newton_from_config_reaches_kit(self, monkeypatch, runtime_config):
        _install_simulation_app(monkeypatch, [], active_engine="newton")
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        runtime_config(engine="newton")
        driver = _HostedDriver()
        driver.run()
        args = driver._app.config["extra_args"]
        setting = "--/exts/isaacsim.core.simulation_manager/default_engine="
        assert [arg for arg in args if arg.startswith(setting)] == [setting + "newton"]
        assert ("--enable", "isaacsim.physics.newton") in zip(args, args[1:])

    def test_driver_rejects_kit_fallback_before_opening_stage(self, monkeypatch, runtime_config):
        calls = []
        _install_simulation_app(monkeypatch, calls, active_engine="physx")
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        runtime_config(engine="newton")
        driver = _HostedDriver()
        monkeypatch.setattr(
            driver, "_open_stage", lambda: pytest.fail("opened stage with the wrong engine")
        )
        with pytest.raises(RuntimeError, match="newton.*physx"):
            driver.run()
        assert calls == ["simulation_app", "close"]
        assert driver._app.exit_code == 1
        manager = sys.modules["isaacsim.core.simulation_manager"].SimulationManager
        manager.get_active_physics_engine.assert_called_with()

    def test_invalid_physics_engine_fails_before_kit_starts(self, monkeypatch, runtime_config):
        from isaac_devkit.config import ConfigError

        calls = []
        _install_simulation_app(monkeypatch, calls)
        runtime_config(engine="bullet")
        with pytest.raises(ConfigError, match=r"physics\.engine"):
            _HostedDriver().run()
        assert calls == []

    @pytest.mark.parametrize("tokens", [
        [],
        ["--/app/a=1"],
        ["--/app/name=two words", "--enable", "company.extension"],
    ])
    def test_kit_args_use_launch_config(self, monkeypatch, runtime_config, tokens):
        _install_simulation_app(monkeypatch, [])
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        monkeypatch.setenv("ISAAC_KIT_EXTRA_ARGS", "--obsolete")
        runtime_config(engine="physx", extra_args=tokens)
        monkeypatch.setattr(sys, "argv", ["driver.py", "--caller-option"])

        driver = _HostedDriver()
        driver.BOOT_EXTENSIONS = ("test.first", "test.second")
        driver.run()

        args = list(driver._app.config["extra_args"])
        assert args == [
            "--enable", "test.first", "--enable", "test.second",
            "--/exts/isaacsim.core.simulation_manager/default_engine=physx", *tokens,
        ]
        assert driver._app.argv_at_init == ["driver.py", "--caller-option"]
        assert sys.argv == ["driver.py", "--caller-option"]

    @pytest.mark.parametrize("mode", ["0", "1", "2"])
    @pytest.mark.parametrize("endpoint", [PUBLIC_ENDPOINT_ARG, LEGACY_PUBLIC_ENDPOINT_ARG])
    def test_run_passes_livestream_and_experience(self, monkeypatch, tmp_path, runtime_config, mode, endpoint):
        _install_simulation_app(monkeypatch, [])
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        monkeypatch.setenv("ISAAC_LIVESTREAM", mode)
        monkeypatch.setenv("PUBLIC_IP", "192.0.2.9")
        runtime_config(engine="physx", extra_args=[f"{endpoint}=192.0.2.8"])
        handoff = tmp_path / "livestream-ports.env"
        handoff.write_text("ISAAC_STREAM_UI=ui\n", encoding="utf-8")
        monkeypatch.setenv("ISAAC_PORTS_ENV_FILE", str(handoff))
        monkeypatch.delenv("ISAAC_STREAM_UI", raising=False)
        driver = _HostedDriver()
        driver.run()
        assert driver._app.config["headless"] is True
        assert "livestream" not in driver._app.config
        assert driver._app.experience == (STREAM_EXPERIENCE if mode != "0" else None)
        if mode != "0":
            assert driver._app.config["hide_ui"] is False
        assert driver._app.config["extra_args"] == [
            *id_mod.boot_extension_kit_args(driver.BOOT_EXTENSIONS),
            "--/exts/isaacsim.core.simulation_manager/default_engine=physx",
            f"{endpoint}=192.0.2.8",
        ]

    def test_invalid_stream_ui_fails_before_kit_starts(self, monkeypatch):
        calls = []
        _install_simulation_app(monkeypatch, calls)
        monkeypatch.setenv("ISAAC_LIVESTREAM", "2")
        monkeypatch.setenv("ISAAC_STREAM_UI", "panels")
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        with pytest.raises(ValueError) as error:
            _HostedDriver().run()
        assert {"scene", "ui"} <= set(re.findall(r"\w+", str(error.value)))
        assert calls == []

    def test_invalid_livestream_fails_before_kit_starts(self, monkeypatch):
        calls = []
        _install_simulation_app(monkeypatch, calls)
        monkeypatch.setenv("ISAAC_LIVESTREAM", "3")
        with pytest.raises(ValueError, match="'3'"):
            _HostedDriver().run()
        assert calls == []


class TestIoPlugin:

    USD = OMWR_MODEL

    def _run(self, monkeypatch, calls):
        from pxr import Usd

        _install_simulation_app(monkeypatch, calls)
        stage = Usd.Stage.CreateInMemory()
        stage.SetDefaultPrim(stage.DefinePrim("/foo", "Xform"))
        stage.SetTimeCodesPerSecond(60)
        usd = self.USD

        class _Driver(id_mod.IsaacDriver):
            USD = usd

            def _open_stage(self):
                calls.append("open_stage")
                return stage

            def _ensure_scene_defaults(self, _stage):
                calls.append("ensure_scene_defaults")

            def _play_timeline(self):
                calls.append("play_timeline")

            def setup(self, _stage):
                calls.append("setup")

        _Driver().run()
        return stage

    def _install_plugin(self, monkeypatch, calls, name="fake_io_plugin"):
        mod = types.ModuleType(name)

        def plugin(stage, robot_prim, config):
            calls.append(("plugin", stage, robot_prim, config))

        mod.plugin = plugin
        monkeypatch.setitem(sys.modules, name, mod)

    def test_unset_does_not_call_plugin(self, monkeypatch):
        calls = []
        self._install_plugin(monkeypatch, calls)
        monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
        self._run(monkeypatch, calls)
        assert not [c for c in calls if isinstance(c, tuple)]

    def test_empty_does_not_call_plugin(self, monkeypatch):
        calls = []
        self._install_plugin(monkeypatch, calls)
        monkeypatch.setenv("ISAAC_IO_PLUGIN", "")
        self._run(monkeypatch, calls)
        assert not [c for c in calls if isinstance(c, tuple)]

    def test_called_once_before_play_with_expected_args(self, monkeypatch):
        calls = []
        self._install_plugin(monkeypatch, calls)
        monkeypatch.setenv("ISAAC_IO_PLUGIN", "fake_io_plugin:plugin")
        stage = self._run(monkeypatch, calls)

        plugin_calls = [c for c in calls if isinstance(c, tuple)]
        assert len(plugin_calls) == 1
        _, got_stage, robot_prim, config = plugin_calls[0]
        assert got_stage is stage
        assert robot_prim == "/foo"
        assert isinstance(config, dict)
        assert config["robot_prim"] == "/foo"
        names = [c if isinstance(c, str) else "plugin" for c in calls]
        assert names.index("ensure_scene_defaults") < names.index("plugin")
        assert names.index("plugin") < names.index("play_timeline")
        assert names.index("plugin") < names.index("setup")

    @pytest.mark.parametrize("value", [
        "no_colon", ":func", "mod:", "a:b:c", "mod :func",
    ])
    def test_bad_format_fails_with_clear_message(self, monkeypatch, value):
        calls = []
        monkeypatch.setenv("ISAAC_IO_PLUGIN", value)
        with pytest.raises(RuntimeError, match="ISAAC_IO_PLUGIN.*module:function"):
            self._run(monkeypatch, calls)
        assert "play_timeline" not in calls

    def test_missing_module_fails_with_clear_message(self, monkeypatch):
        calls = []
        monkeypatch.setenv("ISAAC_IO_PLUGIN", "no_such_io_module_423:f")
        with pytest.raises(RuntimeError, match="no_such_io_module_423.*import"):
            self._run(monkeypatch, calls)
        assert "play_timeline" not in calls

    def test_missing_function_fails_with_clear_message(self, monkeypatch):
        calls = []
        self._install_plugin(monkeypatch, calls)
        monkeypatch.setenv("ISAAC_IO_PLUGIN", "fake_io_plugin:nope")
        with pytest.raises(RuntimeError, match="nope.*fake_io_plugin"):
            self._run(monkeypatch, calls)
        assert "play_timeline" not in calls
