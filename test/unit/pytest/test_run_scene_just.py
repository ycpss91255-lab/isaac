import json
import os
import re
import select
import shutil
import signal
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
LOCAL = ROOT / "script/local"


def test_scene_recipe_is_registered_and_invokes_launcher():
    registry = (LOCAL / "justfile.local").read_text(encoding="utf-8")
    assert re.search(r"""^mod\?\s+run\s+['"]run/justfile\.run['"]\s*$""", registry, re.MULTILINE)
    source = (LOCAL / "run/justfile.run").read_text(encoding="utf-8")
    recipe = re.search(r"^@?scene\b[^\n]*:\s*\n((?:[ \t]+[^\n]*\n?)+)", source, re.MULTILINE)
    assert recipe, "missing scene recipe"
    body = "\n".join(line for line in recipe[1].splitlines() if not line.lstrip().startswith("#"))
    assert "script/exec.sh" in body
    assert "/isaac-sim/python.sh" in body
    assert "framework/isaac_devkit/run_scene.py" in body


@pytest.fixture
def scene_checkout(tmp_path):
    shutil.copyfile(ROOT / "justfile", tmp_path / "justfile")
    shutil.copytree(LOCAL, tmp_path / "script/local")
    return tmp_path


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
def test_just_run_lists_subcommands(scene_checkout):
    result = subprocess.run(
        ["just", "run"], cwd=scene_checkout, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    for command in ("scene", "stream"):
        assert re.search(rf"^\s*{command}\b", result.stdout, re.MULTILINE), result.stdout


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
def test_scene_list_help_survives_comment_removal(scene_checkout):
    recipe = scene_checkout / "script/local/run/justfile.run"
    lines = recipe.read_text(encoding="utf-8").splitlines(keepends=True)
    recipe.write_text(
        "".join(line for line in lines if not line.lstrip().startswith("#")), encoding="utf-8"
    )

    listing = subprocess.run(
        ["just", "--list", "--list-submodules"], cwd=scene_checkout,
        check=True, capture_output=True, text=True, timeout=10,
    )
    assert re.search(
        r"^\s*scene usd \*args\s+# Play a USD in the running headless container\.$",
        listing.stdout, re.MULTILINE,
    ), listing.stdout


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
@pytest.mark.parametrize("args", [
    ["models/my robot.usd"],
    ["models/my robot.usd", "--driver", "drivers/my driver.py"],
    ["models/my robot.usd", "--outputs", "joint_state,rgb"],
], ids=["default", "custom", "outputs"])
def test_just_run_scene_forwards_arguments_to_exec(scene_checkout, args):
    wrapper = scene_checkout / "script/exec.sh"
    wrapper.write_text(
        "#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)

    result = subprocess.run(
        ["just", "run", "scene", *args], cwd=scene_checkout,
        check=True, capture_output=True, text=True, timeout=10,
    )
    received = json.loads(result.stdout)
    python = received.index("/isaac-sim/python.sh")
    assert received[python + 1:] == ["framework/isaac_devkit/run_scene.py", *args]


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
@pytest.mark.parametrize("interrupt", ["ctrl-c", "terminate-just"])
def test_interrupt_stops_the_container_scene(scene_checkout, interrupt):
    wrapper = scene_checkout / "script/exec.sh"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import subprocess, sys\n"
        "command = sys.argv[sys.argv.index('headless') + 1:]\n"
        "command[command.index('/isaac-sim/python.sh')] = sys.executable\n"
        "sys.exit(subprocess.Popen(command, start_new_session=True).wait())\n"
    )
    wrapper.chmod(0o755)
    (scene_checkout / "framework").symlink_to(ROOT / "framework")
    driver = scene_checkout / "probe.py"
    driver.write_text(dedent("""\
        import os
        import signal
        import threading
        from pathlib import Path
        from isaac_devkit.driver import IsaacDriver

        class Probe(IsaacDriver):
            def run(self):
                stopped = threading.Event()
                for sig in (signal.SIGINT, signal.SIGTERM):
                    signal.signal(sig, lambda *_: stopped.set())
                print(os.getpid(), flush=True)
                stopped.wait()
                Path("stopped").touch()
        """))

    with subprocess.Popen(
        ["just", "run", "scene", "scene.usd", "--driver", str(driver)],
        cwd=scene_checkout, env={**os.environ, "PYTHONPATH": str(ROOT / "framework")},
        stdout=subprocess.PIPE, start_new_session=True,
    ) as recipe:
        try:
            assert select.select([recipe.stdout], [], [], 10)[0], "scene did not start"
            scene_pid = int(recipe.stdout.readline())
            with os.fdopen(os.pidfd_open(scene_pid), "rb", buffering=0) as scene:
                try:
                    assert not select.select([scene], [], [], 0.3)[0], "scene exited early"
                    if interrupt == "ctrl-c":
                        os.killpg(recipe.pid, signal.SIGINT)
                    else:
                        recipe.terminate()
                    assert select.select([scene], [], [], 5)[0], "container scene still running"
                    assert (scene_checkout / "stopped").exists(), "driver did not shut down"
                    recipe.wait(timeout=5)
                finally:
                    if not select.select([scene], [], [], 0)[0]:
                        signal.pidfd_send_signal(scene.fileno(), signal.SIGKILL)
        finally:
            if recipe.poll() is None:
                recipe.kill()
