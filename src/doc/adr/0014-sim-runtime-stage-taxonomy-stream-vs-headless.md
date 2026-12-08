# ADR-0014 — Isaac Sim runtime stages

The [Dockerfile](../../../Dockerfile) defines three simulation modes. Use `gui` for a local desktop, `headless` for batch runs, and `stream` for WebRTC viewing. The separate `devel-test` stage runs the GPU tests with the [test-stage settings](../../../setup.toml). See the [launch guide](../../../README.md) for commands and translations.

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/3812c094dce9611178ca3325da6243545219070c/src/doc/adr/0014-sim-runtime-stage-taxonomy-stream-vs-headless.md)
