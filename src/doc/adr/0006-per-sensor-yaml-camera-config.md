# ADR-0006 — Per-sensor-type YAML config

The original camera configuration used one YAML file per sensor type. Sensors now come from the model USD. Use [`classify_sensors(stage)`](../../../framework/isaac_devkit/sensor_dispatch.py) to discover them and [`setup_output`](../../../framework/isaac_devkit/output.py) to subscribe to their data.

[Original decision in isaac_physics_test](https://github.com/ycpss91255-lab/isaac_physics_test/blob/30e83246d4ae3f4180a3a04cd5131c16c0aa5f4f/src/doc/adr/0006-per-sensor-yaml-camera-config.md)
