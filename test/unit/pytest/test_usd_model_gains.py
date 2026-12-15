import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))

from isaac_devkit.usd_model import _resolve_joint_drive_gains  # noqa: E402

pytestmark = pytest.mark.core


@pytest.mark.parametrize(
    "stiffness, damping",
    [
        (float("nan"), 1.0),
        (1.0, float("nan")),
        (float("inf"), 1.0),
        (1.0, float("inf")),
        (float("-inf"), 1.0),
        ("nan", 1.0),
    ],
)
def test_non_finite_gains_are_rejected(stiffness, damping):
    with pytest.raises(ValueError, match="finite"):
        _resolve_joint_drive_gains(stiffness, damping)


def test_finite_non_negative_gains_pass_through():
    assert _resolve_joint_drive_gains(0, 2.5) == (0.0, 2.5)


def test_negative_gain_still_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        _resolve_joint_drive_gains(-1.0, 1.0)


def test_neither_gain_means_default():
    assert _resolve_joint_drive_gains(None, None) is None
