import math
import shutil
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))
from isaac_devkit import scene as scene_builder

pytestmark = pytest.mark.core

ROBOT_USD_PATH = "usd/robot/test_robot.usda"
MATERIAL_GUIDANCE = "configure materials in the robot asset's URDF before converting it to USD"
PHYSICS_GUIDANCE = "configure physics in the model source before converting it to USD"
OBJECT_FILENAMES = ("pallet.usd", "robot arm-v1.usd", "3d-box.usd")
PREFIXED_OBJECT_MODEL = Path("model") / "usd" / "object/pallet/pallet.usd"
GROUND_ENVIRONMENT = {
    "ground_plane": True,
    "ground_overrides": {"usd_path": "ground.usd"},
}


@pytest.fixture
def model_search_path(tmp_path, runtime_config):
    directory = tmp_path / "config/isaac"
    directory.mkdir(parents=True)
    defaults = Path(__file__).resolve().parents[2] / "fixtures/config/defaults.toml"
    shutil.copyfile(defaults, directory / "config.toml")

    def configure(*roots):
        runtime_config(search_path=roots)

    return configure


@pytest.fixture
def model_root(tmp_path, model_search_path):
    root = tmp_path / "models"
    robot = root / ROBOT_USD_PATH
    robot.parent.mkdir(parents=True)
    robot.write_text("#usda 1.0")
    (root / "ground.usd").write_text("#usda 1.0")

    obj_dir = root / "object" / "pallet"
    obj_dir.mkdir(parents=True)
    for filename in OBJECT_FILENAMES:
        (obj_dir / filename).write_text("#usda 1.0")

    model_search_path(root)
    return root


@pytest.fixture
def repo_root(tmp_path, model_root):
    root = tmp_path
    (root / "model" / "usd" / "object" / "pallet").mkdir(parents=True)
    return root


@pytest.fixture
def minimal_scene(repo_root):
    cfg = {
        "robot": {
            "model": ROBOT_USD_PATH,
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        },
    }
    path = repo_root / "scene" / "minimal.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(cfg))
    return path


@pytest.fixture
def full_scene(repo_root):
    cfg = {
        "robot": {
            "model": ROBOT_USD_PATH,
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        },
        "objects": [
            {
                "model": "object/pallet/pallet.usd",
                "pose": {"xyz": [3.0, 0.5, 0.8], "rpy": [0, 0, 0]},
                "variant": {"color": "blue"},
            },
            {
                "model": "object/pallet/pallet.usd",
                "pose": {"xyz": [3.0, 1.0, 0.8], "rpy": [0, 0, 0]},
                "count": 3,
                "spacing": [0, 0.2, 0],
            },
        ],
    }
    path = repo_root / "scene" / "full.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(cfg))
    return path


def test_scene_resolves_robot_usd_from_mount(minimal_scene, repo_root, model_root):
    scene = scene_builder.load_scene(minimal_scene, repo_root)
    specs = scene_builder.to_spawn_specs(scene, repo_root)
    robot = next(spec for spec in specs if spec.prim_path == "/World/Robot")
    assert Path(robot.kwargs["usd_path"]) == model_root / ROBOT_USD_PATH


class TestLoadScene:
    def test_loads_minimal_scene(self, minimal_scene, repo_root):
        scene = scene_builder.load_scene(minimal_scene, repo_root=repo_root)
        assert "robot" in scene
        assert scene["robot"]["model"] == ROBOT_USD_PATH

    def test_loads_full_scene(self, full_scene, repo_root):
        scene = scene_builder.load_scene(full_scene, repo_root=repo_root)
        assert "robot" in scene
        assert len(scene["objects"]) == 2

    def test_rejects_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            scene_builder.load_scene(tmp_path / "nope.yaml", repo_root=tmp_path)

    def test_rejects_missing_robot(self, repo_root):
        cfg = {"objects": []}
        path = repo_root / "scene" / "bad.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="robot"):
            scene_builder.load_scene(path, repo_root=repo_root)


class TestValidateScene:
    def test_rejects_robot_without_model(self, repo_root):
        cfg = {"robot": {"pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}}}
        path = repo_root / "scene" / "bad.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="model"):
            scene_builder.load_scene(path, repo_root=repo_root)

    def test_rejects_robot_without_pose(self, repo_root):
        cfg = {"robot": {"model": ROBOT_USD_PATH}}
        path = repo_root / "scene" / "bad.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="pose"):
            scene_builder.load_scene(path, repo_root=repo_root)

    def test_rejects_object_without_model(self, repo_root):
        cfg = {
            "robot": {"model": ROBOT_USD_PATH, "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}},
            "objects": [{"pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}}],
        }
        path = repo_root / "scene" / "bad.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="model"):
            scene_builder.load_scene(path, repo_root=repo_root)


class TestResolveModelPath:
    def test_resolves_robot_usd(self, repo_root, model_root):
        resolved = scene_builder.resolve_model_path(ROBOT_USD_PATH, repo_root)
        assert resolved == model_root / ROBOT_USD_PATH

    def test_resolves_object_model(self, repo_root, model_root):
        resolved = scene_builder.resolve_model_path("object/pallet/pallet.usd", repo_root)
        assert resolved == model_root / "object/pallet/pallet.usd"

    def test_missing_prefixed_model_does_not_match_unprefixed_file(self, repo_root):
        with pytest.raises(FileNotFoundError):
            scene_builder.resolve_model_path(PREFIXED_OBJECT_MODEL, repo_root)

    def test_resolves_literal_prefixed_model(self, repo_root, model_root):
        model = model_root / PREFIXED_OBJECT_MODEL
        model.parent.mkdir(parents=True)
        model.write_text("#usda 1.0")
        assert scene_builder.resolve_model_path(PREFIXED_OBJECT_MODEL, repo_root) == model

    def test_rejects_missing_model(self, repo_root):
        with pytest.raises(FileNotFoundError, match="not found"):
            scene_builder.resolve_model_path("robot/nope/nope.usd", repo_root)


class TestModelPathSearch:

    def test_model_path_search_order(self, tmp_path, model_search_path):
        root_a = tmp_path / "a"
        root_b = tmp_path / "b"
        (root_a / "bot").mkdir(parents=True)
        (root_a / "bot" / "bot.usd").write_text("#usda 1.0")
        (root_b / "bot").mkdir(parents=True)
        (root_b / "bot" / "bot.usd").write_text("#usda 1.0 (second)")
        model_search_path(root_a, root_b)
        resolved = scene_builder.resolve_model_path("bot/bot.usd", tmp_path)
        assert resolved == root_a / "bot" / "bot.usd"

    def test_model_path_second_root_found(self, tmp_path, model_search_path):
        root_a = tmp_path / "a"
        root_a.mkdir()
        root_b = tmp_path / "b"
        (root_b / "bot").mkdir(parents=True)
        (root_b / "bot" / "bot.usd").write_text("#usda 1.0")
        model_search_path(root_a, root_b)
        resolved = scene_builder.resolve_model_path("bot/bot.usd", tmp_path)
        assert resolved == root_b / "bot" / "bot.usd"

    def test_model_path_absolute_bypasses_search(self, tmp_path, model_search_path):
        abs_model = tmp_path / "direct" / "my.usd"
        abs_model.parent.mkdir(parents=True)
        abs_model.write_text("#usda 1.0")
        model_search_path("/nonexistent")
        resolved = scene_builder.resolve_model_path(str(abs_model), tmp_path)
        assert resolved == abs_model

    def test_relative_root_is_resolved_against_repo(self, tmp_path, monkeypatch, model_search_path):
        model = tmp_path / "mounted assets/bot.usd"
        model.parent.mkdir()
        model.touch()
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)
        model_search_path("mounted assets")
        assert scene_builder.resolve_model_path("bot.usd", tmp_path) == model

    def test_empty_search_path_ignores_legacy_env(self, tmp_path, monkeypatch, model_search_path):
        (tmp_path / "bot.usd").touch()
        monkeypatch.setenv("MODEL_PATH", str(tmp_path))
        model_search_path()
        with pytest.raises(FileNotFoundError, match="bot.usd"):
            scene_builder.resolve_model_path("bot.usd", tmp_path)

    def test_model_path_error_lists_all_roots(self, tmp_path, model_search_path):
        root_a = tmp_path / "a"
        root_b = tmp_path / "b"
        root_a.mkdir()
        root_b.mkdir()
        model_search_path(root_a, root_b)
        with pytest.raises(FileNotFoundError, match=str(root_a)) as exc_info:
            scene_builder.resolve_model_path("no/such.usd", tmp_path)
        assert str(root_b) in str(exc_info.value)


class TestPackageUriResolve:

    @staticmethod
    def _make_pkg(root, pkg_name, model_rel="urdf/robot.usd"):
        pkg_dir = root / pkg_name
        model = pkg_dir / model_rel
        model.parent.mkdir(parents=True, exist_ok=True)
        model.write_text("#usda 1.0")
        (pkg_dir / "package.xml").write_text(
            f"<package><name>{pkg_name}</name></package>"
        )
        return pkg_dir

    def test_package_uri_resolved_from_model_path(self, tmp_path, model_search_path):
        root = tmp_path / "models"
        self._make_pkg(root, "my_robot", "urdf/robot.usd")
        model_search_path(root)
        resolved = scene_builder.resolve_model_path(
            "package://my_robot/urdf/robot.usd", tmp_path
        )
        assert resolved == root / "my_robot" / "urdf" / "robot.usd"

    def test_package_uri_requires_package_xml(self, tmp_path, model_search_path):
        root = tmp_path / "models"
        pkg_dir = root / "fake_pkg"
        (pkg_dir / "urdf").mkdir(parents=True)
        (pkg_dir / "urdf" / "robot.usd").write_text("#usda 1.0")
        model_search_path(root)
        with pytest.raises(FileNotFoundError):
            scene_builder.resolve_model_path(
                "package://fake_pkg/urdf/robot.usd", tmp_path
            )

    def test_package_uri_searches_multiple_roots(self, tmp_path, model_search_path):
        root_a = tmp_path / "a"
        root_a.mkdir()
        root_b = tmp_path / "b"
        self._make_pkg(root_b, "bot_desc", "meshes/bot.usd")
        model_search_path(root_a, root_b)
        resolved = scene_builder.resolve_model_path(
            "package://bot_desc/meshes/bot.usd", tmp_path
        )
        assert resolved == root_b / "bot_desc" / "meshes" / "bot.usd"

    def test_package_uri_error_names_package(self, tmp_path, model_search_path):
        root = tmp_path / "models"
        root.mkdir()
        model_search_path(root)
        with pytest.raises(FileNotFoundError, match="no_such_pkg"):
            scene_builder.resolve_model_path(
                "package://no_such_pkg/model.usd", tmp_path
            )


class TestGenerateInstances:
    def test_single_instance(self):
        entry = {
            "model": "object/pallet/pallet.usd",
            "pose": {"xyz": [1.0, 2.0, 3.0], "rpy": [0, 0, 0]},
        }
        instances = scene_builder.generate_instances(entry)
        assert len(instances) == 1
        assert instances[0]["pose"]["xyz"] == [1.0, 2.0, 3.0]

    def test_multi_instance_with_spacing(self):
        entry = {
            "model": "object/pallet/pallet.usd",
            "pose": {"xyz": [1.0, 0.0, 0.0], "rpy": [0, 0, 0]},
            "count": 3,
            "spacing": [0, 0.5, 0],
        }
        instances = scene_builder.generate_instances(entry)
        assert len(instances) == 3
        assert instances[0]["pose"]["xyz"] == [1.0, 0.0, 0.0]
        assert instances[1]["pose"]["xyz"] == pytest.approx([1.0, 0.5, 0.0])
        assert instances[2]["pose"]["xyz"] == pytest.approx([1.0, 1.0, 0.0])

    def test_multi_instance_preserves_variant(self):
        entry = {
            "model": "object/pallet/pallet.usd",
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
            "variant": {"color": "blue"},
            "count": 2,
            "spacing": [1, 0, 0],
        }
        instances = scene_builder.generate_instances(entry)
        assert all(i.get("variant") == {"color": "blue"} for i in instances)

    def test_count_defaults_to_one(self):
        entry = {
            "model": "x",
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        }
        instances = scene_builder.generate_instances(entry)
        assert len(instances) == 1


@pytest.mark.parametrize("placement", ["scene", "robot", "object"])
def test_build_scene_rejects_sensor_config_before_resolving_models(placement):
    scene = {"robot": {}, "objects": [{}]}
    entry = {"scene": scene, "robot": scene["robot"], "object": scene["objects"][0]}[placement]
    entry["sensors"] = []
    with pytest.raises(ValueError, match="sensors must come from USD"):
        scene_builder.build_scene(scene, stage=None, repo_root=None)


@pytest.mark.parametrize(
    ("variant", "reason"),
    [
        ({"Missing": "low"}, "Invalid variant set: 'Missing'. Available sets: ['Mesh']"),
        (
            {"Mesh": "missing"},
            "Invalid variant selection (variant set: 'Mesh'): 'missing'. "
            "Available selections (variant set: 'Mesh'): ['low']",
        ),
    ],
    ids=("missing-set", "missing-selection"),
)
def test_build_scene_reports_reference_variant_errors(repo_root, stub_module, variant, reason):
    stage = stub_module("isaacsim.core.experimental.utils.stage")
    stage.use_stage = nullcontext
    stage.add_reference_to_stage = Mock(side_effect=ValueError(reason))
    stub_module("isaacsim.core.experimental.utils.backend").use_backend = nullcontext
    stub_module("isaacsim.core.experimental.utils.semantics")
    stub_module("isaacsim.core.experimental.utils.prim")
    objects = stub_module("isaacsim.core.experimental.objects")
    objects.DistantLight = Mock()
    objects.Cube = Mock()
    stub_module("isaacsim.core.experimental.prims").XformPrim = Mock()

    scene = _scene_dict(robot={"variant": variant})
    with pytest.raises(ValueError) as exc:
        scene_builder.build_scene(scene, stage=object(), repo_root=repo_root)

    model = scene_builder.resolve_model_path(ROBOT_USD_PATH, repo_root)
    stage.add_reference_to_stage.assert_called_once_with(
        str(model), "/World/Robot", variants=list(variant.items())
    )
    message = str(exc.value)
    assert "/World/Robot" in message
    assert "'variant'" in message
    assert "USD" in message
    assert reason in message


class TestRpyToQuat:

    def test_identity(self):
        w, x, y, z = scene_builder.rpy_to_quat([0, 0, 0])
        assert (w, x, y, z) == pytest.approx((1.0, 0.0, 0.0, 0.0))

    def test_yaw_90(self):
        w, x, y, z = scene_builder.rpy_to_quat([0, 0, 90])
        s = math.sqrt(2) / 2
        assert (w, x, y, z) == pytest.approx((s, 0.0, 0.0, s))

    def test_roll_90(self):
        w, x, y, z = scene_builder.rpy_to_quat([90, 0, 0])
        s = math.sqrt(2) / 2
        assert (w, x, y, z) == pytest.approx((s, s, 0.0, 0.0))

    def test_pitch_90(self):
        w, x, y, z = scene_builder.rpy_to_quat([0, 90, 0])
        s = math.sqrt(2) / 2
        assert (w, x, y, z) == pytest.approx((s, 0.0, s, 0.0))

    def test_unit_norm(self):
        w, x, y, z = scene_builder.rpy_to_quat([30, 45, 60])
        norm = math.sqrt(w * w + x * x + y * y + z * z)
        assert norm == pytest.approx(1.0)


@pytest.mark.parametrize(("rpy", "expected"), [
    ([0, 0, 0], (1, 0, 0, 0)),
    ([90, 0, 0], (math.sqrt(0.5), math.sqrt(0.5), 0, 0)),
    ([0, 0, 90], (math.sqrt(0.5), 0, 0, math.sqrt(0.5))),
    ([90, 90, 0], (0.5, 0.5, 0.5, -0.5)),
])
def test_spawn_spec_orientation_is_scalar_first(repo_root, rpy, expected):
    scene = _scene_dict(robot={"pose": {"xyz": [0, 0, 0], "rpy": rpy}})
    assert scene_builder.to_spawn_specs(scene, repo_root)[-1].orientation == pytest.approx(expected)


def _scene_dict(robot=None, objects=None, environment=None):
    base_robot = {
        "model": ROBOT_USD_PATH,
        "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
    }
    if robot:
        base_robot.update(robot)
    scene = {"robot": base_robot}
    if objects is not None:
        scene["objects"] = objects
    if environment is not None:
        scene["environment"] = environment
    return scene


class TestToSpawnSpecs:

    @pytest.mark.parametrize("overrides", [
        {},
        {"size": [50, 50, 0.1]},
        {"usd_path": "  "},
        {"usd_path": None},
    ])
    def test_ground_requires_usd(self, repo_root, overrides):
        scene = _scene_dict(environment={
            "ground_plane": True,
            "ground_overrides": overrides,
        })
        message = r"ground_overrides\.usd_path.*USD.*model source's env/room/ground"
        with pytest.raises(ValueError, match=message):
            scene_builder.to_spawn_specs(scene, repo_root)

    def test_load_scene_rejects_ground_without_usd(self, tmp_path):
        scene = _scene_dict(environment={"ground_plane": True})
        path = tmp_path / "scene.yaml"
        path.write_text(yaml.safe_dump(scene))
        with pytest.raises(ValueError, match=r"ground_overrides\.usd_path.*USD.*model source's env/room/ground"):
            scene_builder.load_scene(path, tmp_path)

    def test_ground_usd_not_found(self, repo_root, model_root):
        scene = _scene_dict(environment={
            "ground_plane": True,
            "ground_overrides": {"usd_path": "missing-ground.usd"},
        })
        with pytest.raises(FileNotFoundError, match=r"missing-ground\.usd") as error:
            scene_builder.to_spawn_specs(scene, repo_root)
        assert f"searched: {model_root}" in str(error.value)

    @pytest.mark.parametrize("url", [
        "https://example.com/Isaac/Environments/Grid/default_environment.usd",
        "http://example.com/ground.usd",
        "omniverse://localhost/NVIDIA/Assets/ground.usd",
    ])
    def test_ground_remote_url_kept_verbatim(self, repo_root, url):
        scene = _scene_dict(environment={
            "ground_plane": True,
            "ground_overrides": {"usd_path": url},
        })
        specs = scene_builder.to_spawn_specs(scene, repo_root)
        ground = next(s for s in specs if s.kind == "ground_plane")
        assert ground.kwargs["usd_path"] == url

    def test_ground_package_uri_still_resolved(self, repo_root, model_root):
        pkg_dir = model_root / "pkg"
        pkg_dir.mkdir()
        (pkg_dir / "ground.usd").write_text("#usda 1.0")
        (pkg_dir / "package.xml").write_text("<package><name>pkg</name></package>")
        scene = _scene_dict(environment={
            "ground_plane": True,
            "ground_overrides": {"usd_path": "package://pkg/ground.usd"},
        })
        specs = scene_builder.to_spawn_specs(scene, repo_root)
        ground = next(s for s in specs if s.kind == "ground_plane")
        assert ground.kwargs["usd_path"] == str(model_root / "pkg" / "ground.usd")

    @pytest.mark.parametrize("variant", ["Mesh=low", {"Mesh": 1}, {1: "low"}])
    def test_variant_error_for_invalid_mapping(self, variant, repo_root):
        scene = _scene_dict(robot={"variant": variant})
        with pytest.raises(ValueError, match=r"/World/Robot.*'variant'.*mapping"):
            scene_builder.to_spawn_specs(scene, repo_root)

    def test_default_environment_emits_light_only(self, repo_root):
        specs = scene_builder.to_spawn_specs(_scene_dict(), repo_root)
        kinds = [s.kind for s in specs]
        assert "ground_plane" not in kinds
        assert kinds[0] == "distant_light"

    def test_ground_plane_spec(self, repo_root, model_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(environment=GROUND_ENVIRONMENT), repo_root
        )
        ground = next(s for s in specs if s.kind == "ground_plane")
        assert ground.prim_path == "/World/ground"
        assert ground.kwargs["usd_path"] == str(model_root / "ground.usd")
        assert ground.mobility is None

    def test_default_light_when_absent(self, repo_root):
        specs = scene_builder.to_spawn_specs(_scene_dict(), repo_root)
        light = next(s for s in specs if s.kind == "distant_light")
        assert light.prim_path == "/World/light"
        assert light.kwargs.get("intensity") == 3000.0

    def test_curated_light_fields(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                environment={
                    "light": {
                        "intensity": 1500.0,
                        "color": [0.5, 0.5, 0.5],
                        "angle": 0.3,
                    }
                }
            ),
            repo_root,
        )
        light = next(s for s in specs if s.kind == "distant_light")
        assert light.kwargs["intensity"] == 1500.0
        assert light.kwargs["color"] == [0.5, 0.5, 0.5]
        assert light.kwargs["angle"] == 0.3

    def test_emits_specs_in_order(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                environment=GROUND_ENVIRONMENT,
                objects=[
                    {
                        "model": "object/pallet/pallet.usd",
                        "pose": {"xyz": [1, 0, 0], "rpy": [0, 0, 0]},
                    }
                ],
            ),
            repo_root,
        )
        kinds = [s.kind for s in specs]
        assert kinds == ["ground_plane", "distant_light", "usd", "usd"]

    def test_robot_usd_spec(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(robot={"pose": {"xyz": [1.0, 2.0, 3.0], "rpy": [0, 0, 0]}}),
            repo_root,
        )
        robot = next(s for s in specs if s.prim_path == "/World/Robot")
        assert robot.kind == "usd"
        assert robot.kwargs["usd_path"].endswith(ROBOT_USD_PATH)
        assert robot.translation == pytest.approx((1.0, 2.0, 3.0))
        assert robot.orientation == pytest.approx((1.0, 0.0, 0.0, 0.0))
        assert robot.mobility is None

    def test_object_usd_spec_translation_and_path(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                objects=[
                    {
                        "model": f"object/pallet/{filename}",
                        "pose": {"xyz": [3.0, 0.5, 0.8], "rpy": [0, 0, 0]},
                        "mobility": "dynamic",
                    }
                    for filename in OBJECT_FILENAMES
                ]
            ),
            repo_root,
        )
        objects = [s for s in specs if s.prim_path.startswith("/World/Objects/")]
        assert [obj.prim_path for obj in objects] == [
            "/World/Objects/pallet_0_0",
            "/World/Objects/robot_arm_v1_1_0",
            "/World/Objects/_3d_box_2_0",
        ]
        for obj, filename in zip(objects, OBJECT_FILENAMES):
            assert Path(obj.kwargs["usd_path"]).name == filename
            assert obj.translation == pytest.approx((3.0, 0.5, 0.8))
            assert obj.mobility == "dynamic"

        sdf = pytest.importorskip("pxr.Sdf")
        for obj in objects:
            assert sdf.Path.IsValidPathString(obj.prim_path)

    def test_object_static_mobility(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                objects=[
                    {
                        "model": "object/pallet/pallet.usd",
                        "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
                        "mobility": "static",
                    }
                ]
            ),
            repo_root,
        )
        obj = next(
            s for s in specs if s.prim_path.startswith("/World/Objects/")
        )
        assert obj.mobility == "static"

    def test_object_rpy_to_orientation(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                objects=[
                    {
                        "model": "object/pallet/pallet.usd",
                        "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 90]},
                    }
                ]
            ),
            repo_root,
        )
        obj = next(
            s for s in specs if s.prim_path.startswith("/World/Objects/")
        )
        s = math.sqrt(2) / 2
        assert obj.orientation == pytest.approx((s, 0.0, 0.0, s))

    def test_instance_expansion_flows_through(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                objects=[
                    {
                        "model": "object/pallet/pallet.usd",
                        "pose": {"xyz": [3.0, 1.0, 0.8], "rpy": [0, 0, 0]},
                        "count": 3,
                        "spacing": [0, 0.2, 0],
                        "mobility": "dynamic",
                    }
                ]
            ),
            repo_root,
        )
        objs = [
            s for s in specs if s.prim_path.startswith("/World/Objects/")
        ]
        assert len(objs) == 3
        assert objs[0].prim_path == "/World/Objects/pallet_0_0"
        assert objs[2].prim_path == "/World/Objects/pallet_0_2"
        assert objs[1].translation == pytest.approx((3.0, 1.2, 0.8))
        assert objs[2].translation == pytest.approx((3.0, 1.4, 0.8))
        assert all(o.mobility == "dynamic" for o in objs)

    def test_spawn_overrides_spread_onto_kwargs(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                robot={
                    "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
                    "spawn_overrides": {"scales": (2.0, 2.0, 2.0)},
                }
            ),
            repo_root,
        )
        robot = next(s for s in specs if s.prim_path == "/World/Robot")
        assert robot.kwargs["scales"] == (2.0, 2.0, 2.0)

    def test_spawn_overrides_reject_unknown_options(self, repo_root):
        scene = _scene_dict(robot={"spawn_overrides": {"usd_path": "/override/path.usd"}})
        with pytest.raises(ValueError, match="Unsupported usd spawn override: usd_path"):
            scene_builder.to_spawn_specs(scene, repo_root)

    def test_variant_carried_as_variants_kwarg(self, repo_root):
        specs = scene_builder.to_spawn_specs(
            _scene_dict(
                objects=[
                    {
                        "model": "object/pallet/pallet.usd",
                        "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
                        "variant": {"shape": "tall", "mesh": "simple"},
                    }
                ]
            ),
            repo_root,
        )
        obj = next(
            s for s in specs if s.prim_path.startswith("/World/Objects/")
        )
        assert obj.kwargs["variants"] == [("shape", "tall"), ("mesh", "simple")]

    def test_specs_are_json_serializable(self, repo_root):
        import json

        specs = scene_builder.to_spawn_specs(
            _scene_dict(environment=GROUND_ENVIRONMENT), repo_root
        )
        json.dumps([list(s) for s in specs])


@pytest.mark.parametrize("key", [
    "rigid_props", "mass_props", "collision_props", "physics_material",
    "physics_material_path",
])
@pytest.mark.parametrize("entry", ["robot", "object", "light", "ground"])
def test_spawn_overrides_reject_asset_physics(repo_root, key, entry):
    overrides = {key: {}}
    scene = _scene_dict(environment={})
    if entry == "robot":
        scene["robot"]["spawn_overrides"] = overrides
    elif entry == "object":
        scene["objects"] = [{
            "model": "object/pallet/pallet.usd",
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
            "spawn_overrides": overrides,
        }]
    elif entry == "light":
        scene["environment"]["light"] = {"spawn_overrides": overrides}
    else:
        scene["environment"].update(
            ground_plane=True, ground_overrides={"usd_path": "ground.usd", **overrides}
        )

    with pytest.raises(ValueError, match=f"{key}: {PHYSICS_GUIDANCE}"):
        scene_builder.to_spawn_specs(scene, repo_root)


def test_scene_runtime_uses_experimental_api(repo_root):
    root = Path(scene_builder.__file__).parent
    for filename in ("scene.py", "usd_model.py"):
        assert "isaaclab" not in (root / filename).read_text()
        assert "isaacsim.core.experimental" in (root / filename).read_text()


def test_load_scene_rejects_asset_physics_before_resolving_models(repo_root, tmp_path):
    path = tmp_path / "invalid.yaml"
    scene = _scene_dict(robot={
        "model": "unavailable.usd",
        "spawn_overrides": {"physics_material": None},
    })
    path.write_text(yaml.safe_dump(scene))
    with pytest.raises(ValueError, match=f"physics_material: {PHYSICS_GUIDANCE}"):
        scene_builder.load_scene(path, repo_root)


@pytest.mark.parametrize("fields", [
    pytest.param({"material": "paint.yaml"}, id="material"),
    pytest.param({"materials": {}}, id="materials"),
    pytest.param({"visual_material": None}, id="visual-material"),
    pytest.param({"visual_material_diffuse": [1, 0, 0]}, id="visual-material-diffuse"),
])
def test_load_scene_rejects_object_material_before_resolving_models(tmp_path, fields):
    scene = _scene_dict(robot={"model": "missing-robot.usd"})
    scene["objects"] = [{
        "model": "missing-object.usd",
        "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        **fields,
    }]
    path = tmp_path / "scene.yaml"
    path.write_text(yaml.safe_dump(scene))
    with pytest.raises(ValueError, match=f"{next(iter(fields))}: {MATERIAL_GUIDANCE}"):
        scene_builder.load_scene(path, tmp_path)


@pytest.mark.parametrize("field", [
    "robot.material",
    "robot.visual_material",
    "environment.material",
    "environment.light.material",
    "material",
])
def test_load_scene_rejects_scene_material_before_resolving_models(tmp_path, field):
    scene = _scene_dict(robot={"model": "missing-robot.usd"}, environment={"light": {}})
    *sections, key = field.split(".")
    target = scene
    for section in sections:
        target = target[section]
    target[key] = None

    path = tmp_path / "scene.yaml"
    path.write_text(yaml.safe_dump(scene))
    with pytest.raises(ValueError, match=f"{key}: {MATERIAL_GUIDANCE}"):
        scene_builder.load_scene(path, tmp_path)


@pytest.mark.parametrize(("section", "key"), [
    ("object", "visual_material"),
    ("light", "material_path"),
    ("ground", "visual_material_diffuse"),
])
def test_load_scene_rejects_material_overrides_before_resolving_models(repo_root, section, key):
    overrides = {key: None}
    scene = _scene_dict(robot={"model": "missing-robot.usd"})
    if section == "object":
        scene["objects"] = [dict(scene["robot"], spawn_overrides=overrides)]
    elif section == "light":
        scene["environment"] = {"light": {"spawn_overrides": overrides}}
    else:
        scene["environment"] = {
            "ground_plane": True,
            "ground_overrides": {"usd_path": "ground.usd", **overrides},
        }

    path = repo_root / "scene.yaml"
    path.write_text(yaml.safe_dump(scene))
    with pytest.raises(ValueError, match=f"{key}: {MATERIAL_GUIDANCE}"):
        scene_builder.load_scene(path, repo_root)


def test_load_scene_distinguishes_physics_and_material_overrides(tmp_path):
    path = tmp_path / "scene.yaml"
    for key, guidance in (
        ("physics_material", PHYSICS_GUIDANCE),
        ("material", MATERIAL_GUIDANCE),
    ):
        scene = _scene_dict(robot={"model": "missing.usd", "spawn_overrides": {key: None}})
        path.write_text(yaml.safe_dump(scene))
        with pytest.raises(ValueError, match=f"{key}: {guidance}"):
            scene_builder.load_scene(path, tmp_path)


def test_generate_instances_drops_material_and_preserves_structural_variant():
    entry = {
        "model": "crate.usd",
        "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        "count": 2,
        "variant": {"shape": "tall"},
        "material": "paint.yaml",
    }
    instances = scene_builder.generate_instances(entry)
    assert len(instances) == 2
    for instance in instances:
        assert "material" not in instance
        assert instance["variant"] == {"shape": "tall"}


class TestStaticMobilityRigidBody:
    def test_static_override_disables_authored_rigid_body_on_root_and_children(self):
        from pxr import Usd, UsdGeom, UsdPhysics

        from isaac_devkit.scene import _disable_rigid_bodies

        stage = Usd.Stage.CreateInMemory()
        root = UsdGeom.Xform.Define(stage, "/World/Objects/box").GetPrim()
        child = UsdGeom.Cube.Define(stage, "/World/Objects/box/body").GetPrim()
        for prim in (root, child):
            UsdPhysics.RigidBodyAPI.Apply(prim)
            assert UsdPhysics.RigidBodyAPI(prim).GetRigidBodyEnabledAttr().Get() is True

        _disable_rigid_bodies(root)

        for prim in (root, child):
            assert UsdPhysics.RigidBodyAPI(prim).GetRigidBodyEnabledAttr().Get() is False

    def test_prim_without_rigid_body_is_left_untouched(self):
        from pxr import Usd, UsdGeom, UsdPhysics

        from isaac_devkit.scene import _disable_rigid_bodies

        stage = Usd.Stage.CreateInMemory()
        root = UsdGeom.Xform.Define(stage, "/World/Objects/box").GetPrim()

        _disable_rigid_bodies(root)

        assert not root.HasAPI(UsdPhysics.RigidBodyAPI)
        assert "PhysicsRigidBodyAPI" not in root.GetAppliedSchemas()
