#!/usr/bin/env python3
import fnmatch
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

GROUPS = ("core", "gui", "stream", "headless", "docs")
STAGE_GROUPS = ("gui", "stream", "headless")

_REPO_ROOT = Path(__file__).resolve().parents[2]

_SHARED = (
    "Dockerfile",
    "compose.yaml",
    "setup.toml",
    ".dockerignore",
    "config/*",
    ".base/*",
    "script/entrypoint.sh",
    "script/hooks/pre/*",
    ".github/workflows/main.yaml",
    "script/ci/changed_groups.py",
    "script/ci/gate_result.py",
    "script/ci/run_bats.sh",
    "script/ci/scope_groups.py",
    "test/assert_pytest_baseline.sh",
    "test/pytest-baseline.txt",
    "test/group_markers.py",
    "test/*/pytest/conftest.py",
)

_DOCS = (
    "*.md",
    "*.rst",
    "doc/*",
    "*/doc/*",
    "LICENSE",
    ".github/CODEOWNERS",
    ".github/dependabot.yml",
    ".github/workflows/base-version-monitor.yaml",
)

_PATH_RULES = (
    (("core", "headless", "stream"), ("script/local/run/*",)),
    (("docs",), _DOCS),
    (("stream",), (
        "script/ci/stream_smoke*",
        "script/ci/stream_visual_e2e*.sh",
        "script/ci/visual_e2e/*",
        "script/runheadless-host-config.sh",
        "script/host_yaml.sh",
        "script/host.yaml.example",
        "script/hooks/post/*",
        "script/standalone_livestream_smoke.py",
        ".github/workflows/ci-stream-*",
    )),
    (("gui",), ("script/ci/gui_*", "test/gui/*", ".github/workflows/ci-gui-*")),
    (("headless",), ("script/ci/headless_*", ".github/workflows/ci-headless-*")),
)


def _matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def _load_scope_groups():
    spec = importlib.util.spec_from_file_location(
        "scope_groups", Path(__file__).resolve().parent / "scope_groups.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("scope_groups", module)
    spec.loader.exec_module(module)
    return module


def _declared_group(path, repo_root):
    full = Path(repo_root) / path
    if not full.is_file():
        return None
    sg = _load_scope_groups()
    if path.startswith("test/bats/smoke/") and path.endswith(".bats"):
        groups = sg.bats_file_groups(full)
        return groups[0] if len(groups) == 1 else None
    if (
        path.startswith(
            ("test/unit/pytest/", "test/integration/pytest/", "test/integration/no_ros/")
        )
        and Path(path).name.startswith("test_")
        and path.endswith(".py")
    ):
        import ast

        groups = sg._module_groups(ast.parse(full.read_text()))
        return groups[0] if len(groups) == 1 else None
    return None


def classify(path, repo_root=_REPO_ROOT):
    if _matches(path, _SHARED):
        return set(GROUPS)
    declared = _declared_group(path, repo_root)
    if declared:
        return {declared}
    for groups, patterns in _PATH_RULES:
        if _matches(path, patterns):
            return set(groups)
    return {"core"}


def _ordered(groups):
    return [g for g in GROUPS if g in groups]


def select(event, paths, dispatch_groups="", repo_root=_REPO_ROOT):
    if event == "workflow_dispatch" and dispatch_groups.strip() not in ("", "all"):
        wanted = {g.strip() for g in dispatch_groups.split(",") if g.strip()}
        unknown = sorted(wanted - set(GROUPS))
        if unknown:
            raise ValueError(
                f"unknown group(s) {unknown}; choose from {', '.join(GROUPS)} or 'all'"
            )
        return _ordered(wanted | {"docs"})
    if event != "pull_request":
        return list(GROUPS)
    selected = {"docs"}
    for path in paths:
        if path.strip():
            selected |= classify(path.strip(), repo_root)
    return _ordered(selected)


def outputs(groups):
    chosen = set(groups)
    out = {"groups": ",".join(_ordered(chosen))}
    for g in GROUPS:
        out[g] = "true" if g in chosen else "false"
    out["build"] = "true" if chosen & {"core", *STAGE_GROUPS} else "false"
    out["stages"] = ",".join(g for g in STAGE_GROUPS if g in chosen)
    out["bats_skip"] = ",".join(g for g in GROUPS if g not in chosen)
    return out


def _git_paths(base, head):
    proc = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.splitlines()


def release_lane(event, ref):
    if event != "push" or not ref.startswith("refs/tags/"):
        return "none"
    tag = ref.removeprefix("refs/tags/")
    number = r"(?:0|[1-9][0-9]*)"
    match = re.fullmatch(rf"v{number}\.{number}\.(?P<patch>{number})(?P<rc>-rc[0-9]+)?", tag)
    if not match:
        raise ValueError(f"unsupported release tag {tag!r}: expected vX.Y.Z or vX.Y.Z-rcN")
    return "full" if match["rc"] or match["patch"] != "0" else "formal"


def main():
    event = os.environ.get("EVENT_NAME", "")
    paths = []
    if event == "pull_request":
        paths = _git_paths(os.environ["BASE_SHA"], os.environ["HEAD_SHA"])
    try:
        lane = release_lane(event, os.environ.get("GITHUB_REF", ""))
        groups = (
            [] if lane == "formal"
            else select(event, paths, os.environ.get("DISPATCH_GROUPS", ""))
        )
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    result = outputs(groups)
    result["release_lane"] = lane
    result["promotion"] = "true" if lane == "formal" else "false"
    result["cold_cache"] = "1" if lane == "full" else "0"
    for key, value in result.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
