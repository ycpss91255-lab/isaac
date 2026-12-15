import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_ROOT = Path(__file__).resolve().parents[3]
_BLOCK = (
    "import runpy, sys\n"
    "sys.modules['tomllib'] = None\n"
    "sys.path[:] = [p for p in sys.path if 'site-packages' not in p and 'dist-packages' not in p and '.local' not in p]\n"
    "sys.argv = sys.argv[1:]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)


def test_stream_settings_run_on_a_host_python_without_tomllib_or_tomli(tmp_path):
    override = tmp_path / "override.toml"
    override.write_text('[stream]\npublic_ip = "lab.example"\n', encoding="utf-8")
    env = dict(os.environ, ISAAC_CONFIG=str(override))
    result = subprocess.run(
        [sys.executable, "-B", "-c", _BLOCK, str(_ROOT / "script/local/stream/settings.py"), "viewer"],
        cwd=_ROOT, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split()[0] == "lab.example"


def test_config_loads_through_the_vendored_parser_without_tomllib_or_tomli():
    code = (
        "import sys\n"
        "sys.modules['tomllib'] = None\n"
        "sys.path[:] = [p for p in sys.path if 'site-packages' not in p and 'dist-packages' not in p and '.local' not in p]\n"
        f"sys.path.insert(0, {str(_ROOT / 'framework')!r})\n"
        "from isaac_devkit import config\n"
        "assert config.tomllib.__name__ == 'tomli', config.tomllib\n"
        "assert 'vendor' in config.tomllib.__file__, config.tomllib.__file__\n"
        "assert config.tomllib.loads('a = 1') == {'a': 1}\n"
    )
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_vendored_tomli_ships_its_licence_and_version():
    vendored = _ROOT / "framework/vendor/tomli"
    assert "MIT License" in (vendored / "LICENSE").read_text(encoding="utf-8")
    assert (vendored / "VERSION").read_text(encoding="utf-8").strip() == "2.2.1"
    assert (vendored / "tomli/__init__.py").is_file()
