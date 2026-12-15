import ipaddress
import re
import subprocess

from isaac_devkit.config import ConfigError


def lan_ip():
    def ip_output(*args):
        return subprocess.check_output(["ip", "-4", *args], text=True, stderr=subprocess.DEVNULL)

    try:
        routes = ip_output("route", "show", "default").splitlines()
        candidates = []
        for route in routes:
            device = re.search(r"\bdev (\S+)", route)
            if device:
                metric = re.search(r"\bmetric (\d+)", route)
                candidates.append((int(metric[1]) if metric else 0, device[1], route))
        for _, device, route in sorted(candidates):
            source = re.search(r"\bsrc ([\d.]+)", route)
            if source:
                return str(ipaddress.IPv4Address(source[1]))
            addresses = ip_output("-o", "addr", "show", "dev", device, "scope", "global")
            address = re.search(r"\binet ([\d.]+)/", addresses)
            if address:
                return str(ipaddress.IPv4Address(address[1]))
    except (OSError, subprocess.CalledProcessError, ValueError):
        pass
    raise ConfigError("Cannot detect default-route IPv4. Set [stream] public_ip in "
                      "config/config.local.toml.")


def viewer_host(settings):
    return lan_ip() if settings.stream_public_ip == "auto" else settings.stream_public_ip


def stream_kit_args(settings):
    prefix = "--/exts/omni.kit.livestream.app/primaryStream"
    return [
        f"--/app/window/hideUi={str(settings.stream_ui == 'scene').lower()}",
        f"{prefix}/signalPort={settings.stream_signal_port}",
        f"{prefix}/streamPort={settings.stream_media_port}",
        f"{prefix}/publicIp={viewer_host(settings)}",
    ]
