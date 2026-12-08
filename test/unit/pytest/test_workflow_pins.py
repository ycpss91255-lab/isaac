"""檢查 GPU 共用工作流程的呼叫端、版本下限與各次執行的容器清理範圍。"""

import pathlib
import re
import shlex
import shutil
import subprocess

import yaml

import pytest

import gpu_pin
from gpu_pin import (
    CORE_GPU_PARTS, GPU_REUSABLE_MIN_TAG, GPU_REUSABLE_PATH, GPU_REUSABLE_TAG,
    tag_at_least_min,
)

pytestmark = pytest.mark.core

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_WORKFLOWS = _REPO_ROOT / ".github" / "workflows"
_EXPECTED_CALLERS = {
    "main.yaml",
    "ci-stream-smoke.yaml",
    "ci-stream-visual-e2e.yaml",
    "ci-headless-smoke.yaml",
    "ci-official-native-python.yaml",
}


@pytest.mark.parametrize("tag", ["v0.4.0", "v0.4.1", "v0.10.0", "v1.0.0"])
def test_tag_at_least_min_accepts_release(tag):
    assert tag_at_least_min(tag) is True


@pytest.mark.parametrize(
    "tag", ["main", "v0.3.0", "v0.3.9", "v0.4", "0.4.0", "v0.4.0-rc1", ""]
)
def test_tag_at_least_min_rejects_ineligible_tag(tag):
    assert tag_at_least_min(tag) is False


def _gpu_reusable_jobs():
    """逐一列出呼叫 GPU 共用工作流程的檔名、作業名稱與設定。"""
    for path in sorted(_WORKFLOWS.glob("*.y*ml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, job in (doc.get("jobs") or {}).items():
            uses = (job or {}).get("uses") or ""
            if uses.startswith(GPU_REUSABLE_PATH + "@"):
                yield path.name, name, job


def _gpu_integration_job(job_id):
    """讀取 main.yaml 的指定 GPU 作業。"""
    doc = yaml.safe_load(
        (_WORKFLOWS / "main.yaml").read_text(encoding="utf-8")
    )
    return doc["jobs"][job_id]


def test_gpu_reusable_callers_share_one_tag():
    tags = {job["uses"].partition("@")[2] for _, _, job in _gpu_reusable_jobs()}
    assert tags == {GPU_REUSABLE_TAG}


def test_gpu_callers_are_selected_by_job_uses(tmp_path):
    reference = f"{GPU_REUSABLE_PATH}@main"
    (tmp_path / "ci.yml").write_text(
        f"jobs:\n  caller:\n    uses: {reference}\n"
        f"  other:\n    name: '{reference}'\n    runs-on: ubuntu-latest\n"
        f"    steps:\n      - run: echo ok  # uses: {reference}\n",
        encoding="utf-8",
    )
    assert [(file, name, job["uses"]) for file, name, job in gpu_pin.gpu_reusable_jobs(tmp_path)] == [
        ("ci.yml", "caller", reference)
    ]


def test_every_gpu_reusable_caller_meets_minimum_tag():
    for name, _, job in _gpu_reusable_jobs():
        ref = job["uses"]
        assert tag_at_least_min(ref.partition("@")[2]), (
            f"{name} 的 {ref} 必須使用 {GPU_REUSABLE_MIN_TAG} 以上的正式版本"
        )


def test_gpu_reusable_callers_match_the_expected_set():
    callers = {name for name, _, _ in _gpu_reusable_jobs()}
    assert callers == _EXPECTED_CALLERS, (
        f"missing={_EXPECTED_CALLERS - callers}, extra={callers - _EXPECTED_CALLERS}. "
        "When adding or removing a caller, update _EXPECTED_CALLERS and the "
        "doc/test/TEST.md row."
    )


def test_dependabot_comment_matches_gpu_reusable_tag():
    text = (_REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    tags = {
        tag
        for line in text.splitlines() if line.lstrip().startswith("#")
        for tag in re.findall(r"gpu-self-hosted\.yml@([\w./+-]+)", line)
    }
    assert tags == {GPU_REUSABLE_TAG}, (
        f".github/dependabot.yml comments must mention gpu-self-hosted.yml@{GPU_REUSABLE_TAG}; "
        f"found tags {tags}"
    )


@pytest.mark.parametrize(("job_id", "part"), CORE_GPU_PARTS.items())
def test_gpu_integration_passes_run_scoped_reap_filter(job_id, part):
    """取消作業時，共用工作流程依呼叫端提供的篩選器清理容器（isaac#344）。"""
    job = _gpu_integration_job(job_id)
    path, _, tag = job["uses"].partition("@")
    assert path == GPU_REUSABLE_PATH
    assert tag_at_least_min(tag)
    assert job["with"]["reap-container-filter"] == (
        "label=com.docker.compose.project="
        "isaac-baseline-${{ github.run_id }}-${{ github.run_attempt }}-" + part
    )


_PROJECT_ASSIGNMENT = re.compile(
    r'^[ \t]*(?:(?:export|local)[ \t]+)?'
    r"""(?:[A-Za-z_]\w*=(?:"[^"\n]*"|'[^'\n]*'|[^\s"']*)[ \t]+)*"""
    r'(?:BASELINE_PROJECT|PROJECT_NAME|COMPOSE_PROJECT_NAME|SMOKE_PROJECT|project)='
    r'"?([a-z0-9][a-z0-9_-]*)-\$\{?GITHUB_RUN_ID\b',
    re.MULTILINE,
)
_BASH_CALL = re.compile(
    r"""^[ \t]*(?:exec[ \t]+)?bash[ \t]+(["']?)"""
    r"(?P<path>(?:\./)?script/ci/[\w.-]+\.sh)\1(?=[\s;&|]|$)",
    re.MULTILINE,
)


def _run_scoped_project_prefixes(root, run_script):
    """沿入口與其 bash 呼叫收集依執行編號命名的 Compose 專案前綴。"""
    command = shlex.split(run_script)
    pending = [root / (command[1] if command[0] == "bash" else command[0])]
    visited = set()
    prefixes = set()
    while pending:
        script = pending.pop()
        if script in visited:
            continue
        visited.add(script)
        source = script.read_text(encoding="utf-8")
        prefixes.update(_PROJECT_ASSIGNMENT.findall(source))
        pending.extend(root / call["path"] for call in _BASH_CALL.finditer(source))
    return prefixes


def _check_run_scoped_reap_filter(root, inputs, job_name):
    prefixes = _run_scoped_project_prefixes(root, inputs["run-script"])
    reap_filter = inputs.get("reap-container-filter")
    for prefix in prefixes:
        assert reap_filter, f"{job_name} 缺少 reap-container-filter"
        expected = (
            r"(?<![\w-])" + re.escape(prefix)
            + r"-\$\{\{\s*github\.run_id\s*\}\}-\$\{\{\s*github\.run_attempt\s*\}\}"
        )
        assert re.search(expected, reap_filter), (
            f"{job_name} 的清理篩選器須含專案前綴 {prefix}、執行編號與嘗試次數：{reap_filter!r}"
        )
    return prefixes


def test_run_scoped_project_callers_pass_reap_filter():
    """清理篩選器須符合各作業腳本依執行編號設定的 Compose 專案前綴。"""
    checked = set()
    for workflow, name, job in _gpu_reusable_jobs():
        if _check_run_scoped_reap_filter(_REPO_ROOT, job["with"], f"{workflow}/{name}"):
            checked.add((workflow, name))
    assert {
        *(("main.yaml", job_id) for job_id in CORE_GPU_PARTS),
        ("ci-official-native-python.yaml", "core-official-nativepython"),
        ("ci-stream-visual-e2e.yaml", "stream-visual-e2e"),
        ("ci-stream-smoke.yaml", "stream-smoke"),
        ("ci-headless-smoke.yaml", "headless-smoke"),
    } <= checked


@pytest.mark.parametrize("missing_filter", [False, True], ids=["wrong-prefix", "missing-filter"])
def test_run_scoped_reap_filter_rejects_invalid_workflow(tmp_path, missing_filter):
    """逐層追蹤 bash 呼叫後，須能偵測篩選器前綴不符或工作流程漏傳篩選器。"""
    ci = tmp_path / "script" / "ci"
    ci.mkdir(parents=True)
    (ci / "entry.sh").write_text("bash ./script/ci/wrapper.sh\n", encoding="utf-8")
    (ci / "wrapper.sh").write_text("exec bash script/ci/check.sh\n", encoding="utf-8")
    (ci / "check.sh").write_text(
        'project="sample-run-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"\n', encoding="utf-8"
    )
    inputs = yaml.safe_load(
        "run-script: bash script/ci/entry.sh\n"
        "reap-container-filter: name=^/sample-run-${{ github.run_id }}-${{ github.run_attempt }}-\n"
    )
    assert _check_run_scoped_reap_filter(tmp_path, inputs, "sample")
    if missing_filter:
        del inputs["reap-container-filter"]
        message = "缺少 reap-container-filter"
    else:
        inputs["reap-container-filter"] = inputs["reap-container-filter"].replace(
            "sample-run", "other-sample-run"
        )
        message = "須含專案前綴 sample-run"
    with pytest.raises(AssertionError, match=message):
        _check_run_scoped_reap_filter(tmp_path, inputs, "sample")


def test_smoke_project_rejects_wrong_reap_filter_prefix(tmp_path):
    """同一行前有其他變數且行尾續行時，仍須檢查 SMOKE_PROJECT 的前綴。"""
    (tmp_path / "smoke.sh").write_text(
        'VAR="smoke job" SMOKE_PROJECT="isaac-smoke-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}" \\\n'
        '  echo smoke\n',
        encoding="utf-8",
    )
    inputs = {
        "run-script": "bash smoke.sh",
        "reap-container-filter": (
            "label=com.docker.compose.project=isaac-hl-smoke-${{ github.run_id }}-${{ github.run_attempt }}"
        ),
    }
    with pytest.raises(AssertionError, match="須含專案前綴 isaac-smoke"):
        _check_run_scoped_reap_filter(tmp_path, inputs, "smoke")


_RUN_ID = "111"
_RUN_ATTEMPT = "2"


def _write_stub(path, body):
    path.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    path.chmod(0o755)


def _run_gpu_job(tmp_path, script_env="", *, mutation=None):
    """在暫存目錄執行作業，回傳基準檢查收到的專案名稱與替身呼叫順序。"""
    ci = tmp_path / "script" / "ci"
    ci.mkdir(parents=True)
    (tmp_path / "test").mkdir()
    for name in ("gpu_job_lib.sh", "gpu_integration_job.sh"):
        shutil.copy(_REPO_ROOT / "script" / "ci" / name, ci)
    if mutation is not None:
        name, old, new = mutation
        script = ci / name
        source = script.read_text(encoding="utf-8")
        assert old in source, f"{name} 找不到要替換的文字：{old!r}"
        script.write_text(source.replace(old, new, 1), encoding="utf-8")

    record_call = """set -eu
{
  printf '%s' "${0##*/}"
  for arg in "$@"; do printf '\\t%s' "$arg"; done
  printf '\\n'
} >> "$CALL_LOG"
"""
    observe_suite = """[[ -d isaac-sim/kit/cache && -d isaac-sim/nvidia/computecache ]]
readlink -e isaac-sim/kit/cache isaac-sim/nvidia/computecache > cache-targets
echo "$BASELINE_PROJECT" >> "$OBSERVED"
"""
    for rel, body in (
        ("script/setup.sh", "echo 'WS_PATH=/x' > .env.generated\n"),
        ("script/build.sh", '[[ "$(cat .env.generated)" == "WS_PATH=$GITHUB_WORKSPACE" ]]\n'),
        ("script/ci/uid_matrix.sh", ""),
        ("script/ci/official_startuptests.sh", observe_suite),
        ("script/ci/official_pythontests.sh", observe_suite),
        ("test/assert_pytest_baseline.sh", observe_suite),
    ):
        _write_stub(tmp_path / rel, record_call + body)

    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    # PATH 僅開放共用腳本使用的系統工具，新增其他外部指令時會立即報錯。
    for name in (
        "awk", "bash", "cat", "chmod", "cp", "dirname", "find", "flock", "ln", "mkdir",
        "mv", "readlink", "rm", "sed", "sort",
    ):
        (stub_bin / name).symlink_to(shutil.which(name, path="/usr/bin:/bin"))
    for name in ("docker", "git", "sudo", "ssh"):
        message = f"UNSTUBBED {name}"
        _write_stub(
            stub_bin / name,
            f'echo "{message}" >> "$CALL_LOG"\necho "{message}" >&2\nexit 99\n',
        )

    observed = tmp_path / "observed.txt"
    call_log = tmp_path / "calls.log"
    env = {
        "PATH": str(stub_bin),
        "GITHUB_WORKSPACE": str(tmp_path),
        "GITHUB_RUN_ID": _RUN_ID,
        "GITHUB_RUN_ATTEMPT": _RUN_ATTEMPT,
        "CALL_LOG": str(call_log),
        "OBSERVED": str(observed),
        "ISAAC_CI_CACHE_ROOT": str(tmp_path / "ci-cache"),
    }
    for line in script_env.splitlines():
        name, _, value = line.partition("=")
        if name == "ISAAC_GPU_PART":
            env[name] = value
    subprocess.run(
        ["bash", ci / "gpu_integration_job.sh"], check=True, env=env, cwd=tmp_path,
        capture_output=True, text=True,
    )
    projects = observed.read_text(encoding="utf-8").splitlines()
    assert len(set(projects)) == 1, projects
    project = projects[0]
    calls = call_log.read_text(encoding="utf-8").splitlines()
    return project, [call.split("\t") for call in calls]


def _reap_filter_matches_project(template, project):
    rendered = template.replace("${{ github.run_id }}", _RUN_ID).replace(
        "${{ github.run_attempt }}", _RUN_ATTEMPT
    )
    return rendered == f"label=com.docker.compose.project={project}"


@pytest.mark.parametrize("job_id", CORE_GPU_PARTS)
def test_reap_filter_matches_script_baseline_project(tmp_path, job_id):
    """篩選器須選中基準檢查實際使用的 Compose 專案（isaac#344）。"""
    inputs = _gpu_integration_job(job_id)["with"]
    project, _ = _run_gpu_job(tmp_path, inputs["script-env"])
    template = inputs["reap-container-filter"]
    assert _reap_filter_matches_project(template, project)


@pytest.mark.parametrize("script_env", ["", "ISAAC_GPU_PART=all"], ids=["unset", "all"])
def test_gpu_job_calls_all_stubs_in_order(tmp_path, script_env):
    """完整執行須依序呼叫六個腳本替身，記錄中不得出現額外呼叫。"""
    project, calls = _run_gpu_job(tmp_path, script_env)
    assert project == f"isaac-baseline-{_RUN_ID}-{_RUN_ATTEMPT}"
    assert calls[:5] == [
        ["setup.sh", "apply"],
        ["build.sh", "-t", "test"],
        ["uid_matrix.sh"],
        ["assert_pytest_baseline.sh", "--gpu"],
        ["official_startuptests.sh"],
    ]
    assert calls[5:] in (
        [["official_pythontests.sh"]],
        [["official_pythontests.sh", "asset", "deprecated", "core", "sensors"]],
    )


def test_gpu_job_rejects_unstubbed_docker(tmp_path):
    """共用函式新增 docker 呼叫時，替身須記錄指令並中止作業。"""
    mutation = ("gpu_job_lib.sh", "gpu_job_build() {", "gpu_job_build() {\n  docker ps")
    with pytest.raises(subprocess.CalledProcessError) as error:
        _run_gpu_job(tmp_path, mutation=mutation)
    assert error.value.returncode == 99
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    assert calls[-1] == "UNSTUBBED docker"


def test_reap_filter_detects_changed_script_prefix(tmp_path):
    """僅改動腳本匯出的專案前綴時，原篩選器須比對失敗。"""
    mutation = ("gpu_integration_job.sh", "isaac-baseline-", "isaac-other-")
    inputs = _gpu_integration_job("core-gpu")["with"]
    project, _ = _run_gpu_job(tmp_path, inputs["script-env"], mutation=mutation)
    template = inputs["reap-container-filter"]
    assert not _reap_filter_matches_project(template, project)


def test_reap_filter_detects_changed_workflow_prefix(tmp_path):
    """僅改動工作流程的篩選器前綴時，與實際專案的比對須失敗。"""
    inputs = _gpu_integration_job("core-gpu")["with"]
    project, _ = _run_gpu_job(tmp_path, inputs["script-env"])
    template = inputs["reap-container-filter"]
    assert _reap_filter_matches_project(template, project)
    mutated = template.replace("isaac-baseline-", "isaac-other-", 1)
    assert not _reap_filter_matches_project(mutated, project)
