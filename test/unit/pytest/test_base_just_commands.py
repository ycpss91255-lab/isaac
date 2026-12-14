# The setup readers and local edits use the shipped TOML bridge.
# `just docker setup apply --output DIR` needs Docker to run the config
# generator. In the daemon-free test container it exited 1 with log body
# config_gen_docker_missing because the Docker executable was unavailable.
# The README installers download a binary. Offline tests check both pipelines
# and execute the version command they pass to the installer.

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from test_first_launch_docs import JUST_INSTALL_CURL, JUST_INSTALL_WGET, shell_lines
from test_isaac_just_commands import ROOT, STAGES, just, listed_recipes

pytestmark = pytest.mark.core


@pytest.mark.parametrize("module", ["docker", "base", "template"])
@pytest.mark.parametrize("lang", ["en", "zh-TW", "zh-CN", "ja"])
def test_module_help(module, lang, monkeypatch):
    monkeypatch.setenv("SETUP_LANG", "en")
    result = just(ROOT, module, "help", "--lang", lang)
    assert result.returncode == 0, result.stderr
    if lang != "en":
        english = just(ROOT, module, "help")
        assert english.returncode == 0, english.stderr
        assert result.stdout != english.stdout

    # The default and help recipes are the listing and help entry points.
    listed = listed_recipes(ROOT)[module] - {"default", "help"}
    shown = set(re.findall(rf"^\s*just {module} (\S+)", result.stdout, re.MULTILINE))
    assert listed <= shown


@pytest.mark.parametrize("args", [(), ("--help",)], ids=["bare", "help"])
def test_docker_setup_lists_apply(configured_checkout, args):
    result = just(configured_checkout, "docker", "setup", *args)
    assert result.returncode == 0, result.stderr
    assert re.search(r"^\s+apply\s+\S", result.stdout + result.stderr, re.MULTILINE)


def test_docker_setup_readme_local_overrides(setup_checkout):
    root = setup_checkout
    readme = (ROOT / "README.md").read_text()
    commands = shell_lines(readme) + re.findall(r"`([^`\n]+)`", readme)
    repo_config = (root / "setup.toml").read_bytes()
    for command in (
        'just docker setup add --local volumes.mount "/path/to/models:/models:ro"',
        'just docker setup set --local environment.env_10 "MODEL_PATH=/models"',
        'just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"',
    ):
        assert command in commands
        result = just(root, *shlex.split(command)[1:])
        assert result.returncode == 0, result.stderr

    with (root / "setup.local.toml").open("rb") as file:
        local = tomllib.load(file)
    assert {"source": "/path/to/models", "target": "/models", "mode": "ro"} in local["volumes"]
    assert local["environment"]["env_10"] == "MODEL_PATH=/models"
    assert local["environment"]["env_11"] == "OMNICLIENT_HUB_MODE=disabled"
    assert (root / "setup.toml").read_bytes() == repo_config


def test_docker_setup_list_and_show(setup_checkout):
    root = setup_checkout
    (root / "setup.local.toml").write_text('[environment]\nenv_10 = "MODEL_PATH=/models"\n')
    listed = just(root, "docker", "setup", "list")
    assert listed.returncode == 0, listed.stderr
    assert "[environment]" in listed.stdout.splitlines()
    assert "env_10 = MODEL_PATH=/models" in listed.stdout.splitlines()
    shown = just(root, "docker", "setup", "show", "environment.env_10")
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.strip() == "MODEL_PATH=/models"


def test_docker_setup_show_without_argument(setup_checkout):
    result = just(setup_checkout, "docker", "setup", "show")
    assert result.returncode == 1, result.stderr
    assert "Usage: setup.sh show" in result.stdout + result.stderr


@pytest.fixture
def synced_setup_checkout(setup_checkout):
    root = setup_checkout
    (root / "setup.local.toml").write_text('[environment]\nenv_10 = "MODEL_PATH=/models"\n')
    # _compute_conf_hash hashes the concatenated bytes in _setup_conf_layers order.
    layers = (".base/dist/setup.toml", "setup.toml", "setup.local.toml")
    digest = hashlib.sha256(b"".join((root / layer).read_bytes() for layer in layers))
    with (root / ".env.generated").open("a") as generated:
        generated.write(f"SETUP_CONF_HASH={digest.hexdigest()}\n")
    return root


def test_docker_setup_check_drift_in_sync(synced_setup_checkout):
    result = just(synced_setup_checkout, "docker", "setup", "check-drift")
    assert result.returncode == 0, result.stderr
    assert "env_drift_detected" not in result.stdout + result.stderr


def test_docker_setup_check_drift_after_local_edit(synced_setup_checkout):
    root = synced_setup_checkout
    value = "MODEL_PATH=/updated-models"
    edited = just(root, "docker", "setup", "set", "--local", "environment.env_10", value)
    assert edited.returncode == 0, edited.stderr
    with (root / "setup.local.toml").open("rb") as file:
        assert tomllib.load(file)["environment"]["env_10"] == value

    result = just(root, "docker", "setup", "check-drift")
    assert result.returncode == 1, result.stderr
    assert "env_drift_detected" in result.stdout + result.stderr


@pytest.mark.parametrize(("module", "verb"), [
    ("docker", "build"), ("docker", "run"), ("docker", "exec"), ("docker", "stop"),
    ("base", "init"),
])
def test_short_help(configured_checkout, module, verb, monkeypatch):
    monkeypatch.setenv("SETUP_LANG", "en")
    result = just(configured_checkout, module, verb, "-h")
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert re.search(r"^Usage: .*\b" + verb + r"\.sh\b", output, re.MULTILINE)
    if module == "docker":
        assert "--dry-run" in output
    if verb == "build":
        assert "--no-cache" in output


@pytest.mark.parametrize(("args", "compose_args"), [
    pytest.param(("exec", "-t", "devel", "--dry-run", "echo", "two words"),
                 ["exec", "devel", "echo", "two words"], id="exec"),
    pytest.param(("stop", "--dry-run"), ["down", "--remove-orphans"], id="stop"),
    *[
        pytest.param(("run", "--dry-run", "-t", stage),
                     ["up", "-d", stage] if stage == "devel" else ["up", stage],
                     id=f"run-{stage}")
        for stage in STAGES
    ],
])
def test_docker_dry_run(configured_checkout, docker_calls, args, compose_args):
    result = just(configured_checkout, "docker", *args)
    assert result.returncode == 0, result.stderr
    previews = [shlex.split(line) for line in result.stdout.splitlines()
                if line.startswith("[dry-run] docker compose ")]
    assert any(cmd[-len(compose_args):] == compose_args for cmd in previews), result.stdout
    # Reclaim may query Docker during a stop preview. The previewed Compose
    # operation itself must never reach the executable.
    if docker_calls.exists():
        for line in docker_calls.read_text().splitlines():
            call = json.loads(line)
            assert not (call[0] == "compose" and compose_args[0] in call), call


def test_base_init_repairs_checkout(setup_checkout):
    root = setup_checkout
    for name in (".gitignore", ".dockerignore", ".gitattributes"):
        shutil.copy2(ROOT / name, root / name)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    link = root / "script/run.sh"
    target = link.readlink()
    link.unlink()
    ignore = root / ".gitignore"
    required = {"compose.yaml", "setup.local.toml"}
    lines = ignore.read_text().splitlines()
    assert required <= set(lines)
    ignore.write_text("\n".join(line for line in lines if line not in required) + "\n")

    result = just(root, "base", "init")
    assert result.returncode == 0, result.stderr
    assert link.readlink() == target and link.is_file()
    assert required <= set(ignore.read_text().splitlines())
    before = (ignore.read_bytes(), ignore.stat().st_mtime_ns)

    repeat = just(root, "base", "init")
    assert repeat.returncode == 0, repeat.stderr
    assert link.readlink() == target and link.is_file()
    assert (ignore.read_bytes(), ignore.stat().st_mtime_ns) == before


def test_base_completions_requires_action():
    result = just(ROOT, "base", "completions")
    assert result.returncode != 0
    assert "missing action" in result.stderr


@pytest.mark.parametrize("shell", ["bash", "zsh", "fish", "all"])
def test_completions_install_and_uninstall(tmp_path, monkeypatch, shell):
    loaders = {
        "bash": Path(".local/share/bash-completion/completions/just"),
        "zsh": Path(".local/share/zsh/site-functions/_just"),
        "fish": Path(".config/fish/completions/just.fish"),
    }
    rc_paths = [Path(name) for name in
                (".bashrc", ".bash_profile", ".profile", ".zshrc", ".config/fish/config.fish")]
    real_home = Path.home()
    real_files = [real_home / name for name in (*loaders.values(), *rc_paths)]

    def real_home_state():
        return {p: p.stat().st_mtime_ns for p in real_files if p.exists()}

    original = real_home_state()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    for rc in rc_paths:
        (home / rc).parent.mkdir(parents=True, exist_ok=True)
        (home / rc).write_text("# existing user settings\n")

    selected = set(loaders.values()) if shell == "all" else {loaders[shell]}
    for action in ("install", "uninstall"):
        result = just(ROOT, "base", "completions", action, "--shell", shell)
        assert result.returncode == 0, result.stderr
        assert real_home_state() == original
        files = {p.relative_to(home) for p in home.rglob("*") if p.is_file()}
        assert files == set(rc_paths) | (selected if action == "install" else set())
        for rc in rc_paths:
            assert (home / rc).read_text() == "# existing user settings\n"
        if action == "install":
            for loader in selected:
                assert (home / loader).read_text().strip()
            if loaders["bash"] in selected:
                assert "JUST_COMPLETE=bash just" in (home / loaders["bash"]).read_text()


@pytest.mark.parametrize(("args", "status", "diagnostic"), [
    (("Upper",), 2, "invalid group name"),
    (("bad name",), 2, "invalid group name"),
    (("Bad/Name",), 2, "invalid group name"),
    ((), 1, "got 0 positional arguments but takes 1"),
], ids=["uppercase", "space", "slash", "missing-name"])
def test_template_new_argument_errors(configured_checkout, args, status, diagnostic):
    local = configured_checkout / "script/local"
    before = {p for p in local.iterdir() if p.is_dir()}
    result = just(configured_checkout, "template", "new", *args)
    assert {p for p in local.iterdir() if p.is_dir()} == before
    assert result.returncode == status, result.stderr
    assert diagnostic in result.stderr


def test_template_new_help_creates_no_directory(configured_checkout):
    local = configured_checkout / "script/local"
    before = {p for p in local.iterdir() if p.is_dir()}
    result = just(configured_checkout, "template", "new", "--help")
    assert result.returncode == 0, result.stderr
    assert "Usage: just template new" in result.stdout + result.stderr
    assert {p for p in local.iterdir() if p.is_dir()} == before


def test_template_new_scaffolds_once(configured_checkout):
    root = configured_checkout
    result = just(root, "template", "new", "goodname")
    assert result.returncode == 0, result.stderr
    group = root / "script/local/goodname"
    assert (group / "justfile.goodname").is_file()
    assert (group / "goodname.sh").is_file()
    assert listed_recipes(root)["goodname"]

    (group / "goodname.sh").write_text("# local edits\n")
    registry = root / "script/local/justfile.local"
    registered = registry.read_bytes()
    repeat = just(root, "template", "new", "goodname")
    assert repeat.returncode == 1, repeat.stderr
    assert "already exists" in repeat.stderr
    assert (group / "goodname.sh").read_text() == "# local edits\n"
    assert registry.read_bytes() == registered


@pytest.mark.parametrize("installer", [JUST_INSTALL_CURL, JUST_INSTALL_WGET], ids=["curl", "wget"])
def test_readme_pinned_just_installer(installer):
    commands = shell_lines((ROOT / "README.md").read_text())
    assert installer in commands
    [helper] = re.findall(r'--tag "\$\(([^()]+)\)"', installer)
    version = subprocess.run([helper], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert version.returncode == 0, version.stderr
    assert re.fullmatch(r"\d+\.\d+\.\d+\n?", version.stdout)
