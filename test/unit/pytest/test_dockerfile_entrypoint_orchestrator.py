"""Host-side checks for the base entrypoint and repo bringup script (isaac#249)."""

import json
import re
import shlex
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = REPO_ROOT / "Dockerfile"
BRINGUP = REPO_ROOT / "script/entrypoint.sh"


def _without_comment_lines(path):
    return "\n".join(
        line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")
    )


@pytest.fixture
def instructions():
    stage = None
    result = []
    for line in _without_comment_lines(DOCKERFILE).replace("\\\n", " ").splitlines():
        if not line.strip():
            continue
        directive, args = line.split(maxsplit=1)
        directive = directive.upper()
        if directive == "FROM":
            stage = args.split()[-1]
        result.append((stage, directive, args))
    return result


def test_bringup_contains_no_exec_substring():
    text = BRINGUP.read_text()
    assert re.search(r"\bexec\b", text) is None


def test_bringup_has_no_base_plumbing():
    assert "lib/base" not in _without_comment_lines(BRINGUP)


def test_bringup_has_shebang_and_orchestrator_header():
    lines = BRINGUP.read_text().splitlines()
    assert lines[0].startswith("#!")
    assert any(line.startswith("#") and "NOT THE CONTAINER ENTRYPOINT" in line for line in lines)


def test_only_entrypoint_is_the_devel_orchestrator(instructions):
    entrypoints = [
        (stage, json.loads(args))
        for stage, directive, args in instructions
        if directive == "ENTRYPOINT"
    ]
    assert entrypoints == [("devel", ["/usr/local/lib/base/entrypoint.sh"])]


def test_devel_copies_runtime_before_entrypoint(instructions):
    copies = []
    for stage, directive, args in instructions:
        if stage == "devel":
            if directive == "ENTRYPOINT":
                break
            if directive == "COPY":
                copies.append(shlex.split(args))
    assert ["--chmod=0755", ".base/dist/script/docker/runtime/", "/usr/local/lib/base/"] in copies


def test_devel_chmods_runtime_scripts_after_copy_before_entrypoint(instructions):
    devel = [(directive, args) for stage, directive, args in instructions if stage == "devel"]
    runtime_paths = [".base/dist/script/docker/runtime/", "/usr/local/lib/base/"]
    copy_index = next(
        i
        for i, (directive, args) in enumerate(devel)
        if directive == "COPY" and shlex.split(args)[-2:] == runtime_paths
    )
    entrypoint_index = next(i for i, (op, _) in enumerate(devel) if op == "ENTRYPOINT")
    chmod = re.compile(r"(?:^|&&|;)\s*chmod\s+0?755\s+/usr/local/lib/base/\*\.sh(?=\s|[;&]|$)")
    assert any(
        directive == "RUN" and chmod.search(args)
        for directive, args in devel[copy_index + 1 : entrypoint_index]
    ), "Expected RUN chmod 0755 /usr/local/lib/base/*.sh between the runtime COPY and ENTRYPOINT"


def test_devel_still_installs_repo_bringup(instructions):
    destinations = [
        shlex.split(args)[-1]
        for stage, directive, args in instructions
        if stage == "devel" and directive == "COPY"
    ]
    assert "/entrypoint.sh" in destinations
