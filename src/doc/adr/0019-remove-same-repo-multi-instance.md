# ADR-0019 — One running simulation per checkout

Each running simulation uses its own checkout, image and Compose project. With an isolated checkout, `just docker run -t stream -d` starts the stream service and its viewer. The [pre-run hook](../../../script/hooks/pre/run.sh) checks the checkout identity and mounts, prepares cache directories and rejects missing bind sources. Follow the [launch guide](../../../README.md) to start Kit, then use `just docker stop` to stop the stack. See the [checkout isolation guide](../../../doc/operations.md#one-image-and-one-compose-project-per-checkout) for concurrent runs.

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/3812c094dce9611178ca3325da6243545219070c/src/doc/adr/0019-remove-same-repo-multi-instance.md)
