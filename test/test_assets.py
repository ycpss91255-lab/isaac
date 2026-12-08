from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile

ASSETS: dict[str, dict[str, str]] = {
    "jetbot": {
        "url": (
            "https://omniverse-content-production.s3-us-west-2.amazonaws.com"
            "/Assets/Isaac/4.2/Isaac/Robots/Jetbot/jetbot.usd"
        ),
        "filename": "jetbot.usd",
        "sha256": (
            "4bc3d23936b2677f1274e450933855f4d7edce85032fd0ec02d7191c4b25f6f1"
        ),
    },
    "nvidia_cube": {
        "url": (
            "https://omniverse-content-production.s3-us-west-2.amazonaws.com"
            "/Assets/Isaac/4.2/Isaac/Props/Blocks/nvidia_cube.usd"
        ),
        "filename": "nvidia_cube.usd",
        "sha256": (
            "0d0f5cc395883c4e81b6ef11aa5f0fa3732b467e3860d139466142d60bd0d803"
        ),
    },
}

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _default_cache_dir() -> Path:
    env = os.environ.get("ISAAC_TEST_ASSET_CACHE")
    if env:
        return Path(env)
    return _REPO_ROOT / ".cache" / "test-assets"


def _download(url: str, dest: Path) -> None:
    urllib.request.urlretrieve(url, str(dest))


def _verify_sha256(path: Path, expected: str) -> None:
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise RuntimeError(
            f"SHA-256 mismatch for {path.name}: "
            f"expected {expected}, got {actual}"
        )


def fetch_test_asset(
    name: str,
    *,
    cache_dir: Path | None = None,
    verify: bool = True,
) -> Path:
    if name not in ASSETS:
        raise KeyError(
            f"Unknown test asset {name!r}: "
            f"registered assets are {sorted(ASSETS)}"
        )

    info = ASSETS[name]
    if cache_dir is None:
        cache_dir = _default_cache_dir()

    dest = cache_dir / info["filename"]

    if dest.exists():
        if not verify:
            return dest
        try:
            _verify_sha256(dest, info["sha256"])
        except RuntimeError:
            dest.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        else:
            return dest

    cache_dir.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=cache_dir, prefix=dest.name + ".", suffix=".part", delete=False) as temp:
        part = Path(temp.name)
    try:
        try:
            _download(info["url"], part)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to download test asset {name!r} from {info['url']}: {exc}"
            ) from exc
        if verify:
            _verify_sha256(part, info["sha256"])
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)

    return dest
