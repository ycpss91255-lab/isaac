import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "test/fixtures/config"
BASE = Path("config/isaac/config.toml")
LOCAL = Path("config/isaac/config.local.toml")
ENGINE_CHOICES = ("newton", "physx")
SEARCH_PATH_RULE = ("list", "non-empty", "strings")
EXTRA_ARGS_RULE = ("list", "strings")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "checkout"
    (root / BASE.parent).mkdir(parents=True)
    shutil.copyfile(FIXTURES / "defaults.toml", root / BASE)
    (root / "assets").mkdir()
    (root / "shared robots").mkdir()
    shutil.copytree(ROOT / "framework/isaac_devkit", root / "framework/isaac_devkit")
    return root


@pytest.fixture
def config(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "framework"))
    from isaac_devkit import config

    return config


def cli(repo, key, *options, environ=None):
    env = {**os.environ, "PYTHONPATH": str(repo / "framework")}
    env.pop("ISAAC_CONFIG", None)
    env.update(environ or {})
    return subprocess.run(
        [sys.executable, "-m", "isaac_devkit.config", "get", key, *options],
        cwd=repo.parent, env=env, capture_output=True, text=True, check=False,
    )


def assert_config_error(repo, config, path, key, received, allowed, *, query=None, options=()):
    result = cli(repo, query or key, *options)
    assert result.returncode != 0
    assert result.stdout == ""
    with pytest.raises(config.ConfigError) as error:
        config.load_config(argv=options, environ={}, repo_root=repo)
    message = str(error.value)
    assert message in result.stderr
    assert str(path) in message
    details = message.replace(str(path), "")
    assert re.search(rf"(?<![\w.]){re.escape(key)}(?![\w.])", details)
    assert any(fragment in details for fragment in received), message
    for choice in allowed:
        assert choice in details, message


def assert_invalid_local_value(repo, config, key, value, allowed):
    section, field = key.split(".")
    literal = json.dumps(value)
    if isinstance(value, dict):
        literal = "{" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in value.items()) + "}"
    path = repo / LOCAL
    path.write_text(f"[{section}]\n{field} = {literal}\n")
    assert_config_error(repo, config, path, key, (repr(value), json.dumps(value), literal), allowed)


class TestPhysicsEngine:
    @pytest.mark.parametrize("engine", ["newton", "physx"])
    def test_physics_engine_accepts_supported_values(self, repo, engine):
        (repo / LOCAL).write_text(f"[physics]\nengine = '{engine}'\n")
        result = cli(repo, "physics.engine")
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == [engine]

    @pytest.mark.parametrize("value", ["bullet", "", "NEWTON", 42, True, ["newton"]])
    def test_physics_engine_rejects_invalid_values(self, repo, config, value):
        assert_invalid_local_value(repo, config, "physics.engine", value, ENGINE_CHOICES)


class TestModelsSearchPath:
    @pytest.mark.parametrize("entries", [
        [], ["assets"], ["{absolute}"], ["shared robots"], ["shared robots", "{absolute}", "assets"],
    ], ids=["empty", "relative", "absolute", "spaces", "ordered"])
    def test_models_search_path_preserves_entries_and_resolves_roots(self, repo, config, monkeypatch, entries):
        external = repo.parent / "external"
        external.mkdir()
        directories = {
            "assets": repo / "assets",
            "shared robots": repo / "shared robots",
            "{absolute}": external,
        }
        paths = [entry.format(absolute=external) for entry in entries]
        (repo / LOCAL).write_text(f"[models]\nsearch_path = {json.dumps(paths)}\n")
        monkeypatch.chdir(repo.parent)
        result = cli(repo, "models.search_path")
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == paths
        assert "[config] warning:" not in result.stderr
        settings = config.load_config(argv=[], environ={}, repo_root=repo)
        assert settings.model_roots(repo) == [directories[entry] for entry in entries]

    @pytest.mark.parametrize("value", [
        ["assets", ""], [""], "one", {"root": "assets"}, ["one", 2], [False],
    ])
    def test_models_search_path_rejects_invalid_values(self, repo, config, value):
        assert_invalid_local_value(repo, config, "models.search_path", value, SEARCH_PATH_RULE)

    @pytest.mark.parametrize("absolute", [False, True], ids=["relative", "absolute"])
    def test_models_search_path_warns_for_missing_directory(self, repo, config, capsys, absolute):
        missing = str(repo.parent / "missing robots") if absolute else "missing robots"
        (repo / LOCAL).write_text(f"[models]\nsearch_path = {json.dumps(['assets', missing])}\n")
        result = cli(repo, "models.search_path")
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == ["assets", missing]
        settings = config.load_config(argv=[], environ={}, repo_root=repo)
        assert settings.models_search_path == ["assets", missing]
        for stderr in (result.stderr, capsys.readouterr().err):
            warnings = [line for line in stderr.splitlines() if line.startswith("[config] warning:")]
            assert len(warnings) == 1, stderr
            assert warnings[0].startswith("[config] warning: models.search_path entry ")
            assert missing in warnings[0] and "does not exist" in warnings[0]

    def test_models_search_path_reports_searched_roots_for_missing_model(self, repo, monkeypatch):
        monkeypatch.syspath_prepend(str(ROOT / "framework"))
        from isaac_devkit.scene import resolve_model_path

        monkeypatch.delenv("ISAAC_CONFIG", raising=False)
        with pytest.raises(FileNotFoundError) as error:
            resolve_model_path("missing.usda", repo)
        for fragment in ("missing.usda", str(repo / "assets"), str(repo / "shared robots")):
            assert fragment in str(error.value)


class TestKitExtraArgs:
    @pytest.mark.parametrize("tokens", [
        [], [""], ["--enable", "company.extension", "--/app/name=Local Kit"],
    ], ids=["empty-list", "empty-token", "ordered-tokens-with-spaces"])
    def test_kit_extra_args_preserves_tokens(self, repo, tokens):
        (repo / LOCAL).write_text(f"[kit]\nextra_args = {json.dumps(tokens)}\n")
        result = cli(repo, "kit.extra_args")
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == tokens

    @pytest.mark.parametrize("value", ["--flag", 123, ["--flag", 19], [False], [["--nested"]]])
    def test_kit_extra_args_rejects_invalid_values(self, repo, config, value):
        assert_invalid_local_value(repo, config, "kit.extra_args", value, EXTRA_ARGS_RULE)


@pytest.mark.parametrize("options", [[], ["--config", "my file.toml"], ["--config=my file.toml"]])
def test_parse_config_arg_preserves_other_arguments(config, options):
    args = ["scene.usda", "--configurable", *options, "--ground", "two words"]
    path, rest = config.parse_config_arg(args)
    assert (str(path) if path is not None else None) == ("my file.toml" if options else None)
    assert rest == ["scene.usda", "--configurable", "--ground", "two words"]


def test_load_merges_local_values_and_preserves_other_sections(repo, config):
    shutil.copyfile(FIXTURES / "local.toml", repo / LOCAL)
    settings = config.load_config(argv=[], environ={}, repo_root=repo)
    assert settings.physics_engine == "newton"
    assert settings.models_search_path == ["assets", "shared robots"]
    assert settings.kit_extra_args == ["--enable", "company.extension", "--/app/name=Local Kit"]


@pytest.mark.parametrize("source", ["environment", "argument", "equals"])
def test_override_uses_only_base_and_selected_file(repo, source):
    (repo / LOCAL).write_text("invalid toml!")
    override = repo / "chosen config.toml"
    (repo / "chosen").mkdir()
    override.write_text("[models]\nsearch_path = ['chosen']\n")
    environ = {"ISAAC_CONFIG": override.name}
    argv = []
    if source != "environment":
        environment_file = repo / "environment override.toml"
        environment_file.write_text("[physics]\nengine = 'newton'\n")
        environ["ISAAC_CONFIG"] = environment_file.name
        argv = ["--config", override.name] if source == "argument" else [f"--config={override.name}"]
    for key, expected in [
        ("physics.engine", ["physx"]),
        ("models.search_path", ["chosen"]),
        ("kit.extra_args", ["--/app/name=Test Kit"]),
    ]:
        result = cli(repo, key, *argv, environ=environ)
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == expected
        assert result.stderr.splitlines() == [f"[config] read: {repo / BASE}, {override}"]


def test_load_with_implicit_argv_and_environ(repo, config, monkeypatch):
    shutil.copyfile(FIXTURES / "local.toml", repo / "selected.toml")
    monkeypatch.setattr(sys, "argv", ["driver.py", "--config=selected.toml"])
    monkeypatch.setenv("ISAAC_CONFIG", "missing.toml")
    assert config.load_config(repo_root=repo).physics_engine == "newton"


@pytest.mark.parametrize("with_local", [False, True])
def test_each_load_reports_files(repo, config, capsys, with_local):
    expected = f"[config] read: {repo / BASE}"
    if with_local:
        shutil.copyfile(FIXTURES / "local.toml", repo / LOCAL)
        expected += f", {repo / LOCAL}"

    for _ in range(2):
        config.load_config(argv=[], environ={}, repo_root=repo)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.splitlines() == [expected]


@pytest.mark.parametrize("layer", [None, LOCAL, Path("override.toml")])
def test_load_leaves_files_intact(repo, config, layer):
    if layer:
        shutil.copyfile(FIXTURES / "local.toml", repo / layer)
    argv = ["--config", str(layer)] if layer and layer != LOCAL else []

    def snapshot():
        return {
            p.relative_to(repo): (p.read_bytes() if p.is_file() else None, p.stat().st_mtime_ns)
            for p in repo.rglob("*")
        }

    before = snapshot()
    config.load_config(argv=argv, environ={}, repo_root=repo)
    assert snapshot() == before


@pytest.mark.parametrize("field,rule", [
    ("physics.engine", ENGINE_CHOICES), ("models.search_path", SEARCH_PATH_RULE),
    ("kit.extra_args", EXTRA_ARGS_RULE),
])
def test_missing_key_has_no_builtin_default(repo, config, field, rule):
    base = repo / BASE
    key = field.split(".")[1]
    lines = base.read_text().splitlines(keepends=True)
    base.write_text("".join(line for line in lines if not line.startswith(key)))
    assert_config_error(repo, config, base, field, ("missing",), rule)


def test_empty_base_reports_missing_key(repo, config):
    base = repo / BASE
    base.write_text("")
    result = cli(repo, "physics.engine")
    assert result.returncode != 0
    assert result.stdout == ""
    with pytest.raises(config.ConfigError) as error:
        config.load_config(argv=[], environ={}, repo_root=repo)
    message = str(error.value)
    assert message in result.stderr
    assert str(base) in message
    assert "missing" in message.replace(str(base), "")
    assert any(key in message and all(word in message for word in rule) for key, rule in (
        ("physics.engine", ENGINE_CHOICES), ("models.search_path", SEARCH_PATH_RULE),
        ("kit.extra_args", EXTRA_ARGS_RULE),
    ))


@pytest.mark.parametrize("source", ["argument", "environment"])
def test_missing_override_reports_path(repo, config, source):
    shutil.copyfile(FIXTURES / "local.toml", repo / LOCAL)
    missing = "missing file.toml"
    argv = ["--config=" + missing] if source == "argument" else []
    environ = {"ISAAC_CONFIG": missing if source == "environment" else str(repo / LOCAL)}
    result = cli(repo, "physics.engine", *argv, environ=environ)
    assert result.returncode != 0
    assert result.stdout == ""
    with pytest.raises(config.ConfigError) as error:
        config.load_config(argv=argv, environ=environ, repo_root=repo)
    assert str(repo / missing) in str(error.value)
    assert str(error.value) in result.stderr
    assert not (repo / missing).exists()


@pytest.mark.parametrize("content,key,received,allowed,query", [
    ("[physcis]\nengine='physx'", "physcis", ("physx",), ("physics", "models", "kit"), "physics.engine"),
    ("[kit]\nother=['--x']", "kit.other", ("--x",), ("extra_args",), "kit.extra_args"),
    ("[physics]\nengin='physx'", "physics.engin", ("physx",), ("engine",), "physics.engine"),
    ("physics=false", "physics", ("false", "False"), ("table",), "physics.engine"),
    ("[physics]\nengine='newton'\nengine='physx'", "physics.engine", ("'physx'", '"physx"'),
     ("unique", *ENGINE_CHOICES), "physics.engine"),
    ("[kit]\nextra_args=[\n  nope,\n]", "kit.extra_args", ("nope",), ("TOML", *EXTRA_ARGS_RULE), "kit.extra_args"),
    ("[kit]\nextra_args=oops", "kit.extra_args", ("oops",), ("TOML", *EXTRA_ARGS_RULE), "kit.extra_args"),
])
def test_invalid_config_diagnostics(repo, config, content, key, received, allowed, query):
    path = repo / "bad override.toml"
    path.write_text(content)
    assert_config_error(repo, config, path, key, received, allowed, query=query, options=["--config", str(path)])


@pytest.mark.parametrize("source", ["local", "argument"])
def test_empty_file_inherits_defaults(repo, config, source):
    local = source == "local"
    path = repo / (LOCAL if local else "empty.toml")
    path.touch()
    settings = config.load_config(argv=[] if local else ["--config", str(path)], environ={}, repo_root=repo)
    assert settings.physics_engine == "physx"
    assert settings.models_search_path == ["assets", "shared robots"]
    assert settings.kit_extra_args == ["--/app/name=Test Kit"]
    with pytest.raises(FrozenInstanceError):
        settings.physics_engine = "newton"


def test_invalid_base_cannot_be_masked(repo, config):
    path = repo / BASE
    path.write_text(path.read_text().replace('"physx"', '"bad"'))
    (repo / LOCAL).write_text("[physics]\nengine='newton'")
    assert_config_error(repo, config, path, "physics.engine", ("bad",), ENGINE_CHOICES)


@pytest.mark.parametrize("option", ["--config", "--config="])
def test_missing_config_argument(repo, config, option):
    with pytest.raises(config.ConfigError, match="file path"):
        config.parse_config_arg([option])
    assert cli(repo, "physics.engine", option).returncode != 0


def test_unknown_query(repo):
    result = cli(repo, "models.path")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "models.path" in result.stderr and "models.search_path" in result.stderr
