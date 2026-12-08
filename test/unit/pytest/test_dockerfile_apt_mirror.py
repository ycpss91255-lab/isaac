import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_DOCKERFILE = Path(__file__).resolve().parents[3] / "Dockerfile"


@pytest.mark.parametrize("legacy", [False, True], ids=["deb822", "deb822-and-legacy"])
def test_apt_mirror_rewrites_only_archive_sources(tmp_path, legacy):
    sources_dir = tmp_path / "apt" / "sources.list.d"
    sources_dir.mkdir(parents=True)
    archive = "http://archive.ubuntu.com/ubuntu/"
    mirror = "http://mirror.example/ubuntu/"
    security = "http://security.ubuntu.com/ubuntu/"
    sources = sources_dir / "ubuntu.sources"
    sources.write_text(f"Types: deb\nURIs: {archive}\n\nTypes: deb\nURIs: {security}\n")
    sources_list = sources_dir.parent / "sources.list"
    if legacy:
        sources_list.write_text(f"deb {archive} noble main\n")

    dockerfile = _DOCKERFILE.read_text().replace("\\\n", " ")
    command = re.search(r"^RUN (.*\$\{APT_MIRROR_UBUNTU\}.*?)\s*(?:;|&&)\s*apt-get update\b",
                        dockerfile, re.MULTILINE)
    assert command
    subprocess.run(
        ["bash", "-eu", "-o", "pipefail", "-c", command[1].replace("/etc/apt", "./apt")],
        cwd=tmp_path,
        env={**os.environ, "APT_MIRROR_UBUNTU": "mirror.example"},
        check=True,
    )

    assert sources.read_text() == f"Types: deb\nURIs: {mirror}\n\nTypes: deb\nURIs: {security}\n"
    if legacy:
        assert sources_list.read_text() == f"deb {mirror} noble main\n"
