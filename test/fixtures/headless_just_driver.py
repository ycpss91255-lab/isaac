"""Custom scene driver exercised by the headless just acceptance job."""

from isaac_devkit.driver import IsaacDriver


class HeadlessJustDriver(IsaacDriver):
    def main(self) -> None:
        print(f"[headless_just_driver] usd={self.USD}", flush=True)
