import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit


def install_plugin(source, settings, staging):
    """Check out one exact tag into a directory named after its repository."""
    version = settings.get("version") if isinstance(settings, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"{source}: expected a nonempty version tag")

    if re.fullmatch(r"[\w.-]+/[\w.-]+", source, re.ASCII):
        url = f"https://github.com/{source.removesuffix('.git')}.git"
    else:
        url = source
    parsed = urlsplit(url)
    name = Path(parsed.path).name.removesuffix(".git")
    if not url.startswith(("file://", "https://")) or not re.fullmatch(
        r"[\w-][\w.-]*", name
    ):
        raise ValueError(f"{source}: expected owner/repo or a Git repository URL")

    checkout = staging / name
    try:
        checkout.mkdir()
        git = ["git", "-C", checkout]
        ref = f"refs/tags/{version}"
        subprocess.run([*git, "check-ref-format", ref], check=True)
        subprocess.run([*git, "init", "--quiet"], check=True)
        subprocess.run(
            [*git, "fetch", "--quiet", "--depth=1", "--no-tags", "--", url, ref],
            check=True,
        )
        subprocess.run([*git, "checkout", "--quiet", "--detach", "FETCH_HEAD"], check=True)
        shutil.rmtree(checkout / ".git")
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"{source}: cannot install tag {version!r}: {exc}") from exc


def install_plugins(config, destination):
    """Publish the plugin directory after every configured checkout succeeds."""
    with config.open("rb") as stream:
        plugins = tomllib.load(stream).get("plugins", {})
    if not isinstance(plugins, dict):
        raise TypeError("expected a [plugins] table")
    if not plugins:
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / "plugins"
        staging.mkdir()
        for source, settings in plugins.items():
            install_plugin(source, settings, staging)
        staging.rename(destination)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Install tagged Git plugin sources from the [plugins] table "
            "of a build config."
        )
    )
    parser.add_argument("config", type=Path, help="TOML file containing [plugins]")
    parser.add_argument("destination", type=Path, help="new or empty plugin directory")
    args = parser.parse_args()
    try:
        install_plugins(args.config, args.destination)
    except (OSError, TypeError, ValueError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
