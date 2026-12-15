import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream
ROOT = Path(__file__).resolve().parents[3]
GATEWAY_IP = ".".join(("192", "0", "2", "1"))
LAN_IP = ".".join(("192", "0", "2", "17"))


@pytest.fixture
def stream_checkout(tmp_path):
    shutil.copyfile(ROOT / "justfile", tmp_path / "justfile")
    script = tmp_path / "script"
    shutil.copytree(ROOT / "script/local", script / "local")
    shutil.copytree(ROOT / "script/hooks/post", script / "hooks/post")
    shutil.copy(ROOT / "script/owv_image.sh", script)
    shutil.copytree(ROOT / "framework", tmp_path / "framework")
    shutil.copytree(ROOT / "config", tmp_path / "config", ignore=shutil.ignore_patterns("config.local.toml"))
    (tmp_path / "models").mkdir()
    (tmp_path / ".env.generated").write_text(
        "USER_NAME=alice\nIMAGE_NAME=sim\nPROJECT_NAME=local-sim-demo\n"
    )
    for path, body in (
        (script / "run.sh", 'exec bash script/hooks/post/run.sh "$@"'),
        (tmp_path / "ip", f"""case "$*" in
    *default) echo 'default via {GATEWAY_IP} dev eth1' ;;
    *) echo '2: eth1 inet {LAN_IP}/24' ;;
esac"""),
        (script / "exec.sh", '''shift 5
args=$(PYTHONPATH=framework python3 -m isaac_devkit.launch_kit --dry-run "$@") || exit 1
printf "foreground -t stream %s\\n" "$(printf "%s" "$args" | tr "\\n" " ")"'''),
        (tmp_path / "docker", """
case "$1" in
    run) echo "viewer $*"; touch viewer-started ;;
    logs)
        test -f viewer-started && test "$2" = alice-sim-owv-demo || exit 1
        echo ' UPDATE  The latest version of `serve` is 14.2.8'
        if test -f viewer-polled && test -n "$LOG_PORT"; then
            echo " INFO  Accepting connections at http://localhost:$LOG_PORT"
        fi
        touch viewer-polled ;;
    image|rm|stop) ;;
    *) exit 1 ;;
esac"""),
    ):
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
    return tmp_path


def launch_stream(checkout, port, timeout, public_ip):
    selected = checkout.parent / "external settings.toml"
    selected.write_text(
        f"[stream]\nstartup_timeout_s={timeout}\nserve_port={port or 35389}\n"
        f"public_ip='{public_ip}'\nsignal_port=49123\nmedia_port=47989\nui='scene'"
    )
    return subprocess.run(
        ["just", "run", "stream", "--config", str(selected)], cwd=checkout,
        env={"PATH": f"{checkout}:{os.environ['PATH']}", "LOG_PORT": port},
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
@pytest.mark.parametrize("port,public_ip,host", [
    ("5173", "auto", LAN_IP), ("35389", "viewer.example.org", "viewer.example.org"),
])
def test_stream_prints_listening_url_before_foreground(stream_checkout, port, public_ip, host):
    result = launch_stream(stream_checkout, port, 5, public_ip)
    assert result.returncode == 0, result.stderr
    viewer, url, kit = result.stdout.splitlines()[-3:]
    for token in (f"PUBLIC_IP={host}", "SIGNALING_PORT=49123", "MEDIA_PORT=47989", f"SERVE_PORT={port}"):
        assert token in viewer.split()
    assert url == f"Viewer: http://{host}:{port}"
    assert "foreground -t stream /isaac-sim/runheadless.sh" in kit
    for token in (f"/publicIp={host}", "/signalPort=49123", "/streamPort=47989", "/hideUi=true"):
        assert token in kit


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
def test_viewer_timeout_reports_error(stream_checkout):
    result = launch_stream(stream_checkout, "", 1, "auto")
    assert result.returncode != 0
    assert "timed out after 1s" in result.stderr.lower()
    assert "alice-sim-owv-demo" in result.stderr
    assert "Viewer:" not in result.stdout


def test_post_hook_respects_setup_environment_and_command_line(stream_checkout):
    root = stream_checkout
    (root / "setup.toml").write_text('[environment]\nenv_1="ISAAC_CONFIG=setup-stream.toml"')
    env = dict(os.environ, FILE_PATH=str(root), POST_RUN_DRYRUN="1")
    (root / "setup-stream.toml").write_text('[stream]\npublic_ip="from-setup"')
    (root / "cli.toml").write_text('[stream]\npublic_ip="from-cli"')
    for options, host in (([], "from-setup"), (["--", "launcher", "--config", "cli.toml"], "from-cli")):
        result = subprocess.run(["bash", "script/hooks/post/run.sh", "-t", "stream", "-d", *options],
                                cwd=root, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert f"SIGNALING_SERVER={host}" in result.stdout


def test_detached_hook_rejects_viewer_switching_ports(stream_checkout):
    root = stream_checkout
    (root / "config/config.local.toml").write_text('[stream]\npublic_ip="localhost"\nserve_port=55443')
    result = subprocess.run(["bash", "script/hooks/post/run.sh", "-t", "stream", "-d"],
                            cwd=root, env=dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                                               FILE_PATH=str(root), LOG_PORT="55444"),
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "55444" in result.stderr and "serve_port 55443" in result.stderr
    assert "Viewer:" not in result.stdout


def test_stream_validates_model_search_roots_in_isaac(stream_checkout):
    root = stream_checkout
    selected = root / "lab.toml"
    selected.write_text('[stream]\npublic_ip="localhost"\n[models]\nsearch_path=["missing-models"]')
    (root / "script/run.sh").write_text("#!/bin/sh\nexit 0\n")
    (root / "script/exec.sh").write_text('#!/bin/sh\nshift 2\nexec "$@"\n')
    result = subprocess.run(["just", "run", "stream", "--config", str(selected)], cwd=root,
                            env=dict(os.environ, PYTHONPATH=str(root / "framework")), capture_output=True, text=True)
    assert result.returncode != 0
    for detail in (str(selected), "models.search_path", "missing-models", "existing directories"):
        assert detail in result.stderr
