import json
import os
import sys

from isaac_devkit.config import ConfigError, Settings, load_config, parse_config_arg
from isaac_devkit.driver import physics_engine_kit_args


def stream_command(settings, rest):
    from isaac_devkit.stream import stream_kit_args

    return ["/isaac-sim/runheadless.sh", "-v", "--/app/livestream/nvcf/quitOnSessionEnded=false",
            *stream_kit_args(settings), *physics_engine_kit_args(settings.physics_engine),
            *settings.kit_extra_args, *rest]


def launcher_command(options):
    launcher, *options = options
    built_in = []
    if "--" in options:
        separator = options.index("--")
        built_in, options = options[:separator], options[separator + 1:]
    settings = load_config(argv=options)
    _, rest = parse_config_arg(options)
    if launcher == "/isaac-sim/runheadless.sh":
        args = stream_command(settings, [*built_in, *rest])
    else:
        args = [launcher, *built_in, *physics_engine_kit_args(settings.physics_engine),
                *settings.kit_extra_args, *rest]
    return args


def main():
    options = sys.argv[1:]
    dry_run = options[:1] == ["--dry-run"]
    if dry_run:
        options = options[1:]
    if not options:
        sys.exit("usage: python -m isaac_devkit.launch_kit [--dry-run] LAUNCHER [ARG ...]")
    if options[0] == "--resolved-stream":
        settings = Settings(**json.loads(options[1]))
        settings.validate_model_paths()
        args = stream_command(settings, [])
    else:
        args = launcher_command(options)
    if dry_run:
        print(*args, sep="\n")
        return
    os.execv(args[0], args)


if __name__ == "__main__":
    try:
        main()
    except ConfigError as exc:
        sys.exit(f"ConfigError: {exc}")
