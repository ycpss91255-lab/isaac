"""Hosted tests for the Jetbot RGB parity gate against same-run noise (#590)."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_GPU_TEST_DIR = Path(__file__).resolve().parents[2] / "integration" / "pytest"


@pytest.mark.parametrize(
    "noise_equal,candidate_equal,noise_mean,noise_frac,cand_mean,cand_frac,expected",
    [
        pytest.param(1, 1, 0, 0, 0, 0, True, id="both-exact"),
        pytest.param(1, 0, 0, 0, 0.001, 0.001, False, id="exact-noise-requires-exact"),
        pytest.param(0, 0, 0.046875, 0.04, 0.140625, 0.12, True, id="at-three-times-noise"),
        pytest.param(0, 0, 0.046875, 0.04, 0.141, 0.12, False, id="mean-over-limit"),
        pytest.param(0, 0, 0.046875, 0.04, 0.140625, 0.121, False, id="frac-over-limit"),
        pytest.param(0, 0, 0.03, 0.02, 0.10, 0.10, True, id="at-minimum-limits"),
        pytest.param(0, 0, 0.03, 0.02, 0.30, 0.03, False, id="old-mean-limit-too-loose"),
        pytest.param(0, 0, 0.046875, 0.02, 0.14, 0.13, False, id="old-frac-limit-too-loose"),
    ],
)
def test_rgb_within_noise_floor(
    monkeypatch, noise_equal, candidate_equal, noise_mean, noise_frac, cand_mean,
    cand_frac, expected,
):
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR))
    from test_output_parity_gpu import rgb_within_noise_floor

    assert rgb_within_noise_floor(
        noise_equal, candidate_equal, noise_mean, noise_frac, cand_mean, cand_frac,
    ) is expected
