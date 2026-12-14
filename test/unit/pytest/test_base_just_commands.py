# Not covered in hosted pytest:
# - "just docker setup apply" needs the config generator's Docker image.
#   Lifecycle previews use the configured checkout and leave Isaac's hooks in place.
# - The README installers download a binary. Offline tests check both pipelines
#   and execute the version command they pass to the installer.

import json
import re
import shlex
import subprocess
from pathlib import Path

import pytest

from test_first_launch_docs import JUST_INSTALL_CURL, JUST_INSTALL_WGET, shell_lines
from test_isaac_just_commands import ROOT, just, listed_recipes

pytestmark = pytest.mark.core


@pytest.mark.parametrize("module", ["docker", "base", "template"])
@pytest.mark.parametrize("lang", ["en", "zh-TW"])
def test_module_help(module, lang, monkeypatch):
    monkeypatch.setenv("SETUP_LANG", "en")
    args = () if lang == "en" else ("--lang", lang)
    result = just(ROOT, module, "help", *args)
    assert result.returncode == 0, result.stderr
    if args:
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


@pytest.mark.parametrize(("args", "compose_args"), [
    (("exec", "-t", "devel", "--dry-run", "echo", "two words"),
     ["exec", "devel", "echo", "two words"]),
    (("stop", "--dry-run"), ["down", "--remove-orphans"]),
    (("run", "--dry-run", "-t", "headless"), ["up", "headless"]),
], ids=["exec", "stop", "run"])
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


def test_base_completions_requires_action():
    result = just(ROOT, "base", "completions")
    assert result.returncode != 0
    assert "missing action" in result.stderr


def test_bash_completions_install_and_uninstall(tmp_path, monkeypatch):
    loader_path = Path(".local/share/bash-completion/completions/just")
    real_home = Path.home()
    real_files = [real_home / name for name in (loader_path, ".bashrc", ".bash_profile", ".profile")]

    def real_home_state():
        return {p: p.stat().st_mtime_ns for p in real_files if p.exists()}

    original = real_home_state()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    rc = home / ".bashrc"
    rc.write_text("# existing user settings\n")
    loader = home / loader_path
    for action in ("install", "uninstall"):
        result = just(ROOT, "base", "completions", action, "--shell", "bash")
        assert result.returncode == 0, result.stderr
        assert real_home_state() == original
        files = {p for p in home.rglob("*") if p.is_file()}
        assert files == ({rc, loader} if action == "install" else {rc})
        assert rc.read_text() == "# existing user settings\n"
        if action == "install":
            assert "JUST_COMPLETE=bash just" in loader.read_text()


@pytest.mark.parametrize(("args", "status", "diagnostic"), [
    (("Bad/Name",), 2, "invalid group name"),
    ((), 1, "got 0 positional arguments but takes 1"),
], ids=["invalid-name", "missing-name"])
def test_template_new_argument_errors(configured_checkout, args, status, diagnostic):
    result = just(configured_checkout, "template", "new", *args)
    assert result.returncode == status, result.stderr
    assert diagnostic in result.stderr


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
