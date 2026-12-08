import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
CHECK = ROOT / "script/ci/check_release_tree.sh"
SCOPE = ROOT / "script/ci/changed_groups.py"
FINAL = "v1.2.0"
RC = "v1.2.0-rc10"


@pytest.mark.parametrize(
    ("ref", "promote"),
    [
        ("refs/tags/v1.2.0", True),
        ("refs/tags/v2.0.0", True),
        ("refs/tags/v1.2.0-rc10", False),
        ("refs/tags/v1.2.1", False),
        ("refs/heads/v1.2.0", False),
    ],
)
def test_ref_selects_tree_check_or_full_suite(ref, promote):
    env = {**os.environ, "GITHUB_REF": ref, "EVENT_NAME": "push"}
    result = subprocess.check_output([sys.executable, SCOPE], env=env, text=True)
    scope = dict(line.split("=", 1) for line in result.splitlines())
    assert scope["groups"] == ("" if promote else "core,gui,stream,headless,docs")
    for flag in ("build", "core", "gui", "stream", "headless", "docs"):
        assert scope[flag] == ("false" if promote else "true"), flag
    assert scope.get("promotion") == str(promote).lower()


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.name", "Fixture")
    git(tmp_path, "config", "user.email", "fixture@example.invalid")
    (tmp_path / "payload").write_text("validated\n")
    git(tmp_path, "add", "payload")
    git(tmp_path, "commit", "-qm", "candidate")
    git(tmp_path, "tag", "-a", RC, "-m", "candidate")

    gh = tmp_path / "gh"
    gh.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$ARGS_FILE"\n'
        'echo "$RC_RESULT"\nexit "${GH_RC:-0}"\n'
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("ARGS_FILE", str(tmp_path / "gh-args"))
    monkeypatch.setenv("RC_RESULT", "success")
    return tmp_path


def check(repo):
    assert CHECK.is_file(), "release tree check is missing"
    return subprocess.run([CHECK, FINAL], cwd=repo, capture_output=True, text=True, check=False)


def test_distinct_commits_with_the_same_tree_can_publish(candidate):
    git(candidate, "commit", "--allow-empty", "-qm", "promote")
    git(candidate, "tag", FINAL)
    assert git(candidate, "rev-parse", FINAL) != git(candidate, "rev-parse", f"{RC}^{{}}")
    result = check(candidate)
    assert result.returncode == 0, result.stderr
    args = (candidate / "gh-args").read_text().splitlines()
    for flag, value in [
        ("--workflow", "main.yaml"),
        ("--event", "push"),
        ("--branch", RC),
        ("--commit", git(candidate, "rev-parse", f"{RC}^{{}}")),
        ("--limit", "1"),
    ]:
        assert args[args.index(flag) + 1] == value


def test_one_changed_file_blocks_release_even_if_an_older_rc_matches(candidate):
    (candidate / "payload").write_text("different\n")
    git(candidate, "commit", "-qam", "change one file")
    git(candidate, "tag", FINAL)
    git(candidate, "tag", "v1.2.0-rc9")
    result = check(candidate)
    assert result.returncode != 0
    assert RC in result.stderr and "tree" in result.stderr.lower()


@pytest.mark.parametrize("matches_latest", [True, False], ids=["latest-tree", "older-tree"])
def test_promotion_uses_highest_numeric_rc_even_with_leading_zero(candidate, matches_latest):
    latest = f"{FINAL}-rc011"
    (candidate / "payload").write_text("new candidate\n")
    git(candidate, "commit", "-qam", "next candidate")
    git(candidate, "tag", latest)
    git(candidate, "tag", FINAL, latest if matches_latest else f"{RC}^{{commit}}")

    result = check(candidate)
    if matches_latest:
        assert result.returncode == 0, result.stderr
        assert latest in (candidate / "gh-args").read_text().splitlines()
    else:
        assert result.returncode != 0, result.stdout
        assert latest in result.stderr


@pytest.mark.parametrize(("conclusion", "gh_rc"), [("failure", "0"), ("", "0"), ("success", "1")])
def test_missing_or_unsuccessful_validation_blocks_same_tree(
    candidate, monkeypatch, conclusion, gh_rc
):
    git(candidate, "tag", FINAL)
    monkeypatch.setenv("RC_RESULT", conclusion)
    monkeypatch.setenv("GH_RC", gh_rc)
    assert check(candidate).returncode != 0


def test_missing_rc_blocks_release(candidate):
    git(candidate, "tag", "-d", RC)
    git(candidate, "tag", FINAL)
    result = check(candidate)
    assert result.returncode != 0
    assert "RC" in result.stderr


def test_workflow_checks_the_promoted_tree_before_gate():
    jobs = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())["jobs"]
    checks = [
        step for step in jobs["changes"]["steps"] if "check_release_tree.sh" in step.get("run", "")
    ]
    assert len(checks) == 1, "formal tags can reach gate without comparing the RC tree"
    assert checks[0]["if"] == "steps.scope.outputs.promotion == 'true'"
    assert '"$GITHUB_REF_NAME"' in checks[0]["run"]
    assert jobs["docs-unit"]["if"] == "needs.changes.outputs.docs == 'true'"
