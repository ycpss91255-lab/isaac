# ADR-0016 — Per-instance bring-up

[ADR-0019](0019-remove-same-repo-multi-instance.md) retired the same-checkout instance selector. Each running instance has its own checkout, image tag and Compose project. Follow the [checkout isolation guide](../../../doc/operations.md#one-image-and-one-compose-project-per-checkout).

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0016-base-native-per-instance-via-run-instance-and-hooks.md)
