# ADR-0020 — URDF to USD ingestion

[ADR-0026](0026-drop-isaac-lab-dependency.md) moved URDF conversion to [asset_converter](https://github.com/ycpss91255-lab/asset_converter). The [scene API](../../../framework/isaac_devkit/scene.py) consumes converted USD. The converter maintainers can evaluate the historical mesh, collision, joint and importer guidance in [asset_converter#121](https://github.com/ycpss91255-lab/asset_converter/issues/121).

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0020-urdf-usd-ingestion-fidelity.md)
