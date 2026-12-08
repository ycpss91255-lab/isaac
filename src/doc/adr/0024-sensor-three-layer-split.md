# ADR-0024 — Sensor creation, discovery and ROS publishing

The original design split YAML configuration, prim creation and ROS publishing across three modules. Sensors are now authored in USD. [`classify_sensors(stage)`](../../../framework/isaac_devkit/sensor_dispatch.py) discovers sensor prims at runtime, and [`setup_output`](../../../framework/isaac_devkit/output.py) connects readers to Python callbacks. For ROS publication, use the downstream `isaac_ros_io` plugin. [isaac_ros_io#21](https://github.com/ycpss91255-lab/isaac_ros_io/issues/21)

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0024-sensor-three-layer-split.md)
