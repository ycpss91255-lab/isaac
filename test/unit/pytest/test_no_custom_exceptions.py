"""Guard the removal of the devkit's custom exception hierarchy (isaac#593)."""

import importlib
import re
import sys
from pathlib import Path

import pytest

_THIS_FILE = Path(__file__).resolve()
_ROOT = _THIS_FILE.parents[3]
_FRAMEWORK_DIR = _ROOT / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

import isaac_devkit  # noqa: E402

pytestmark = pytest.mark.core

_EXCEPTION_NAMES = tuple(
    stem + "Error"
    for stem in (
        "IsaacDevkit", "Scene", "SensorConfig", "SensorNotFound",
        "LinkNotFound", "OutputMode",
    )
)
_SOURCE_SUFFIXES = {".bats", ".json", ".md", ".py", ".sh", ".toml", ".txt", ".yaml", ".yml"}


def test_exceptions_file_is_absent():
    assert not (_FRAMEWORK_DIR / "isaac_devkit" / "exceptions.py").exists()


def test_exceptions_module_is_absent():
    with pytest.raises(ModuleNotFoundError) as exc_info:
        importlib.import_module("isaac_devkit.exceptions")
    assert exc_info.value.name == "isaac_devkit.exceptions"


@pytest.mark.parametrize("name", _EXCEPTION_NAMES)
def test_package_does_not_export_custom_exception(name):
    assert not hasattr(isaac_devkit, name)
    assert name not in isaac_devkit.__all__


def test_sources_do_not_reference_custom_exceptions():
    pattern = re.compile(r"\b(?:" + "|".join(_EXCEPTION_NAMES) + r")\b")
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
