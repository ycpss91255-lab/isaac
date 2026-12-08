import pathlib
import re
import tomllib

import pytest

pytestmark = pytest.mark.core

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]


def test_active_dockerfile_stages_and_parents():
    dockerfile = (_REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    instructions = "\n".join(
        line for line in dockerfile.splitlines() if not line.lstrip().startswith("#")
    )
    parents = {}
    for line in instructions.replace("\\\n", " ").splitlines():
        if re.match(r"\s*FROM\s", line, re.IGNORECASE):
            stage = re.fullmatch(
                r"\s*FROM\s+(?:--\S+\s+)*(\S+)\s+AS\s+(\S+)\s*", line, re.IGNORECASE
            )
            assert stage, line
            parent, name = stage.groups()
            assert name not in parents, name
            parents[name] = parent

    assert parents == {
        "base": "${BASE_IMAGE}",
        "sys": "${BASE_IMAGE}",
        "devel-base": "sys",
        "devel": "devel-base",
        "test-tools-stage": "${TEST_TOOLS_IMAGE}",
        "devel-test": "devel",
        "gui": "devel",
        "headless": "devel",
        "stream": "devel",
    }


def test_only_gui_stage_enables_gui_mount():
    conf = tomllib.loads((_REPO_ROOT / "setup.toml").read_text(encoding="utf-8"))
    assert conf["gui"]["mode"] == "off"
    assert conf["stage:gui"]["gui.mode"] == "force"
    for stage in ("stream", "headless", "devel-test"):
        assert conf[f"stage:{stage}"]["gui.mode"] == "off", stage
