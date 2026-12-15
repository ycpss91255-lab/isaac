import os
import sys

from isaac_devkit.config import ConfigError, load_config, parse_config_arg
from isaac_devkit.driver import physics_engine_kit_args


def main():
    options = sys.argv[1:]
    dry_run = options[:1] == ["--dry-run"]
    if dry_run:
        options = options[1:]
    if not options:
        sys.exit("usage: python -m isaac_devkit.launch_kit [--dry-run] LAUNCHER [ARG ...]")
    launcher, *options = options
    built_in = []
    if "--" in options:
        separator = options.index("--")
        built_in, options = options[:separator], options[separator + 1:]
    settings = load_config(argv=options)
    _, rest = parse_config_arg(options)
    args = [launcher, *built_in, *physics_engine_kit_args(settings.physics_engine),
            *settings.kit_extra_args, *rest]
    if dry_run:
        print(*args, sep="\n")
        return
    os.execv(launcher, args)


if __name__ == "__main__":
    try:
        main()
    except ConfigError as exc:
        sys.exit(f"ConfigError: {exc}")
