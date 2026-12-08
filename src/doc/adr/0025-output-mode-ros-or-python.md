# ADR-0025 — ROS or Python output mode

Superseded. The global mode switch was removed in [isaac#593](https://github.com/ycpss91255-lab/isaac/issues/593). Use [`setup_output`](../../../framework/isaac_devkit/output.py) to register Python callbacks. For ROS output, load `isaac_ros_io` through [`ISAAC_IO_PLUGIN`](../../../doc/operations.md#startup-plugin-isaac_io_plugin). The historical ROS wiring and DDS design are available in [isaac_ros_io#21](https://github.com/ycpss91255-lab/isaac_ros_io/issues/21).

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0025-output-mode-ros-or-python.md)
