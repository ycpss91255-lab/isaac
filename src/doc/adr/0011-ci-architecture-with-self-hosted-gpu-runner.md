# ADR-0011 — Hosted and GPU CI

Hosted jobs exercise code that runs without Isaac Sim. GPU jobs exercise the simulator. The [main workflow](../../../.github/workflows/main.yaml) selects scopes for each event and collects required results in `gate`. The [test inventory](../../../doc/test/TEST.md) lists the suites by scope.

Earlier job names, timing samples and runner deployments are preserved in the historical record. For the shared GPU workflow, see [.github#92](https://github.com/ycpss91255-lab/.github/issues/92).

[Full historical decision](https://github.com/ycpss91255-lab/isaac/blob/cc745b51220b9447c8ffa099a5fb9792cb9ff16e/src/doc/adr/0011-ci-architecture-with-self-hosted-gpu-runner.md)
