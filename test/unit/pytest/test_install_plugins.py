"""Exercise build-time plugin installation with local tagged Git repositories."""

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core
INSTALLER = Path(__file__).resolve().parents[3] / "script/docker/install_plugins.py"


@pytest.fixture
def install(tmp_path, monkeypatch):
    """Run the build helper with GitHub shorthand redirected to local fixtures."""
    git_config = tmp_path / "gitconfig"
    git_config.write_text(
        f'[url "{tmp_path.as_uri()}/"]\n'
        '    insteadOf = https://github.com/\n'
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")

    def run(config):
        path = tmp_path / "setup.toml"
        path.write_text(config)
        return subprocess.run(
            [sys.executable, INSTALLER, path, tmp_path / "plugins"],
            check=False,
            capture_output=True,
            text=True,
        )

    return run


def make_plugin(path):
    """Tag the first payload and leave a different payload on the default branch."""
    path.mkdir(parents=True)
    git = ["git", "-C", path, "-c", "user.name=Fixture", "-c", "user.email=f@example.org"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    payload = path / "payload.txt"
    for version in ["release", "newer"]:
        payload.write_text(f"{path.stem} {version}")
        subprocess.run([*git, "add", "payload.txt"], check=True)
        subprocess.run([*git, "commit", "-qm", version], check=True)
        if version == "release":
            subprocess.run([*git, "tag", "v1.0"], check=True)


@pytest.mark.parametrize("config", ['title = "fixture"', "[plugins]"])
def test_empty_config_adds_nothing(install, tmp_path, config):
    result = install(config)
    assert result.returncode == 0, result.stderr
    assert not list((tmp_path / "plugins").glob("*"))


@pytest.mark.parametrize("multiple", [False, True], ids=["single", "multiple"])
def test_install_tagged_payloads(install, tmp_path, multiple):
    make_plugin(tmp_path / "fixtures" / "alpha.git")
    config = '[plugins]\n"fixtures/alpha" = {version = "v1.0"}\n'
    expected = {"alpha": "alpha release"}
    if multiple:
        beta = tmp_path / "beta.git"
        make_plugin(beta)
        config += f'"{beta.as_uri()}" = {{version = "v1.0"}}\n'
        expected["beta"] = "beta release"

    result = install(config)
    assert result.returncode == 0, result.stderr
    assert {
        plugin.name: (plugin / "payload.txt").read_text()
        for plugin in (tmp_path / "plugins").iterdir()
    } == expected


@pytest.mark.parametrize(
    ("name", "settings"),
    [("beta", "{}"), ("beta", '{version = "main"}'), ("absent", '{version = "v1.0"}')],
    ids=["missing-version", "branch-only", "download-failed"],
)
def test_failed_install_names_plugin_and_publishes_nothing(install, tmp_path, name, settings):
    alpha = tmp_path / "alpha.git"
    make_plugin(alpha)
    make_plugin(tmp_path / "beta.git")
    source = (tmp_path / f"{name}.git").as_uri()
    result = install(
        f'[plugins]\n"{alpha.as_uri()}" = {{version = "v1.0"}}\n"{source}" = {settings}'
    )
    assert result.returncode != 0
    assert source in result.stderr
    assert not list((tmp_path / "plugins").glob("*"))
