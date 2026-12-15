import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO_ROOT / "script" / "ci" / "changed_groups.py"
ALL = ["core", "gui", "stream", "headless", "docs"]
BASELINE_PATH = "test/pytest-baseline.txt"


@pytest.fixture(scope="module")
def cg():
    spec = importlib.util.spec_from_file_location("changed_groups", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["changed_groups"] = module
    spec.loader.exec_module(module)
    return module


def _pr(cg, *paths):
    return cg.select("pull_request", list(paths), repo_root=_REPO_ROOT)


@pytest.mark.parametrize("event", ["push", "merge_group", "workflow_dispatch", "schedule", ""])
def test_non_pr_events_run_every_group(cg, event):
    assert cg.select(event, [], repo_root=_REPO_ROOT) == ALL


def test_a_pr_with_no_changed_path_runs_only_docs(cg):
    assert _pr(cg) == ["docs"]


def test_dispatch_with_an_explicit_group_list(cg):
    got = cg.select(
        "workflow_dispatch", [], dispatch_groups="stream", repo_root=_REPO_ROOT
    )
    assert got == ["stream", "docs"]


def test_dispatch_with_all_runs_everything(cg):
    got = cg.select(
        "workflow_dispatch", [], dispatch_groups="all", repo_root=_REPO_ROOT
    )
    assert got == ALL


def test_dispatch_rejects_an_unknown_group(cg):
    with pytest.raises(ValueError, match="nightly"):
        cg.select(
            "workflow_dispatch", [], dispatch_groups="nightly", repo_root=_REPO_ROOT
        )


@pytest.mark.parametrize(
    "path",
    [
        "doc/changelog/CHANGELOG.md",
        "doc/test/TEST.md",
        "doc/adr/0017-isaac-base-repo-convergence-contract.md",
        "README.md",
        "README.zh-TW.md",
        "doc/README.zh-TW.md",
        "doc/README.ja.md",
        "doc/arch/overview.html",
        "doc/adr/figure.png",
    ],
)
def test_docs_only_pr_touches_only_docs(cg, path):
    groups = _pr(cg, path)
    assert groups == ["docs"]
    out = cg.outputs(groups)
    for flag in ("core", "stream", "headless", "gui", "build"):
        assert out[flag] == "false", flag


@pytest.mark.parametrize(
    "paths, expected, build",
    [
        pytest.param(
            [
                "doc/adr/0017-isaac-base-repo-convergence-contract.md",
                "README.md",
                "doc/changelog/CHANGELOG.md",
            ],
            ["docs"], "false", id="all-docs",
        ),
        pytest.param(
            ["doc/changelog/CHANGELOG.md", "framework/isaac_devkit/driver.py"],
            ["core", "docs"], "true", id="docs-and-core",
        ),
        pytest.param(
            ["doc/changelog/CHANGELOG.md", "Dockerfile"],
            ALL, "true", id="docs-and-dockerfile",
        ),
        pytest.param([".github/workflows/main.yaml"], ALL, "true", id="main-workflow"),
        pytest.param(
            [".github/workflows/ci-stream-smoke.yaml"],
            ["stream", "docs"], "true", id="stream-smoke",
        ),
        pytest.param(
            [".github/workflows/base-version-monitor.yaml"],
            ["docs"], "false", id="base-version-monitor",
        ),
    ],
)
def test_pr_scope_and_build(cg, paths, expected, build):
    groups = _pr(cg, *paths)
    assert groups == expected
    assert cg.outputs(groups)["build"] == build


@pytest.mark.parametrize(
    "path, expected",
    [
        ("Dockerfile", ALL),
        ("framework/isaac_devkit/driver.py", ["core", "docs"]),
        ("script/ci/stream_smoke.sh", ["stream", "docs"]),
        ("script/local/stream/settings.py", ["stream", "docs"]),
        ("script/ci/headless_smoke.sh", ["headless", "docs"]),
        ("script/ci/gui_smoke.sh", ["gui", "docs"]),
        ("script/local/run/justfile.run", ["core", "stream", "headless", "docs"]),
        ("script/local/run/foreground.py", ["core", "stream", "headless", "docs"]),
    ],
)
def test_image_and_runtime_changes_enable_the_selected_jobs(cg, path, expected):
    groups = _pr(cg, path)
    assert groups == expected
    out = cg.outputs(groups)
    assert out["build"] == "true"
    for flag in ("core", "stream", "headless", "gui"):
        assert out[flag] == ("true" if flag in expected else "false"), flag


def test_stream_script_change_is_stream(cg):
    assert _pr(cg, "script/ci/stream_smoke.sh") == ["stream", "docs"]
    assert _pr(cg, "script/runheadless-host-config.sh") == ["stream", "docs"]
    assert _pr(cg, "script/hooks/post/run.sh") == ["stream", "headless", "docs"]
    assert _pr(cg, "framework/isaac_devkit/stream.py") == ["stream", "headless", "docs"]


@pytest.mark.parametrize(
    "path, groups",
    [
        ("script/standalone_livestream_smoke.py", {"stream"}),
        ("script/entrypoint.sh", set(ALL)),
        ("script/hooks/pre/run.sh", set(ALL)),
        ("script/hooks/post/run.sh", {"stream", "headless"}),
        ("script/runheadless-host-config.sh", {"stream"}),
    ],
)
def test_each_stream_smoke_input_selects_stream_for_a_pr(cg, path, groups):
    assert "stream" in _pr(cg, path)
    assert cg.classify(path) == groups


@pytest.mark.parametrize(
    "path, groups",
    [
        ("script/ci/stream_smoke_lib.sh", {"stream"}),
        ("script/hooks/pre/build.sh", set(ALL)),
    ],
)
def test_scope_rules_cover_smoke_helpers_and_pre_hooks(cg, path, groups):
    assert cg.classify(path) == groups


def test_a_stream_spec_follows_its_declared_group(cg, tmp_path):
    assert _pr(cg, "test/bats/smoke/post_run_hook_spec.bats") == ["stream", "docs"]
    assert _pr(cg, "test/unit/pytest/test_stream_visual_job.py") == [
        "stream",
        "docs",
    ]

    path = "test/integration/no_ros/test_plugin.py"
    module = tmp_path / path
    module.parent.mkdir(parents=True)
    module.write_text("import pytest\npytestmark = pytest.mark.stream\n")
    assert cg.classify(path, repo_root=tmp_path) == {"stream"}


def test_a_core_spec_follows_its_declared_group(cg):
    assert _pr(cg, "test/bats/smoke/docker_env.bats") == ["core", "docs"]
    assert _pr(cg, "test/unit/pytest/test_scene_builder.py") == ["core", "docs"]


def test_a_docs_group_test_runs_docs_not_core(cg):
    assert _pr(cg, "test/unit/pytest/test_producer_stage_removed.py") == ["docs"]


def test_a_deleted_or_unknown_test_path_is_core(cg):
    assert _pr(cg, "test/unit/pytest/test_removed_long_ago.py") == ["core", "docs"]


def test_ci_workflow_files_follow_their_group_in_the_name(cg):
    assert _pr(cg, ".github/workflows/ci-stream-smoke.yaml") == ["stream", "docs"]
    assert _pr(cg, ".github/workflows/ci-gui-smoke.yaml") == ["gui", "docs"]
    assert _pr(cg, ".github/workflows/ci-headless-smoke.yaml") == ["headless", "docs"]


def test_gui_and_headless_scripts(cg):
    assert _pr(cg, "script/ci/gui_runtime.sh") == ["gui", "docs"]
    assert _pr(cg, "test/gui/Dockerfile") == ["gui", "docs"]
    assert _pr(cg, "test/gui/gui_probe.py") == ["gui", "docs"]
    assert _pr(cg, "script/ci/headless_smoke.sh") == ["headless", "docs"]


def test_unknown_path_is_core_never_nothing(cg):
    assert _pr(cg, "some/new/dir/file.txt") == ["core", "docs"]


def test_apps_directory_files_fall_back_to_core(cg):
    assert cg.classify("apps/x.kit") == {"core"}


@pytest.mark.parametrize(
    "path",
    [
        "Dockerfile",
        "compose.yaml",
        "setup.toml",
        ".dockerignore",
        "config/.gitkeep",
        ".base/dist/dockerfile/Dockerfile",
        ".github/workflows/main.yaml",
        "script/ci/changed_groups.py",
        "script/ci/gate_result.py",
        "script/ci/run_bats.sh",
        "test/assert_pytest_baseline.sh",
        "test/pytest-baseline.txt",
        "test/group_markers.py",
    ],
)
def test_shared_layer_change_runs_every_group(cg, path):
    assert _pr(cg, path) == ALL


@pytest.mark.parametrize(
    "base, head, expected",
    [
        ("HOSTED_UNIT_BASELINE = 9\nHOSTED_UNIT_BASELINE_DOCS = 2",
         "HOSTED_UNIT_BASELINE = 10\nHOSTED_UNIT_BASELINE_DOCS = 3", ["docs"]),
        ("GPU_INTEGRATION_BASELINE=5", "GPU_INTEGRATION_BASELINE=4", ["core", "docs"]),
        ("GPU_PERF_BASELINE=2", "GPU_PERF_BASELINE=3", ["core", "docs"]),
        ("BATS_BASELINE_STREAM=1", "BATS_BASELINE_STREAM=2", ["stream", "docs"]),
        ("GUI_GPU_BASELINE=0", "GUI_GPU_BASELINE=1", ["gui", "docs"]),
        ("BATS_BASELINE_CORE=01", "\nBATS_BASELINE_CORE = 1\n", ["docs"]),
        ("HOSTED_UNIT_BASELINE=1", "HOSTED_UNIT_BASELINE=2", ["docs"]),
        ("HOSTED_UNIT_BASELINE=1", "HOSTED_UNIT_BASELINE=1\nBATS_BASELINE_GUI=0",
         ["gui", "docs"]),
        ("HOSTED_UNIT_BASELINE_HEADLESS=0\nHOSTED_UNIT_BASELINE=1", "HOSTED_UNIT_BASELINE=1",
         ["headless", "docs"]),
    ],
)
def test_pr_selects_groups_with_changed_baseline_counts(cg, base, head, expected):
    assert cg.select("pull_request", [BASELINE_PATH], baseline=(base, head)) == expected


@pytest.mark.parametrize(
    "baseline",
    [
        None,
        ("BATS_BASELINE_CORE=1x", "BATS_BASELINE_CORE=1"),
        ("BATS_BASELINE_CORE=1", "BATS_BASELINE_CORE=1\ninvalid"),
        ("BATS_BASELINE_CORE=1", "BATS_BASELINE_CORE=1\nBATS_BASELINE_CORE=2"),
        ("BATS_BASELINE_CORE=1", ""),
        ("BATS_BASELINE_CORE=1", "BATS_BASELINE_CORE=1\nBATS_BASELINE_OTHER=0"),
        ("NEW_BASELINE=1\nBATS_BASELINE_CORE=1", "BATS_BASELINE_CORE=1"),
        ("NEW_BASELINE=1", "NEW_BASELINE=1"),
    ],
)
def test_pr_with_unusable_baseline_runs_every_group(cg, baseline):
    assert cg.select("pull_request", [BASELINE_PATH], baseline=baseline) == ALL


def test_union_of_several_paths_keeps_canonical_order(cg):
    got = _pr(cg, "script/ci/stream_smoke.sh", "framework/isaac_devkit/driver.py")
    assert got == ["core", "stream", "docs"]


def test_outputs_for_a_docs_only_run_skip_every_heavy_job(cg):
    out = cg.outputs(["docs"])
    assert out["core"] == "false"
    assert out["stream"] == "false"
    assert out["docs"] == "true"
    assert out["build"] == "false"
    assert out["stages"] == ""


def test_outputs_for_a_stream_run(cg):
    out = cg.outputs(["stream", "docs"])
    assert out["stream"] == "true"
    assert out["core"] == "false"
    assert out["build"] == "true"
    assert out["stages"] == "stream"
    assert out["bats_skip"] == "core,gui,headless"


def test_outputs_for_a_core_run_build_no_extra_stage(cg):
    out = cg.outputs(["core", "docs"])
    assert out["build"] == "true"
    assert out["stages"] == ""
    assert out["bats_skip"] == "gui,stream,headless"


def test_outputs_for_every_group_build_every_stage(cg):
    out = cg.outputs(ALL)
    assert out["stages"] == "gui,stream,headless"
    assert out["bats_skip"] == ""
    assert out["groups"] == "core,gui,stream,headless,docs"


def _cli(env_extra, cwd=_REPO_ROOT):
    import os

    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(_SCRIPT)],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        check=False,
    )


def test_cli_prints_github_output_lines_for_a_push():
    result = _cli({"EVENT_NAME": "push"})
    assert result.returncode == 0, result.stderr
    lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert lines["groups"] == "core,gui,stream,headless,docs"
    assert lines["core"] == "true"
    assert lines["stages"] == "gui,stream,headless"


def test_cli_merge_group_enables_every_flag_without_pr_shas(tmp_path):
    result = _cli({"EVENT_NAME": "merge_group"}, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
    for flag in [*ALL, "build"]:
        assert lines[flag] == "true", flag


def test_cli_exits_2_on_a_bad_dispatch_group():
    result = _cli({"EVENT_NAME": "workflow_dispatch", "DISPATCH_GROUPS": "nightly"})
    assert result.returncode == 2
    assert "nightly" in result.stderr


def test_cli_pr_diff_comes_from_git(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "git.log"
    stub = bindir / "git"
    stub.write_text(
        "#!/bin/sh\n"
        f'echo "$@" >> "{log}"\n'
        "printf 'doc/x.md\\nREADME.md\\n'\n"
    )
    stub.chmod(0o755)
    result = _cli(
        {
            "EVENT_NAME": "pull_request",
            "BASE_SHA": "aaa111",
            "HEAD_SHA": "bbb222",
            "PATH": f"{bindir}:/usr/bin:/bin",
        }
    )
    assert result.returncode == 0, result.stderr
    assert log.read_text().strip() == "diff --name-only aaa111...bbb222"
    lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert lines["groups"] == "docs"
    assert lines["build"] == "false"


@pytest.mark.parametrize("head, expected", [("bbb222", "gui,docs"), ("deleted", ",".join(ALL))])
def test_cli_pr_compares_baseline_at_both_revisions(tmp_path, head, expected):
    stub = tmp_path / "git"
    stub.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        f'  "diff --name-only aaa111...{head}") echo {BASELINE_PATH} ;;\n'
        f'  "show aaa111:{BASELINE_PATH}") echo GUI_GPU_BASELINE=1 ;;\n'
        f'  "show bbb222:{BASELINE_PATH}") echo GUI_GPU_BASELINE=2 ;;\n'
        "  *) exit 1 ;;\n"
        "esac\n"
    )
    stub.chmod(0o755)
    result = _cli({
        "EVENT_NAME": "pull_request",
        "BASE_SHA": "aaa111",
        "HEAD_SHA": head,
        "PATH": str(tmp_path),
    })
    assert result.returncode == 0, result.stderr
    lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert lines["groups"] == expected


@pytest.mark.parametrize(("ref", "lane", "promotion", "cold_cache"), [
    ("refs/tags/v1.2.0", "formal", "true", "0"),
    ("refs/tags/v1.2.0-rc1", "full", "false", "1"),
])
def test_release_scope_emits_lane_and_cache_policy(cg, monkeypatch, capsys, ref, lane, promotion, cold_cache):
    monkeypatch.setenv("EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", ref)
    assert cg.main() == 0
    outputs = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert outputs["release_lane"] == lane
    assert outputs["promotion"] == promotion
    assert outputs["cold_cache"] == cold_cache
    assert outputs["groups"] == ("" if lane == "formal" else ",".join(ALL))
