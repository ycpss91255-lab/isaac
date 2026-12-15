import argparse
import importlib.util
import os
import signal
import sys
import threading
from pathlib import Path

from isaac_devkit.config import launch_arguments
from isaac_devkit.default_driver import DefaultSceneDriver
from isaac_devkit.driver import IsaacDriver, resolve_scene_usd
from isaac_devkit.output_hub import KINDS
from isaac_devkit.scene_outputs import OutputSceneDriver


def load_driver_class(driver_path: str | Path) -> type[IsaacDriver]:
    path = Path(driver_path).resolve()
    name = f"_isaac_scene_driver_{path.stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot load Python driver from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    classes = {
        cls
        for cls in vars(module).values()
        if isinstance(cls, type)
        and cls.__module__ == module.__name__
        and issubclass(cls, IsaacDriver)
    }
    if len(classes) != 1:
        raise ValueError(
            f"{path} must define exactly one IsaacDriver subclass, found {len(classes)}"
        )
    return classes.pop()


def build_driver(
    usd_path: str | Path, driver_path: str | Path | None = None
) -> IsaacDriver:
    if driver_path is None:
        return DefaultSceneDriver(usd_path)
    driver = load_driver_class(driver_path)()
    if not driver.USD:
        driver.USD = resolve_scene_usd(usd_path)
    return driver


def main(argv: list[str] | None = None) -> None:
    with launch_arguments(argv) as rest:
        _run_scene(rest)


def _run_scene(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        description="Launch a USD scene with the default driver or a user-defined IsaacDriver.",
        epilog="Use --config FILE to select runtime settings.",
    )
    parser.add_argument("usd", help="USD file path or remote URI to open")
    parser.add_argument("--ground", action="store_true",
                        help="Add a ground plane and three static obstacles in front of the robot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--driver", help="Python file defining one IsaacDriver subclass")
    mode.add_argument("--outputs", metavar="KINDS",
                      help=f"Print samples once per second. Comma-separated: {', '.join(KINDS)}")
    args = parser.parse_args(argv)
    if args.outputs is None:
        driver = build_driver(args.usd, driver_path=args.driver)
    else:
        kinds = tuple(dict.fromkeys(kind.strip() for kind in args.outputs.split(",")))
        if any(kind not in KINDS for kind in kinds):
            parser.error(f"--outputs expects a comma-separated selection from {', '.join(KINDS)}")
        driver = OutputSceneDriver(args.usd, kinds)
    driver.ground = args.ground
    driver.run()


def wait_for_host_stop() -> None:
    os.read(0, 1)
    os.kill(os.getpid(), signal.SIGTERM)


if __name__ == "__main__":
    if os.environ.pop("ISAAC_SCENE_CONTROL_STDIN", None) == "1":
        threading.Thread(target=wait_for_host_stop, daemon=True).start()
    main()
