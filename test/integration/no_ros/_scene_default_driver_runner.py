import json
import sys
from pathlib import Path
from unittest.mock import patch


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))
    from isaac_devkit import run_scene
    from isaac_devkit.default_driver import DefaultSceneDriver
    from isaac_devkit.scene_outputs import OutputSceneDriver

    inspecting = "--outputs" in sys.argv[1:]
    driver_class = OutputSceneDriver if inspecting else DefaultSceneDriver
    playback = driver_class.main

    def open_fixture(driver):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pytest"))
        from _usd_sensor_fixtures import write_sensor_scene

        path = Path(driver.USD)
        if path.exists():
            raise FileExistsError(path)
        write_sensor_scene(path)
        return DefaultSceneDriver._open_stage(driver)

    def observe_main(driver):
        import omni.timeline
        import omni.usd

        stage = omni.usd.get_context().get_stage()
        prim = stage.GetDefaultPrim()
        timeline = omni.timeline.get_timeline_interface()
        start = timeline.get_current_time()
        update = driver._app.update
        ticks = 0

        def observed_update():
            nonlocal ticks
            update()
            ticks += 1
            if ticks == (180 if inspecting else 20):
                driver._should_quit = True

        with patch.object(driver._app, "update", observed_update):
            playback(driver)

        report = {
            "usd": stage.GetRootLayer().realPath,
            "default_prim": str(prim.GetPath()) if prim.IsValid() else None,
            "updates": ticks,
            "playing": timeline.is_playing(),
            "start": start,
            "end": timeline.get_current_time(),
            "ros_modules": sorted(
                name for name in sys.modules
                if name == "rclpy" or name.startswith(("rclpy.", "isaacsim.ros2"))
            ),
        }
        print("[SCENE] " + json.dumps(report), flush=True)

    with patch.object(driver_class, "main", observe_main):
        if inspecting:
            with patch.object(OutputSceneDriver, "_open_stage", open_fixture):
                run_scene.main(sys.argv[1:])
        else:
            run_scene.main(sys.argv[1:])


if __name__ == "__main__":
    main()
