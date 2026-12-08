"""Recheck the paired workstation measurements offline."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "test"))
from reference_physics import assert_physics_run  # noqa: E402

pytestmark = pytest.mark.core


@pytest.fixture
def recorded_pair():
    path = ROOT / "doc/test/reference-physics.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def test_official_cartpole_ran_in_both_engines(recorded_pair):
    assert sorted(row["engine"] for row in recorded_pair) == ["newton", "physx"]
    for row in recorded_pair:
        assert_physics_run(row, row["engine"])
