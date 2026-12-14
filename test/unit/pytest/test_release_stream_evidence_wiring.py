import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from test_verify_stream_evidence import IDENTITY, evidence

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github/workflows"
DRIVER = ROOT / "script/ci/release_stream_evidence.sh"
STEP = "Verify stream visual E2E evidence"


def assert_release_wiring(jobs):
    release = jobs["release"]
    assert release["permissions"]["actions"] == "read"
    steps = release["steps"]
    matches = [i for i, step in enumerate(steps) if step.get("name") == STEP]
    assert len(matches) == 1, "release must verify the stream evidence"
    index, = matches
    version = next(i for i, step in enumerate(steps) if step.get("id") == "version")
    publish = next(i for i, step in enumerate(steps) if step.get("uses", "").startswith("softprops/action-gh-release@"))
    assert version < index < publish
    verify = steps[index]
    assert "if" not in verify and not verify.get("continue-on-error")
    assert verify["run"] == 'bash script/ci/release_stream_evidence.sh "$RELEASE_LANE" "$VERSION"'
    assert verify["env"] == {"GH_TOKEN": "${{ github.token }}", "VERSION": "${{ steps.version.outputs.version }}",
                             "RELEASE_LANE": "${{ needs.changes.outputs.release_lane }}"}


def test_release_checks_uploaded_evidence():
    assert_release_wiring(yaml.safe_load((WORKFLOWS / "main.yaml").read_text())["jobs"])
    jobs = yaml.safe_load((WORKFLOWS / "ci-stream-visual-e2e.yaml").read_text())["jobs"]
    assert jobs["stream-visual-e2e"]["with"]["artifact-when"] == "always"
    assert jobs["stream-visual-e2e"]["with"]["artifact-name"] == "stream-visual-e2e"


def test_missing_step_breaks_release_wiring():
    jobs = yaml.safe_load((WORKFLOWS / "main.yaml").read_text())["jobs"]
    steps = jobs["release"]["steps"]
    steps.remove(next(step for step in steps if step.get("name") == STEP))
    with pytest.raises(AssertionError, match="release must verify"):
        assert_release_wiring(jobs)


@pytest.fixture
def run_release(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text("""#!/usr/bin/env bash
set -eu
echo "$*" >> "$CALLS"
case "$1 $2" in
  "run list") echo "$RC_RUN" ;;
  "run download")
    test "$3" = "$EXPECTED_RUN" && test "$4 $5 $6" = "-n stream-visual-e2e -D" || exit 9
    cp -R "$ARTIFACT/." "$7"
    ;;
  *) exit 9 ;;
esac
""")
    gh.chmod(0o755)
    git = bin_dir / "git"
    git.write_text("""#!/usr/bin/env bash
set -eu
case "$1" in
  tag) printf '%s\\n' v1.2.0-rc9 v1.2.0-rc10 v1.2.0-rc011 v1.2.0-rc12junk ;;
  rev-parse) test "${!#}" = 'refs/tags/v1.2.0-rc011^{commit}' && echo "$RC_SHA" ;;
  *) exit 9 ;;
esac
""")
    git.chmod(0o755)
    calls = tmp_path / "calls"
    calls.touch()

    def run(lane, artifact, expected_run=IDENTITY["run_id"], rc_run="86202"):
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "TMPDIR": str(tmp_path),
               "GITHUB_REPOSITORY": "org/isaac", "GH_TOKEN": "test", "GITHUB_SHA": IDENTITY["sha"],
               "GITHUB_RUN_ID": IDENTITY["run_id"], "GITHUB_RUN_ATTEMPT": IDENTITY["run_attempt"],
               "RC_SHA": "b" * 40, "EXPECTED_RUN": expected_run, "RC_RUN": rc_run,
               "ARTIFACT": str(artifact), "CALLS": str(calls)}
        result = subprocess.run(["bash", DRIVER, lane, "v1.2.0" if lane == "formal" else "v1.2.3"],
                                cwd=tmp_path, env=env, text=True, capture_output=True)
        return result, calls.read_text().splitlines()
    return run


def test_full_downloads_current_run(run_release, evidence):
    result, calls = run_release("full", evidence)
    assert result.returncode == 0, result.stderr
    assert len(calls) == 1 and calls[0].startswith("run download 86201 ")


def test_full_release_only_rerun_accepts_earlier_gpu_attempt(run_release, evidence):
    # GITHUB_RUN_ATTEMPT is 2 (release re-run); the GPU job's artifact attests attempt 1.
    (evidence / "attestation.json").write_text(json.dumps({**IDENTITY, "run_attempt": "1"}))
    result, calls = run_release("full", evidence)
    assert result.returncode == 0, result.stderr
    assert len(calls) == 1


def test_full_wrong_sha_still_blocks(run_release, evidence):
    (evidence / "attestation.json").write_text(json.dumps({**IDENTITY, "sha": "c" * 40}))
    result, _ = run_release("full", evidence)
    assert result.returncode == 1 and "sha" in result.stderr


def test_formal_downloads_latest_rc_run(run_release, evidence):
    rc_sha = "b" * 40
    (evidence / "attestation.json").write_text(json.dumps({"sha": rc_sha, "run_id": "86202", "run_attempt": "3"}))
    result, calls = run_release("formal", evidence, expected_run="86202")
    assert result.returncode == 0, result.stderr
    lookup, download = calls
    for option in ("--workflow main.yaml", "--event push", "--branch v1.2.0-rc011",
                   f"--commit {rc_sha}", "--limit 1", "success", "databaseId"):
        assert option in lookup
    assert download.startswith("run download 86202 ")


def test_formal_release_only_rerun_accepts_earlier_gpu_attempt(run_release, evidence):
    # The RC run's latest attempt may be 2 (release-only re-run) while the
    # GPU job's artifact attests attempt 1; formal pins only SHA and run ID.
    (evidence / "attestation.json").write_text(json.dumps({"sha": "b" * 40, "run_id": "86202", "run_attempt": "1"}))
    result, calls = run_release("formal", evidence, expected_run="86202")
    assert result.returncode == 0, result.stderr
    assert not any(call.startswith("api ") for call in calls)


@pytest.mark.parametrize("field", ["sha", "run_id"])
def test_formal_wrong_identity_still_blocks(run_release, evidence, field):
    attested = {"sha": "b" * 40, "run_id": "86202", "run_attempt": "1"}
    attested[field] = "c" * 40 if field == "sha" else "86299"
    (evidence / "attestation.json").write_text(json.dumps(attested))
    result, _ = run_release("formal", evidence, expected_run="86202")
    assert result.returncode == 1 and field in result.stderr


def test_formal_without_successful_rc_fails(run_release, tmp_path):
    result, calls = run_release("formal", tmp_path, rc_run="")
    assert result.returncode != 0
    assert len(calls) == 1 and calls[0].startswith("run list ")


def test_bad_lane_exits_before_download(run_release, tmp_path):
    result, calls = run_release("none", tmp_path)
    assert result.returncode == 2
    assert calls == []


@pytest.mark.parametrize(("lane", "run_id"), [("full", "86201"), ("formal", "86202")])
def test_bad_artifact_blocks_release(run_release, tmp_path, lane, run_id):
    artifact = tmp_path / "empty-artifact"
    artifact.mkdir()
    result, calls = run_release(lane, artifact, expected_run=run_id)
    assert result.returncode == 1 and "video_frame.png" in result.stderr
    assert calls[-1].startswith(f"run download {run_id} ")
