# ADR-0017 — Isaac base and downstream framework contract

Downstream projects pin the base as a submodule and mount its [Python framework](../../../framework/isaac_devkit/) into the simulator. The submodule revision selects the API. Applications own their drivers, assets and I/O plugins. The original convergence plan and milestones are recorded in [software_factory#16](https://github.com/ycpss91255-lab/software_factory/issues/16).

Newly created ROS applications supply their own ament package. The original ROS 2 application templates are archived in [isaac_ros_io#18](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18).

## Driver and scene API (original sections 3–5 and 9)

The [`IsaacDriver`](../../../framework/isaac_devkit/driver.py) opens its `USD` stage and calls the subclass hooks `setup(stage)`, `main()` and `shutdown()`. The [scene loader](../../../framework/isaac_devkit/scene.py) resolves model paths and builds scenes from USD assets. Sensor definitions and materials come from the asset. The [sensor dispatcher](../../../framework/isaac_devkit/sensor_dispatch.py) discovers sensors on the stage.

## I/O and import safety (original sections 6 and 8)

Python is the external interface. [`setup_output`](../../../framework/isaac_devkit/output.py) delivers sensor readings to registered callbacks. The driver loads an optional `ISAAC_IO_PLUGIN` before playback. Middleware lives with the downstream consumer. See [ADR-0023](0023-python-sole-external-interface.md) for the dependency direction.

Framework modules can be imported before Kit starts. Simulator imports stay inside functions, and ROS dependencies stay in downstream plugins. The [import-safety tests](../../../test/unit/pytest/test_import_safety.py) exercise this contract.

## Test contract (original section 7)

Hosted tests cover the framework without starting Kit. GPU integration tests run against Isaac Sim. The [test inventory](../../../doc/test/TEST.md) and [collection floors](../../../test/pytest-baseline.txt) are maintained with the suites.

## Amendment: Isaac Lab spawn backend

[ADR-0026](0026-drop-isaac-lab-dependency.md) retired the backend adopted in [ADR-0018](0018-adopt-isaac-lab-sim-utils-spawn-backend.md). The driver starts `isaacsim.SimulationApp` and scene composition uses Isaac Sim Core Experimental. [ADR-0020](0020-urdf-usd-ingestion-fidelity.md) records the handoff of URDF conversion.

## Earlier decisions

[ADR-0006](0006-per-sensor-yaml-camera-config.md), [ADR-0008](0008-l2-l3-physics-level-vocabulary-and-coexistence-rules.md) and [ADR-0010](0010-isaac-dev-kit-standardized-development-environment.md) lead to the original sensor, physics and development-kit decisions. The [physics decision index](https://github.com/ycpss91255-lab/isaac_physics_test/tree/main/src/doc/adr) also includes ADR-0001 through ADR-0004 and ADR-0021. The [architecture index](../../../doc/arch/overview.html#decisions) lists the ADRs retained here.

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0017-isaac-base-repo-convergence-contract.md)
