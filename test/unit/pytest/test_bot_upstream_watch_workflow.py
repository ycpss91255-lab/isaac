import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core

_ROOT = Path(__file__).resolve().parents[3]
_WORKFLOW = _ROOT / ".github/workflows/bot-upstream-watch.yaml"
_SCRIPT = "script/ci/upstream_watch.py"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(_WORKFLOW.read_text())


def _triggers(doc):
    return doc.get("on", doc.get(True))


def test_runs_daily_and_on_manual_dispatch_only(workflow):
    events = _triggers(workflow)
    assert set(events) == {"schedule", "workflow_dispatch"}
    [schedule] = events["schedule"]
    assert schedule["cron"] == "0 0 * * *"
    assert events["workflow_dispatch"]["inputs"]["dry_run"]["type"] == "boolean"


def test_token_can_only_write_issues_and_read_contents(workflow):
    assert workflow["permissions"] == {"issues": "write", "contents": "read"}
    for job in workflow["jobs"].values():
        assert "permissions" not in job


def test_runs_the_script_with_the_built_in_token_and_dry_run_switch(workflow):
    [job] = workflow["jobs"].values()
    [step] = [s for s in job["steps"] if _SCRIPT in s.get("run", "")]
    assert step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert "inputs.dry_run" in step["env"]["DRY_RUN"]
    assert '${DRY_RUN:+"--dry-run"}' in step["run"]
    assert '--repo "$GITHUB_REPOSITORY"' in step["run"]


def test_runs_do_not_overlap_and_checkout_keeps_no_credentials(workflow):
    assert workflow["concurrency"]["cancel-in-progress"] is False
    [job] = workflow["jobs"].values()
    checkout = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
    assert [s["with"]["persist-credentials"] for s in checkout] == [False]


def test_script_never_closes_edits_or_writes_upstream():
    text = (_ROOT / _SCRIPT).read_text()
    assert set(re.findall(r'method="(\w+)"', text)) == {"GET", "POST"}
    assert text.count('method="POST"') == 1
    assert 'f"repos/{repo}/issues/{number}/comments", method="POST"' in text
    for forbidden in ("-X PATCH", "-X DELETE", "state=closed", "gh issue close"):
        assert forbidden not in text


def test_guide_names_the_real_script_and_workflow():
    guide = (_ROOT / "doc/upstream-watch.md").read_text()
    assert _SCRIPT in guide
    assert "bot-upstream-watch.yaml" in guide
    assert "Upstream:" in guide
    assert "`upstream`" in guide
