# ADR-0018 — Isaac Lab scene-spawn backend

Status: Superseded by [ADR-0026](0026-drop-isaac-lab-dependency.md).

The base starts Kit with [`isaacsim.SimulationApp` in the driver](../../../framework/isaac_devkit/driver.py) and composes scenes with [Isaac Sim Core Experimental](../../../framework/isaac_devkit/scene.py). Workloads that require Isaac Lab use [isaac_lab](https://github.com/ycpss91255-lab/isaac_lab).

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0018-adopt-isaac-lab-sim-utils-spawn-backend.md)
