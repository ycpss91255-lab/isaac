import ast
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_PACKAGE_DIR = (
    Path(__file__).resolve().parents[3] / "framework" / "isaac_devkit"
)
_BANNED_TOP_LEVEL = ("omni", "pxr", "isaacsim")


def _module_files():
    return sorted(_PACKAGE_DIR.glob("*.py"))


def _top_root(name):
    return name.partition(".")[0]


def _module_top_isaac_imports(source):
    offenders = []

    def visit(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _top_root(alias.name) in _BANNED_TOP_LEVEL:
                    offenders.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if _top_root(module) in _BANNED_TOP_LEVEL:
                offenders.append((node.lineno, module))
        else:
            for child in ast.iter_child_nodes(node):
                visit(child)

    visit(ast.parse(source))
    return offenders


def test_detects_import_inside_module_level_try():
    source = "try:\n import omni\nexcept ImportError:\n pass"
    assert _module_top_isaac_imports(source) == [(2, "omni")]


def test_scans_nested_blocks_without_entering_functions():
    source = """\
if enabled:
    with context:
        for item in items:
            from pxr import Usd
class Driver:
    import omni.usd
    def run(self):
        import isaacsim
"""
    assert _module_top_isaac_imports(source) == [(4, "pxr"), (6, "omni.usd")]


def test_ignores_function_local_imports():
    source = "def run():\n import omni\nasync def start():\n import pxr"
    assert _module_top_isaac_imports(source) == []


@pytest.mark.parametrize(
    "module_file", _module_files(), ids=lambda p: p.name
)
def test_no_module_top_isaac_import(module_file):
    offenders = _module_top_isaac_imports(module_file.read_text())
    assert offenders == [], (
        f"{module_file.name} has module-top Isaac import(s) "
        f"{offenders}; every omni/pxr/isaacsim import must be "
        "function-local (ADR-0017 section 8 / PRD A1)"
    )


def test_no_deprecated_lidar_api_in_framework_or_config():
    root = Path(__file__).resolve().parents[3]
    scan_paths = [root / "framework"]
    config_dir = root / "src" / "config"
    if config_dir.is_dir():
        scan_paths.append(config_dir)
    result = subprocess.run(
        [
            "grep", "-rnIE", "--exclude-dir=__pycache__",
            r"isaacsim\.sensors\.rtx\b|IsaacSensorCreateRtxLidar", *scan_paths,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr


def test_no_deprecated_core_utils_import_in_framework():
    offenders = []
    for path in _module_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            for name in names:
                if name.startswith("isaacsim.core.utils"):
                    offenders.append(f"{path.name}:{node.lineno} {name}")
    assert offenders == []
