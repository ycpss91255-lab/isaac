# Sim-runtime stages

Use `stream` when an operator needs to observe a standalone driver through WebRTC. Use `headless` for batch runs. Both run the same driver. A separate inference stage would duplicate the headless image and its runtime settings. This was the rationale for the stage rename in [#69](https://github.com/ycpss91255-lab/isaac/issues/69).

A remote viewer needs the correct signaling address. Local and remote viewers use the same image because the address is supplied at runtime.

The [Dockerfile](../../Dockerfile) also defines the local desktop `gui` stage and the `devel-test` stage for CI. The [stage settings](../../setup.toml) configure GPU access for the tests. Follow the [launch guide](../../README.md) for the commands for each mode.
