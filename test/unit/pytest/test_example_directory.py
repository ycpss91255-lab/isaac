from pathlib import Path

import pytest

pytestmark = pytest.mark.core


def test_example_directory_is_absent():
    repo_root = Path(__file__).resolve().parents[3]
    assert not (repo_root / "example").exists()
