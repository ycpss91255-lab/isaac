"""Guard the removal of unused devkit exceptions (isaac#593)."""

import re
import sys
from pathlib import Path

import pytest

_THIS_FILE = Path(__file__).resolve()
_ROOT = _THIS_FILE.parents[3]
_FRAMEWORK_DIR = _ROOT / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

import isaac_devkit  # noqa: E402
from isaac_devkit.exceptions import SensorTypeError  # noqa: E402

pytestmark = pytest.mark.core

_REMOVED_NAMES = tuple(
    stem + "Error"
    for stem in (
        "Scene", "SensorConfig", "SensorNotFound",
        "LinkNotFound", "OutputMode",
    )
)
_SOURCE_SUFFIXES = {".bats", ".json", ".md", ".py", ".sh", ".toml", ".txt", ".yaml", ".yml"}


def test_package_exports_sensor_error_base():
    assert "IsaacDevkitError" in isaac_devkit.__all__
    assert issubclass(SensorTypeError, isaac_devkit.IsaacDevkitError)


@pytest.mark.parametrize("name", _REMOVED_NAMES)
def test_package_does_not_export_removed_exception(name):
    assert not hasattr(isaac_devkit, name)
    assert name not in isaac_devkit.__all__


def test_sources_do_not_reference_removed_exceptions():
    pattern = re.compile(r"\b(?:" + "|".join(_REMOVED_NAMES) + r")\b")
    references = []
    for directory in (_FRAMEWORK_DIR, _ROOT / "test"):
        for path in sorted(directory.rglob("*")):
            if path == _THIS_FILE or path.suffix not in _SOURCE_SUFFIXES or not path.is_file():
                continue
            relative = path.relative_to(_ROOT)
            if any(part.startswith(".") for part in relative.parts):
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if match := pattern.search(line):
                    references.append(f"{relative}:{number}: {match.group()}")
    assert not references, "\n".join(references)
