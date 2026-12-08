import argparse
import sys

from _kit_boot import time_kit_boot


def _main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script-dir", required=True)
    parser.add_argument("--usd-path", required=True)
    args = parser.parse_args()

    sys.path.insert(0, args.script_dir)

    try:
        from isaac_devkit.driver import IsaacDriver  # noqa: E402

        usd_path = args.usd_path

        class _MinimalDriver(IsaacDriver):
            USD = usd_path

            def main(self) -> None:
                print("[OK] minimal driver main reached", flush=True)
                self._should_quit = True

        with time_kit_boot():
            _MinimalDriver().run()
    except Exception as exc:  # noqa: BLE001
        print(f"[RAISED] {type(exc).__name__}: {exc}", flush=True)
        raise


if __name__ == "__main__":
    _main()
