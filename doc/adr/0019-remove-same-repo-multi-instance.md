# One running simulation per checkout

Each simulation uses its own checkout, image tag and Compose project. The former instance selector shared one checkout and added port overlays, cache directories and viewer naming rules to the run and stop hooks. Its main use was to avoid collisions during concurrent tests. Isolating the checkout also isolates those resources and keeps the regular launch procedure the same for each run.

The [pre-run hook](../../script/hooks/pre/run.sh) validates the checkout identity and bind mounts and prepares the cache. For a stream run, the [post-run hook](../../script/hooks/post/run.sh) starts the viewer for that stack. Follow the [launch guide](../../README.md) to start the simulator.

Use the [checkout isolation guide](../operations.md#one-image-and-one-compose-project-per-checkout) for concurrent runs. The design for orchestrating multiple Compose projects lives in [multi_run#15](https://github.com/ycpss91255-lab/multi_run/issues/15).
