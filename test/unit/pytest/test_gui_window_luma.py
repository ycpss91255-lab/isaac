import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.gui

ROOT = Path(__file__).resolve().parents[3]
LUMA = ROOT / "script/ci/gui_window_luma.py"
ACCEPTANCE = ROOT / "script/ci/gui_readme_acceptance.sh"


def _run(rgba):
    assert LUMA.is_file(), "missing script/ci/gui_window_luma.py"
    return subprocess.run([sys.executable, str(LUMA)], input=rgba, capture_output=True, check=False)


def test_all_black_window_fails_with_the_measured_values():
    result = _run(bytes([0, 0, 0, 255]) * 700)
    assert result.returncode == 1
    stats = json.loads(result.stdout)
    assert stats["meanLuma"] == 0 and stats["brightFraction"] == 0
    assert b"black" in result.stderr


def test_dim_grey_window_fails():
    assert _run(bytes([10, 10, 10, 255]) * 700).returncode == 1


def test_uniform_gray_window_fails():
    result = _run(bytes([32, 32, 32, 255]) * 700)
    assert result.returncode == 1
    assert json.loads(result.stdout)["meanLuma"] == pytest.approx(32)
    assert b"luminance spread" in result.stderr


def test_window_like_the_measured_acceptance_screenshot_passes():
    dark, light = bytes([4, 4, 4, 255]), bytes([44, 44, 44, 255])
    rgba = (light * 386 + dark * 614) * 7
    result = _run(rgba)
    assert result.returncode == 0, result.stderr
    stats = json.loads(result.stdout)
    assert stats["meanLuma"] == pytest.approx(19.6, abs=0.2)
    assert stats["brightFraction"] == pytest.approx(0.386)


@pytest.mark.parametrize("data", [b"", b"\x00\x00\x00"])
def test_empty_or_partial_pixel_input_fails(data):
    assert _run(data).returncode != 0


def test_acceptance_script_judges_the_window_screenshot_pixels():
    lines = [line for line in ACCEPTANCE.read_text().splitlines() if not line.lstrip().startswith("#")]
    code = "\n".join(lines)
    capture = code.index('import -window root png:- > "$artifacts/window.png"')
    judge = code.index("script/ci/gui_window_luma.py")
    assert capture < judge < code.index("restart -t 10 gui")
    assert 'rgba:-' in code[capture:judge]
    assert '"$artifacts/window.png"' in code[capture:judge]
    assert 'window-luma.json' in code[judge:]
    assert "imagemagick" in code
