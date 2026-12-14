"""Hosted checks for the user commands exercised by the GPU acceptance job."""

import importlib.util
import re
import shlex
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.headless

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = "script/ci/headless_just_commands.sh"
_DRIVER = "test/fixtures/headless_just_driver.py"
_HTTP_FIXTURE = Path("test/fixtures/readme-models/sample rig.usda")
_PROJECT_LABEL = "label=com.docker.compose.project="
_JUST_LINE = re.compile(
    r"^(?:[ \t]*(?:if[ \t]+(?:![ \t]+)?)?|[^#\n]*?[ \t]--[ \t]+)"
    r'''(just(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|[^\s#;|&<>"']+))*?)'''
    r"(?=[ \t]*(?:[0-9]*[<>]|[#;|&]|$))",
    re.MULTILINE,
)


def _read(path):
    return (_ROOT / path).read_text(encoding="utf-8")


def _script():
    assert (_ROOT / _SCRIPT).is_file(), f"Missing CI acceptance script: {_SCRIPT}"
    return _read(_SCRIPT)


def _commands(source):
    """Read shell commands directly or after a runner's `--` separator."""
    return set(_JUST_LINE.findall(source.replace("\\\n", " ")))


def _job_for_script():
    jobs = yaml.safe_load(_read(".github/workflows/main.yaml"))["jobs"]
    for name, job in jobs.items():
        args = shlex.split(job.get("with", {}).get("run-script", ""))
        if not args:
            continue
        entry = args[1] if args[0] == "bash" and len(args) > 1 else args[0]
        entry = entry.removeprefix("./")
        if entry == _SCRIPT:
            return jobs, name, _read(entry)
        if (_ROOT / entry).is_file() and entry.endswith(".sh"):
            source = _read(entry)
            if re.search(rf"(?m)^[ \t]*(?:bash|source) (?:\./)?{re.escape(_SCRIPT)}\b", source):
                return jobs, name, source
    pytest.fail(f"No main workflow job runs {_SCRIPT}")


def test_the_ci_script_launches_scenes_through_just():
    source = _script()
    assert any(command.startswith("just run scene ") for command in _commands(source))
    assert not re.search(r"(?m)^[ \t]*[^#\s].*\brun_scene\.py\b", source)


def test_remote_scene_loads_the_http_fixture_and_plays():
    source = _script()
    assert _read(_HTTP_FIXTURE).startswith("#usda 1.0\n")
    assert re.search(r"(?m)^[ \t]*python3? -m http\.server\b", source)
    assert str(_HTTP_FIXTURE.parent) in source
    assert re.search(r'(?m)^[ \t]*remote_url="http://(?:127\.0\.0\.1|localhost):', source)
    assert "sample%20rig.usda" in source
    assert 'just run scene "$remote_url"' in _commands(source)
    assert "usd=$remote_url " in source
    assert "defaultPrim=/MountedFixture " in source
    assert "playing=True" in source


def test_unreachable_remote_scene_reports_the_url_it_could_not_open():
    source = _script().replace("\\\n", " ")
    assert re.search(
        r'(?m)^[ \t]*unreachable_url="(?:http://(?:127\.0\.0\.1|localhost):|\$\{?remote_url)',
        source,
    )
    assert 'just run scene "$unreachable_url"' in _commands(source)
    assert re.search(r"(?m)^[ \t]*grep\b[^\n]*open_stage failed for \$unreachable_url", source)


def test_custom_driver_reports_the_usd_it_receives():
    source = _script()
    assert f'just run scene "$usd" --driver {_DRIVER}' in _commands(source)
    fixture = _ROOT / _DRIVER
    assert fixture.is_file(), f"Missing custom driver fixture: {_DRIVER}"
    driver = _read(_DRIVER)
    assert "[headless_just_driver]" in driver and "self.USD" in driver
    assert "[headless_just_driver] usd=$usd" in source


def test_scene_without_a_headless_container_reports_the_service_is_not_running():
    source = _script().replace("\\\n", " ")
    failure = re.search(
        r'(?m)^[ \t]*if just run scene "\$usd"[^\n]*; then\n'
        r'(?P<success>.*?)^[ \t]*fi\b',
        source,
        re.DOTALL,
    )
    assert failure, "The no-container case must reject a successful scene command"
    assert re.search(r"\b(?:exit|return) [1-9][0-9]*\b", failure["success"])
    assert re.search(
        r'(?m)^[ \t]*\[\[ -z "\$\(docker ps\b'
        rf'(?=[^\n]*{re.escape(_PROJECT_LABEL)}\$project)'
        r'[^\n]*label=com\.docker\.compose\.service=headless',
        source[:failure.start()],
    ), "Verify that the headless service is absent before testing the error"
    assert re.search(
        r"(?m)^[ \t]*grep\b[^\n]*Service 'headless'[^\n]*is not running",
        source[failure.end():],
    )


@pytest.mark.parametrize(
    ("hook", "command"),
    [
        ("pre/build", "just docker build -t stream -vv"),
        ("pre/run", "just docker run -t stream -d -vv"),
        ("post/run", "just docker run -t stream -d -vv"),
        ("pre/stop", "just docker stop -vv"),
        ("post/stop", "just docker stop -vv"),
    ],
    ids=["pre-build", "pre-run", "post-run", "pre-stop", "post-stop"],
)
def test_hook_execution_is_checked_after_the_user_command(hook, command):
    source = _script().replace("\\\n", " ")
    assert command in _commands(source)
    check = rf"(?m)^[ \t]*grep\b[^\n]*\^[^\n]*\+[^\n]*script/hooks/{hook}\\?\.sh\b"
    assert re.search(check, source.split(command, 1)[1]), f"Check the execution trace for {hook}"


def test_stream_viewer_can_be_selected_by_the_project_label():
    source = _script().replace("\\\n", " ")
    assert "just docker run -t stream -d -vv" in _commands(source)
    assert "-owv" in source
    assert re.search(
        rf"(?m)^[^#\n]*docker ps\b(?=[^\n]*{re.escape(_PROJECT_LABEL)}\$project)[^\n]*name=",
        source,
    )


def test_acceptance_job_is_required_by_the_gate():
    jobs, name, _ = _job_for_script()
    assert name in jobs["gate"]["needs"]


def test_acceptance_job_runs_on_headless_changes():
    jobs, name, _ = _job_for_script()
    assert "changes" in jobs[name]["needs"]
    assert "needs.changes.outputs.headless == 'true'" in jobs[name]["if"]
    assert jobs["changes"]["outputs"]["headless"] == "${{ steps.scope.outputs.headless }}"

    spec = importlib.util.spec_from_file_location(
        "changed_groups", _ROOT / "script/ci/changed_groups.py"
    )
    scopes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scopes)
    assert "headless" in scopes.classify(_SCRIPT)


def test_acceptance_project_agrees_with_the_job_reap_filter():
    jobs, name, entry = _job_for_script()
    source = entry + "\n" + _script()
    project = re.search(
        r'(?m)^project="(isaac-readme(?:-[a-z0-9]+)*)-'
        r'\$\{GITHUB_RUN_ID(?::\?)?\}-\$\{GITHUB_RUN_ATTEMPT(?::\?)?\}"$',
        source,
    )
    assert project, "Use a per-run isaac-readme Compose project"
    assert 'just docker setup set --local project.name "$project"' in _commands(source)
    assert jobs[name]["with"]["reap-container-filter"] == (
        f"{_PROJECT_LABEL}{project[1]}-${{{{ github.run_id }}}}-${{{{ github.run_attempt }}}}"
    )


def test_command_list_is_documented_verbatim():
    source = _script()
    commands = _commands(source)
    assert commands, f"No user commands found in {_SCRIPT}"
    section = re.search(
        r"(?ms)^## Headless just command acceptance\b.*?(?=^## |\Z)",
        _read("doc/test/TEST.md"),
    )
    assert section, "Document the acceptance commands in doc/test/TEST.md"
    assert commands == _commands(section[0])
