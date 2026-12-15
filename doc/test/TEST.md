# TEST.md

**269 tests** total (bats). Hosted pytest collects **2146 tests**.

Run `just test hosted` for the Docker-hosted suite. At release time, `just test coverage-badge v1.0.0` runs the same suite and writes `doc/badge/coverage.svg` after the test, coverage and collection gates pass. Supply the version being measured. The badge shows combined pytest line coverage for `framework/isaac_devkit` and `script/ci` to two decimal places, matching the pytest-cov gate. The badge tests check the displayed value against a pytest-cov JSON total and reject partial suites.

`docs-readme-dev-commands` runs the README development commands on a GitHub-hosted CPU runner. It checks that `just --list --list-submodules` lists the expected recipes and modules, requires both `just test` and `just test hosted` to report the exact hosted baseline, then verifies badge generation in a temporary checkout.

`docs-base-commands` runs the documented base recipes in a temporary Git clone on a GitHub-hosted CPU runner. It checks module listings and help, setup reads and writes, drift detection, reset backups, cancelling the TUI, base maintenance and template creation. Deploy coverage exercises the non-interactive confirmation because the Isaac Dockerfile has no default `runtime` deploy stage. The job checks the prune preview everywhere. Only an ephemeral GitHub-hosted runner prunes real networks and verifies that the unused fixture disappears while the attached network survives.

To check the Python CLI descriptions with docstrings stripped, run `python -m pytest test/unit/pytest/test_cli_help.py` in the hosted test container. Each case runs a CLI with `python -OO` and `--help`, checks that it succeeds, and looks for the command description in stdout.

In the test container, run `/isaac-sim/python.sh -m pytest --fixtures -v test/unit/pytest/` to find the file and line where each hosted fixture is defined.

The [user command table](COMMANDS.md) links each covered command to its CI workflow and records known gaps. Edit `doc/test/commands.toml` and run `python3 script/ci/commands_table.py --write` to regenerate it.

## Runtime configuration coverage

| Key | Tests in `test_config.py` | Runtime coverage |
| --- | --- | --- |
| `physics.engine` | `test_physics_engine_accepts_supported_values`, `test_physics_engine_rejects_invalid_values` | `test_kit_launcher_executes_configured_argv` checks both engines at Kit launch. The GPU tests in `test_driver_joint_motion.py` and `test_gui_runtime.py::test_create_cube` check the active engine. |
| `models.search_path` | `test_models_search_path_preserves_entries_and_resolves_roots`, `test_models_search_path_rejects_invalid_values`, `test_models_search_path_warns_for_missing_directory`, `test_models_search_path_reports_searched_roots_for_missing_model` | `test_scene_resolves_robot_usd_from_mount` resolves the robot USD from a scene YAML file. |
| `kit.extra_args` | `test_kit_extra_args_preserves_tokens`, `test_kit_extra_args_rejects_invalid_values` | `test_kit_args_use_launch_config` checks token boundaries. `test_extra_arg_is_visible_in_carb_settings` and `test_marker_absent_with_empty_extra_args` check the resulting Kit settings. |

For all three keys, `test_config.py` checks base and local layers, explicit overrides, missing files and keys, empty files, parser errors and the one-line-per-value CLI.

## Tests by group (isaac#434)

CI runs per scope, so every test belongs to exactly one group: core (framework, shared Docker layers, shared scripts, CI tooling), gui, stream, headless, docs. A pytest module declares its group with a module-level `pytestmark = pytest.mark.<group>` (select with `pytest -m <group>`); a bats spec with `# bats file_tags=<group>` (select with `bats --filter-tags <group>`). A test with no group fails collection (`test/group_markers.py`) and the static check (`script/ci/scope_groups.py check`, pinned by `test_test_groups.py`). Floors per group are in `test/pytest-baseline.txt`; `test_test_groups.py` pins this table to the specs and to the baseline file.

To trace a change to a test floor, run `git log -p -- test/pytest-baseline.txt` from the repository root. Each patch shows the previous and new values alongside the commit message.

| Group | bats | pytest hosted | pytest GPU | Total |
|-------|-----:|--------------:|-----------:|------:|
| core | 129 | 1679 | 57 | 1865 |
| gui | 0 | 26 | 2 | 28 |
| stream | 127 | 140 | 0 | 267 |
| headless | 13 | 48 | 0 | 61 |
| docs | 0 | 253 | 0 | 253 |

The hosted counts above are the configured floors. The GUI configuration and PR policy checks (#428) run in `core` and read repository files. When the headless scope is selected, `headless-unit` runs `./test/assert_pytest_baseline.sh --group headless` and reports the 48 wiring tests by node ID. The GPU boot check (#461), the acceptance jobs, and `gate` depend on this hosted job.

Run `python -m pytest test/unit/pytest/test_isaac_driver.py -k scene_summary` in the hosted test container to check the single startup line against a stage with two articulation roots and a stage without a default prim. The cases check the USD path, prim counts and timeline state after warm-up.

Run `python -m pytest test/unit/pytest/test_isaac_driver.py -k 'TestAlignStageTimeCodes or test_run_walks_lifecycle_in_order'` in the hosted test container to check session-layer timing and Kit timeline synchronization before playback. The cases cover the first physics scene, the 60 Hz fallback, and matching or mismatched authored rates.

The hosted core tests in `test_run_scene_just.py` launch a scene driver in a separate process session. They send Ctrl+C to the foreground group or SIGTERM to `just` alone and verify that the driver handles shutdown and the scene PID exits.

To check the vendored commands and Isaac recipes together, run `python -m pytest test/unit/pytest/test_base_just_commands.py test/unit/pytest/test_isaac_just_commands.py` in the hosted test container.

The scene output checks exercise `just run scene` argument forwarding, articulation discovery and the output callback through to terminal JSON. In the test container, run `/isaac-sim/python.sh -m pytest test/integration/no_ros/test_scene_default_driver.py::test_scene_outputs_inspect_authored_sensors` to verify the RGB, depth, IMU and lidar summaries against a generated USD sensor rig.

Run `python -m pytest test/unit/pytest/test_isaac_driver.py -k physics_variant_warning` in the hosted test container to check the stage-load warning. An unselected `Physics` variant set on a nested prim must report its path and available variants. An explicit `none` selection and an unrelated variant set must both load quietly.

Run `python -m pytest test/unit/pytest/test_run_scene.py -k ground` in the hosted test container to check the CLI with and without `--ground`, collider paths, placement in stage units, and preservation of the source USD.

The core hosted shell startup test applies both configuration layers to a temporary home and starts interactive Bash. It checks that a drop-in sets a shell variable and that the legacy `swc` function is absent.

## Headless just command acceptance (#834)

The GPU job runs the commands below in a fresh release tree. After `just docker run -t headless --build -d`, it checks that the project’s headless service is running and stops it before the foreground exit-code check. The job skips the test-stage build report because `--build` silently skips that build when the repository has no root `build.sh` (ycpss91255-lab/base#1549). It sends SIGINT after the foreground headless service starts on a project-owned bridge and checks that the container and network disappear. With `--no-rm` the container survives. By default, the job then runs `just docker stop` to tear down the project.

Set `ISAAC_CI_DAEMON_PRUNE=1` to exercise `just docker stop --prune`. The gate skips this check and its fixture wait pending owner approval. The command removes the project container and prunes unused networks older than 10 minutes and dangling images older than 24 hours across the Docker daemon. When enabled, the job waits for a labelled orphan network to reach the cutoff and loads an untagged scratch image with an older creation timestamp. It verifies that both fixtures disappear and that another project's decoy container survives.

The job restores host networking for the `start`, scene and stream commands. It compares project container IDs and the headless image ID across `start -h`. For plain `start`, it checks that the devel image build precedes the run and observes the running project container before exiting its shell. For `start --no-cache`, it checks the actual Compose build arguments. For bare `just docker run`, it observes the devel service, exits its shell and checks that the project has no remaining containers. The job checks that non-TTY Bash exits successfully and that a line piped into Bash through `exec -i` produces the marker in the container output. Both run and exec must forward exit code 7. From a pseudo-terminal, the job checks that `-T` disables the container TTY and `-i` enables it. The container runtime must report the missing executable named after `--`.

Scene checks cover the missing-container error, playback of the percent-encoded HTTP fixture and the README’s Nova Carter scene, the stage-open error for a missing URL and the USD passed to the custom driver. The driver has a five-minute timeout. On failure, cleanup saves stdout and stderr from each remaining project container to `artifacts/headless-just-commands/<container-name>.log` before removing containers. The stream lifecycle checks `-vv` hook traces and verifies that the viewer shares the run-scoped Compose project label.

```bash
just setup slug
just docker setup set --local project.name "$project"
just docker setup set --local deploy.gpu_mode force
just docker setup set --local network.mode bridge
just docker setup set --local network.network_name acceptance
just docker setup apply
just run scene "$usd"
just docker build -t headless
just docker run -t headless --build -d
just docker stop
just docker run -t headless -- bash -c 'exit 7'
just docker run -t headless
just docker run -t headless --no-rm
if [[ "${ISAAC_CI_DAEMON_PRUNE:-}" == 1 ]]; then  # Gate skips this branch pending owner approval.
  just docker stop --prune
else
  just docker stop
fi
just docker setup remove --local network.network_name
just docker setup remove --local network.mode
just docker setup apply
just docker start -h
just docker start <"$scratch/start-input" 3>&- >"$artifacts/start.log" 2>&1 &
just docker start --no-cache -vv </dev/null
just docker run <"$scratch/run-input" 4>&- >"$artifacts/run-foreground.log" 2>&1 &
just docker run -t headless -d
just docker exec -T -t headless bash -lc true
printf 'echo isaac-exec-i-ok\n' | just docker exec -i -t headless bash >"$artifacts/exec-i.log"
just docker exec -T -t headless -- bash -c 'exit 7'
just docker exec -T -t headless test ! -t 1
just docker exec -i -t headless bash -c "test -t 0 && test -t 1"
just docker exec -T -t headless -- --version
just docker exec -T -t headless env PYTHONUNBUFFERED=1 bash -s >"$artifacts/http.log" 2>&1 <<'HTTP' &
python3 -m http.server --bind 127.0.0.1 --directory test/fixtures/readme-models 0
HTTP
just run scene "$remote_url"
readme_remote_scene=$(grep -Ex 'just run scene https://[^ ]+/nova_carter\.usd --ground --outputs [a-z0-9_,]+' README.md)
read -r -a readme_remote_command <<<"$readme_remote_scene"
python3 "$root/script/ci/headless_readme_acceptance.py" "$artifacts/nova-carter.log" "${readme_remote_command[3]}" -- "${readme_remote_command[@]}"
just run scene "$unreachable_url"
timeout -k 30s 5m just run scene "$usd" --driver test/fixtures/headless_just_driver.py --config "$runtime"
just docker build -t stream -vv
just docker exec -T -t headless python3 - >"$scratch/viewer-port" <<'PY'
import socket

with socket.socket() as sock:
    sock.bind(("0.0.0.0", 0))
    print(sock.getsockname()[1])
PY
just docker run -t stream -d -vv
just docker stop -vv
```

## Local pre-push timing (#672)

Run `./script/test --changed` from the checkout root for lint and the affected hosted groups, or `./script/test --all` for the full hosted suite. To check each outgoing branch before pushing, enable the hook with `git config --local core.hooksPath .githooks`. The hook compares existing branches to their remote tip and new branches to the remote main branch. Set `ISAAC_TEST_BASE` to override the comparison base.

The `test` service includes pytest, PyYAML and pytest-cov in Isaac Sim's bundled Python. To build the test image and run one GPU integration case:

```bash
just docker build -t test
just docker run -t test -- /isaac-sim/python.sh -m pytest test/integration/pytest/test_camera_headless.py
```

A local filesystem remote received a dry-run push of a branch with one comment
added to `script/host_yaml.sh`. With the standard `python:3.12` image already
present, `git -c core.hooksPath=.githooks push --dry-run origin HEAD` took
65.48 seconds (one wall-clock sample, exit 0). The hook now checks 60 stream and 167
docs tests against their group floors. The 1–2 minute target includes
worktree creation, Docker startup, dependency installation and cleanup.

## RC and patch release checks (#673)

On a tag push such as `v1.2.0-rc1` or `v1.2.3`, inspect the following results before release:

- `changes` selects all five groups. The docs, core, GUI, stream and headless hosted jobs and the full stage build with Bats succeed.
- GUI runtime, headless smoke and headless just command acceptance succeed. Both `core-gpu` (functional pytest and UID matrix) and `core-gpu-perf` (exclusive timing checks) succeed. The official startup, asset/deprecated, core, sensors and native Python suites succeed.
- Both `stream-smoke` and `stream-visual-e2e` succeed. Each GPU caller receives `ISAAC_CI_COLD_CACHE=1`. Jobs using the shared cache helper log `cache mode: cold`, start empty and preserve the seed. GUI already uses disposable container state.
- `gate` reports success for every required result before `release` can run. A missing, skipped, cancelled or failed job blocks publication.
- Before creating the GitHub Release, `release` downloads the current run’s `stream-visual-e2e` artifact. It checks the commit SHA and run ID in `attestation.json` (the attempt is taken from the artifact, so re-running only the failed `release` job works), requires a passing `result.json`, and checks the decoded `video_frame.png` against the red-cube thresholds using the last passing sample’s WebRTC fields. Missing or expired evidence blocks publication.

## Formal release promotion (#674)

The formal release downloads evidence from the successful latest push run for the highest-numbered RC. It uses the RC commit and run ID for verification; the attempt is whatever the artifact attests.

`test_release_promotion.py` contains 14 hosted core cases. Offline Git fixtures cover distinct commits with the same tree, one changed file, numeric RC ordering and missing RC tags. When `rc10` and `rc011` have different trees, only the `rc011` tree can pass, and validation looks up the original `rc011` tag. A GitHub CLI stand-in covers successful, failed, missing and unavailable validation. The scope and workflow checks cover major/minor promotions, RC and patch tags, and a similarly named branch.

## Plugin installer (#669)

`test/unit/pytest/test_install_plugins.py` runs the build helper against local
Git repositories. Seven cases cover absent and empty plugin tables, one and two
tagged checkouts whose default branches have advanced, a missing version, a
branch without a matching tag, and a failed download. Failures must identify
the plugin and leave the destination free of partial installs.

## GUI runtime (#428)

`gui-unit` exercises delayed menu registration and missing Stage or Viewport windows with a simulated clock. `gui-runtime` builds the checkout's `gui` stage and installs Xvfb, xauth, xdpyinfo and pytest in a disposable test image. From the repository root, run the hosted and GPU checks with:

```sh
./test/assert_pytest_baseline.sh --group gui
./script/ci/gui_runtime.sh
```

The GPU job `gui-readme-acceptance` extracts the release bundle and runs its README Desktop GUI commands against Xvfb. It checks that the desktop opens and the GUI probe creates a Cube. A second pass unsets `DISPLAY` and requires both a failed launch and the documented `GLFW initialization failed` message. The full release gate requires this job. Setup, launch, probe and Kit logs are uploaded to `artifacts/gui-readme-acceptance`.

Run one GUI container at a time per GPU host. The private Xvfb must advertise GLX. Kit starts the full desktop experience with `--no-window` and visible UI. The probe polls the Cube menu and both windows, rebuilding missing menus for up to 600 seconds after startup. A 900-second external watchdog also covers a blocked Kit update or startup. A readiness timeout reports `就緒逾時`. The test invokes the registered menu action with `trigger_menu_item` and compares the USD prim paths before the action and for up to 30 seconds afterward. It checks the active physics engine in separate Newton and PhysX launches and prints the new Cube paths and the time from Kit startup to readiness.

For the negative control, prefix the GPU command with `GUI_TEST_MENU=Create/Shape/MissingCube`. The readiness check still uses the real Cube menu. For GUI changes, attach a screenshot or recording of the loaded scene as described in the [contributor guide](../../CONTRIBUTING.md).

## Sensor sample time (#607)

The default driver calls `SimulationApp.update()` once per iteration
(`framework/isaac_devkit/driver.py`, lines 360–363). The 60 Hz moving-wall
experiment decodes scene time from camera depth and lidar range independently
of the callback stamp. Each lidar reader delivers a sample once per GMO timestampNs.
Each camera reader delivers once per render-product fabric time.
An application that subscribes late can first see an older sample. The pooled median
lag at 60 Hz was 2 steps (about 33 ms) for camera readouts and 5 steps
(about 83 ms) on first observing a new lidar frame ID. Repeated lidar
readouts can be older. Observed lags ranged from 1–3 steps for cameras and
4–6 for new lidar scans, with different distributions on the two hosts.
Both estimated fields can be off by ±1 step or more depending on the host
and driver loop.

The following files are relative to `/isaac-sim/exts/` in
`nvcr.io/nvidia/isaac-sim:6.2.0.1`. Lag values come from measurements.

| Official behavior | Source and lines |
|---|---|
| One application update | `isaacsim.simulation_app/isaacsim/simulation_app/simulation_app.py:755–771` |
| Readout simulation time, step counter, physics step duration | `isaacsim.core.simulation_manager/isaacsim/core/simulation_manager/impl/simulation_manager.py:896–929,1794–1825` |
| IMU updates time and step for valid readings and retains them between updates | `isaacsim.sensors.experimental.physics/isaacsim/sensors/experimental/physics/impl/imu_sensor.py:163–174,187–199` |
| Joint reading validity, time and step | `isaacsim.sensors.experimental.physics/isaacsim/sensors/experimental/physics/impl/joint_state_sensor.py:244–270` |
| Camera annotator payload and metadata | `isaacsim.sensors.experimental.rtx/isaacsim/sensors/experimental/rtx/impl/camera_sensor.py:143–168` |
| Lidar inherits the runtime annotator interface | `isaacsim.sensors.experimental.rtx/isaacsim/sensors/experimental/rtx/impl/lidar_sensor.py:27` and `isaacsim.sensors.experimental.rtx/isaacsim/sensors/experimental/rtx/impl/_sensor_base.py:797–825` |
| Parsed generic model output and its integer frame ID | `isaacsim.sensors.experimental.rtx/isaacsim/sensors/experimental/rtx/impl/utils.py:40–47` and `isaacsim.sensors.experimental.rtx/isaacsim/sensors/experimental/rtx/generic_model_output/_rtx_sensors_gmo.pyi:365–372` |

## Official Isaac Sim standalone tests (#437)

`core-official-nativepython` shares the GPU runner with `core-gpu` and `stream-smoke`. It runs when core is selected on pushes and manual dispatch. PR and merge queue checks skip it. In Main CI/CD, the job reports to the required `gate`. The job builds the repository's `headless` stage and runs NVIDIA's `nativepythontests:testing` bucket (41 cases) and the official livestream and hello_world examples. The examples check process exit status. The stream jobs verify client connectivity and video separately.

```sh
GITHUB_WORKSPACE="$PWD" GITHUB_RUN_ID=local437 GITHUB_RUN_ATTEMPT=1 \
  ./script/ci/official_nativepython_job.sh
```

The container needs NVIDIA GPU access and outbound pip index access on the default Docker bridge. The job mounts a writable tmpfs on `/isaac-sim/_testoutput` and reuses the CI Kit cache. The bucket runs from a writable temporary working directory so Replicator can create render outputs.

The watchdog kills a case's process group after 1500 seconds by default (override with `CASE_TIMEOUT_SECONDS`), so the runner can record the failure in JUnit and continue with the next case. A warm, uncontended run took 1576 s for 41 cases, with a maximum of 331 s per case. In #437, `ros2.bridge.test_carter_camera_multi_robot_nav` took 518 s warm and 712 s under load, so the default allows about twice the observed time under load. If one stuck case uses the full 1500 s and the remaining cases take about 1576 s warm, the bucket takes about 3076 s (~51 min) of the 55-minute step limit (3300 s), leaving little margin for the two examples and pip, so lower `CASE_TIMEOUT_SECONDS` if several stalls are expected. The watchdog replaces `subprocess.run` globally in the interpreter running NVIDIA's `run_tests.py` and relies on the runner launching each case through one of its two `subprocess.run` calls in the `print_live_output=True` path used by `main()`. Any new `subprocess.run` call in the runner would inherit the limit, so recheck the call sites when upgrading Isaac Sim.

The run step has a 55-minute limit within the 60-minute job to leave time for cleanup and artifact upload. A step timeout kills the runner shell without forwarding signals to `docker run --rm`, so the workflow's `reap-container-filter` step removes the leftover container by its `com.docker.compose.project` label. CI uploads `artifacts/official-nativepython` on success and failure, including `testing.xml` (case results and durations), both example logs and the driver launch log. The job fails on a nonzero exit, incomplete or invalid JUnit, or any failed, errored or skipped case. Revision 3 of #437 records the reference runs and per-case durations. The job has an empty allowlist.

The job also runs the existing Kit settings probe through this repository's `IsaacDriver`. The probe requires the running app to report the setting passed in its launch configuration.

## Framework purity (#137)

Core CI runs `bash script/ci/check_framework_purity.sh` before hosted pytest.
It scans `framework/isaac_devkit/*.py` and `framework/pyproject.toml` for
case-insensitive matches of `forklift|coresam|pallet|pushback|openbase`.
Matches and scan errors fail the check. Scripts in `script/` and
ADR pointers sit outside the scope. Nine core tests cover the current checkout,
all five terms, scope exclusions, scan errors and CI wiring.

## Official Isaac Sim Python buckets (#438, #440)

The default bucket timeouts are `asset` 900s, `deprecated` 300s, `core` 2700s and `sensors` 4500s. Set `BUCKET_TIMEOUT_SECONDS` to override the time limit per bucket.

Six scoped jobs share the core GPU work (isaac#626, isaac#849). After `core-unit`,
`core-gpu` runs the UID matrix and 54 functional pytest cases on the 8 GiB tier.
`core-gpu-startuptests` runs the startup tests. `core-gpu-pythontests-asset`
runs `asset` (17 scripts) and `deprecated` (2 scripts, 11 s).
`core-gpu-pythontests-core` runs `core` (18) and `core-gpu-pythontests-sensors` runs
`sensors` (14). Once all other GPU jobs have finished or been skipped, `core-gpu-perf`
reserves the whole GPU for three timing checks. A failed dependency or cancellation
blocks the timing run. Each job has its own timeout and run-scoped teardown filter.
`gate` needs all six.

Every job builds the test image on its own host from the runner's Docker layer cache.
PR and merge queue checks skip GPU work. Pushes to main and RC or patch tags run all
groups. Manual dispatch defaults to all groups. Each `official-tests-<part>` artifact retains each bucket's JUnit XML and
per-extension Kit logs on success and failure. All buckets of a job are attempted when an
earlier bucket fails. The gate checks JUnit and prints each bucket's script pass rate and
summed execution time. `script/ci/gpu_integration_job.sh` selects the part from
`ISAAC_GPU_PART` (unset or `all` runs every part in sequence).
The core bucket uses a 600-second default Kit subprocess timeout to accommodate cold
shader compilation in `core.utils`. Extensions retain their explicit timeouts.

The sensors job applies a temporary patch to the packaged `isaacsim.sensors.camera`
tests. On some GPUs the first complete frame arrives after the fifth Kit update.
The pointcloud tests at 4×4, 64×64, 67×137 and 211×99 wait for data after attaching
the depth and pointcloud annotators. `TestCameraViewSensor.test_non_square_resolution`
waits for both RGB and depth. Each wait stops at the first nonempty pair or after
30 Kit updates. The original assertions then check the final readings.
Teardown releases the camera or camera view before closing the
stage, including after a failed assertion. This prevents delayed cleanup from
destroying a render product that the next test created at the same path.

In `nvcr.io/nvidia/isaac-sim:6.2.0.1`, the following sources are under
`/isaac-sim/extsDeprecated/isaacsim.sensors.camera/isaacsim/sensors/camera/`.

| Official source | Behavior |
|---|---|
| `tests/test_camera_sensor_pointcloud.py:43,51–58,137–148,184–190,255–296,299–361` | The four resolutions use the same five-update waits and compare both coordinate frames against golden pointclouds. |
| `tests/test_camera_view_sensor.py:68–75,120–130,398–440` | The 320×240 case starts capture with five updates, then checks batched RGB and depth shapes and the aspect ratio. |
| `camera.py:1437–1462,1495–1502` and `camera_view.py:507–520,536–552` | A pointcloud or camera-view read can return an empty array before a render frame is available. |
| `camera.py:330–354`, `camera_view.py:201–216` and `tests/test_camera_sensor.py:48–56` | Camera and CameraView destructors release their render products. The packaged CameraSensor test explicitly destroys cameras before closing the stage. |

The job verifies the SHA-256 digests of the two packaged test files, applies
the [patch](../../script/ci/patches/camera-readiness.patch) to copies and mounts
the copies read-only for the sensors run. A source mismatch stops the job.
The [tracking issue #732](https://github.com/ycpss91255-lab/isaac/issues/732)
records the original patch notes and the removal criteria. Once CI uses an image
with the fix for [IsaacSim#966](https://github.com/isaac-sim/IsaacSim/issues/966),
verify the unmodified sensors suite on the affected GPUs before removing the patch.

The Isaac Sim 6.2.0.1 baseline has two scoped exceptions.

- The official image crashes with Warp CUDA error 700 in
  `TestTiledCameraSensor.test_tiled_data`. The filter excludes this case.
  The gate requires passing results for `TestRtxCamera.test_camera_property`,
  `TestRtxCamera.test_wrap_regex_multiple_prims`, `TestCameraSensor.test_data`, and
  `TestSingleViewDepthCameraSensor.test_data`.
- In the official image, `TestUsdAuthoring.test_neural_mlp_controller_authored_and_discovered`
  and `TestUsdAuthoring.test_neural_lstm_controller_authored_and_discovered` skip with
  `torch not installed`. The gate accepts those skips with that reason. An unexpected
  actuator skip fails the gate.

## test/bats/smoke/host_yaml_spec.bats (22)

The shared host.yaml parser (`script/host_yaml.sh`) resolves `network.public_ip` (#104), `livestream.ports` (#231), and `livestream.ui` (#280).

| Test | Description |
|------|-------------|
| `host_yaml: clean quoted value` | A quoted IPv4 is returned verbatim. |
| `host_yaml: strips a trailing inline comment (#104)` | `public_ip: "1.2.3.4"  # note` yields `1.2.3.4`, not the comment. |
| `host_yaml: trims whitespace on an unquoted value` | Leading/trailing whitespace is removed. |
| `host_yaml: accepts a hostname` | A single-quoted DNS hostname passes validation. |
| `host_yaml: absent file -> empty, rc 0` | A missing file resolves to empty (localhost-only), no error. |
| `host_yaml: key absent -> empty, no warning` | An empty `public_ip` outside `network` resolves to an empty value without a warning. |
| `host_yaml: key present but empty -> empty value + warning (#104)` | Distinguishes "not configured" from "configured but unparseable" -- warns on stderr. |
| `host_yaml: invalid value (metacharacters) -> rc 1 + error (#104)` | A value with illegal characters fails fast with an error instead of passing garbage to Kit / the viewer. |
| `host_yaml: resolve_port reads a numeric livestream port` | `livestream.ports.signal` and `network.public_ip` resolve even when earlier sections contain the same keys. |
| `host_yaml: resolve_port resolves each of signal/media/serve/api` | All four port keys resolve independently. |
| `host_yaml: resolve_port strips a trailing inline comment` | An inline `# override` comment is stripped from the port value. |
| `host_yaml: resolve_port absent key -> empty, rc 0, no warning` | A missing port key resolves to empty (omit => default), no warning. |
| `host_yaml: resolve_port present-but-empty -> empty, rc 0 (omit => default)` | A present-but-blank key (e.g. `media:`) is treated as omitted, no warning. |
| `host_yaml: resolve_port absent file -> empty, rc 0` | A missing file resolves every port to empty. |
| `host_yaml: resolve_port non-numeric -> rc 1 + error` | A non-numeric port fails fast with an error. |
| `host_yaml: resolve_port out-of-range -> rc 1 + error` | Both endpoints of 1..65535 are valid. Out-of-range values and leading zeros produce a port validation error. |
| `host_yaml: resolve_stream_ui accepts scene and ui` | Reads both modes from a quoted YAML scalar with a trailing comment. |
| `host_yaml: resolve_stream_ui returns empty for a missing file` | A missing host.yaml leaves the mode unspecified. |
| `host_yaml: resolve_stream_ui ignores ui outside livestream` | An unrelated section can contain its own `ui` key. |
| `host_yaml: resolve_stream_ui returns empty for a blank value` | A blank scalar leaves the mode unspecified. |
| `host_yaml: resolve_stream_ui rejects unknown values and lists both modes` | An invalid scalar returns status 1 and lists the choices on stderr. |
| `host_yaml: no physics engine resolver is exported` | The host configuration library only handles the stream handoff. |

## test/bats/smoke/runheadless_host_config_spec.bats (26)

The runheadless wrapper reads ports and the stream picture from the caller environment or the post-run hook's env file. It reads `public_ip` from `/etc/host.yaml`. The tests use `RUNHEADLESS_DRYRUN=1` to inspect the Kit invocation and exported settings.

| Test | Description |
|------|-------------|
| `runheadless: first token is the Kit launcher` | The emitted command line starts with `/isaac-sim/runheadless.sh`. |
| `runheadless: ISAAC_CONFIG selects Newton despite the legacy handoff` | Newton and its extension reach Kit from the selected override. |
| `runheadless: --config file selects PhysX and forwards only Kit arguments` | An override path with spaces is consumed before Kit starts. |
| `runheadless: --config=file selects PhysX and forwards only Kit arguments` | The joined option preserves the remaining argument order. |
| `runheadless: missing explicit override aborts before Kit` | The missing file path appears on stderr. |
| `runheadless: a Kit-only override inherits the shipped Newton engine` | Omitting physics.engine keeps the base selection. |
| `runheadless: invalid configured engine aborts before Kit` | The error identifies physics.engine. |
| `runheadless: always emits -v + quitOnSessionEnded=false` | The two unconditional Kit args are always present. |
| `runheadless: port env -> livestream port kit-args` | Signal and media use `primaryStream/signalPort` and `primaryStream/streamPort`. The API uses the HTTP transport port. The wrapper omits both legacy stream port arguments. |
| `runheadless: no port env -> no port kit-args (default instance)` | With no port env, the port args are omitted (Kit defaults). |
| `runheadless: ports env file -> livestream port kit-args (#234)` | The ports the post-run hook copied in as `/etc/isaac/livestream-ports.env` reach the signal / media / api Kit args on any launch path, including the manual `exec`. |
| `runheadless: absent ports env file -> no port kit-args (#234)` | No env file leaves the port args omitted (Kit defaults), the pre-#231 behavior preserved exactly. |
| `runheadless: caller env wins over the ports env file (#234)` | An `ISAAC_*_PORT` already set by the caller overrides the file; keys the caller did not set still come from it. |
| `runheadless: ignores unrelated keys in the ports env file (#234)` | The wrapper accepts a signal port alongside an unrelated key and a comment. |
| `runheadless: default, empty and scene stream picture -> hideUi=true` | An unset, empty, or `scene` value emits only `--/app/window/hideUi=true` for the UI setting. |
| `runheadless: ui stream picture -> hideUi=false` | The `ui` value emits only `--/app/window/hideUi=false` for the UI setting. |
| `runheadless: exports the stream picture from the env file` | Checks the exported value for both modes at dry-run exit. |
| `runheadless: caller stream picture overrides an invalid file value` | A caller can choose either mode or explicitly select the default with an empty value. |
| `runheadless: invalid stream picture in the file aborts startup` | An invalid file value fails with both valid modes on stderr. |
| `runheadless: invalid caller stream picture aborts despite a valid file` | Validation applies to the caller's override. |
| `runheadless: host.yaml public_ip -> primaryStream/publicIp` | A valid `public_ip` is appended as `--/exts/omni.kit.livestream.app/primaryStream/publicIp`. |
| `runheadless: host.yaml public_ip never emits the legacy endpoint setting` | A configured address omits the legacy Kit argument. |
| `runheadless: no host.yaml -> no public endpoint setting` | Absent host.yaml omits the public-endpoint arg (localhost-only). |
| `runheadless: invalid public_ip -> rc 1 (shared parser rejects)` | Garbage in host.yaml fails fast via the shared `resolve_public_ip`. |
| `runheadless: forwards extra args after the built kit-args` | Trailing `"$@"` (e.g. a scene USD) is appended after the constructed args. |
| `runheadless: configured Kit arguments retain token boundaries` | A setting with embedded spaces reaches Kit as one argument. |

## test/bats/smoke/post_run_hook_spec.bats (29)

Post-run hook (`script/hooks/post/run.sh`, base #440): on `run.sh -t stream -d`, copies host.yaml into the Isaac container and starts the per-project `${USER_NAME}-${IMAGE_NAME}-owv<suffix>` web-viewer (#237, isaac#238). The WebRTC livestream ports are sourced from `host.yaml` (#231), not hardcoded. base v0.42.0 removed `--instance` / `INSTANCE_SUFFIX` (base#666); the viewer suffix is now derived from the resolved `PROJECT_NAME` (empty when it equals the default `${DOCKER_HUB_USER}-${IMAGE_NAME}` -> byte-identical to today's names, `-<remainder>` for any distinct project; owv#55). A distinct `PROJECT_NAME` is the internal isolation seam for CI/tooling (a distinct compose project + per-project viewer name, so a CI actor never reaps a co-hosted manual stack), not a return of user-facing same-repo multi-instance, which ADR-0019 removed as a feature. The hook copies configuration to the explicit `ISAAC_STREAM_CONTAINER` or looks up the running stream service by Compose project and service labels. Dry runs and empty lookup results use the legacy name. The tests use a Docker stub for container lookup, copies, and image selection.

| Test | Description |
|------|-------------|
| `post-run: non-stream target is a no-op` | A non-`stream` target produces no actions. |
| `post-run: stream without -d is a no-op` | The stream stage without `-d/--detach` produces no actions. |
| `post-run: stream + -d is a no-op with ISAAC_SKIP_STREAM_POST_RUN=1` | The hook exits 0 with empty stdout and stderr. |
| `post-run: stream + -d starts the viewer with stream-only UI mode` | Viewer `docker run` carries `VIEWER_UI_MODE=stream-only`; negative guards that `usd-viewer` and the dropped `VIEWER_AUTO_LAUNCH` flag never appear (#123). |
| `post-run: omitted ports fall back to viewer defaults 49100/5173 (#231)` | With no host.yaml, the viewer gets `SIGNALING_PORT=49100` + `SERVE_PORT=5173`, no `MEDIA_PORT` (negotiated), and no per-instance `--env-file` (ADR-0019) -- today's exact behavior. |
| `post-run: viewer signal/serve ports sourced from host.yaml (#231)` | `livestream.ports.signal`/`serve` flow to the viewer as `SIGNALING_PORT`/`SERVE_PORT`; the old literal 49100/5173 no longer appear. |
| `post-run: media port omitted -> no MEDIA_PORT on the viewer (#231)` | Omitting `media` passes no `MEDIA_PORT` -- the viewer negotiates via SDP. |
| `post-run: media port set -> MEDIA_PORT wired to the viewer (#231, PRD:94)` | A set `media` port is passed as `-e MEDIA_PORT`, closing the un-wired media link. |
| `post-run: isaac ports are copied into the Isaac container as an env file (#231)` | Set `ISAAC_*_PORT` are `docker cp`'d to `/etc/isaac/livestream-ports.env` for the later runheadless exec to source. |
| `post-run: omitted ports and stream picture skip the env file copy` | Omitting both settings preserves the Kit defaults. |
| `post-run: a stream picture alone triggers the env file handoff` | Checks the dry-run copy destination and the captured `ISAAC_STREAM_UI=ui` line. |
| `post-run: invalid stream picture aborts before env handoff or viewer startup` | An invalid picture fails even when the signal port is valid. |
| `post-run: invalid livestream port aborts with rc 1 (#231)` | A non-numeric / out-of-range port fails the hook via the shared resolver. |
| `post-run: viewer container name derives from IMAGE_NAME (per-stack)` | The viewer name is `${USER_NAME}-${IMAGE_NAME}-owv<suffix>` (here, default project, `alice-isaac-owv`): `docker rm -f alice-isaac-owv` precedes `docker run --name alice-isaac-owv` (idempotent); the default project carries an empty suffix, while a distinct `PROJECT_NAME` appends `-<remainder>` (see the distinct-PROJECT_NAME test below, isaac#238/owv#55); two isolated stacks no longer collide (#237). |
| `post-run: a distinct PROJECT_NAME suffixes the viewer and selects its Compose stream container` | With project `alice-isaac-demo`, the viewer is `alice-isaac-owv-demo` and the hook copies to `alice-isaac-demo-stream-1`. The dry run shows the legacy copy target. |
| `post-run: ISAAC_STREAM_CONTAINER retargets the Isaac cp (per-run smoke name, isaac#291)` | An explicit container name bypasses discovery and receives both `/etc/host.yaml` and `/etc/isaac/livestream-ports.env`. |
| `post-run: host.yaml present is copied into the default Isaac container` | An empty Compose lookup falls back to `${USER_NAME}-${IMAGE_NAME}-stream:/etc/host.yaml`. |
| `post-run: invalid host.yaml aborts with rc 1` | Garbage in host.yaml fails the hook (validated on the host first). |
| `post-run: identity is read from .env.generated, not .env (base A2 model)` | With only `.env.generated`, the hook targets `alice-isaac-stream` and runs the pinned published viewer image. |
| `post-run: .env overlays .env.generated identity (user override wins)` | `.env` (sourced second) overrides `.env.generated`: a `USER_NAME=bob` overlay yields `bob-isaac-stream`. |
| `post-run: dry-run plans the pinned published viewer image (#121, #284)` | The plan shows a pull and a run of the pinned 0.3.0 image. |
| `post-run: the copied env file contains the configured stream picture and ports` | Captures the copy payload and checks the scene mode and signal port together. |
| `post-run: physics_engine is omitted from the stream handoff` | Only stream settings are copied into the environment handoff. |
| `post-run: an obsolete physics_engine value does not prevent startup` | A host file with a legacy engine value can still start the viewer. |
| `post-run: a missing viewer image is pulled before it runs (#284)` | A failed image inspection triggers a pull before the viewer starts. |
| `post-run: a locally present viewer image runs without a pull (#284)` | A successful inspection lets the viewer start directly from the cached image. |
| `post-run: OWV_IMAGE overrides the image inspected, pulled and run (#284)` | All three operations use the image selected by `OWV_IMAGE`. |
| `post-run: the viewer carries the Compose project label so a job reap filter selects it (isaac#812)` | The dry-run `docker run` for the viewer carries `--label com.docker.compose.project=alice-isaac` (the default project), so a `label=com.docker.compose.project=<project>` reap filter lists it. |
| `post-run: a distinct PROJECT_NAME is the viewer's Compose project label (isaac#812)` | With `PROJECT_NAME=isaac-smoke-7-1` the viewer carries that project label. |

## test/bats/smoke/post_stop_hook_spec.bats (2)

Post-stop hook (`script/hooks/post/stop.sh`, base #440): stops the out-of-compose web-viewer that `stop.sh` does not see. The viewer suffix is derived from the resolved `PROJECT_NAME` (base v0.42.0 removed `INSTANCE_SUFFIX`, base#666; isaac#238).

| Test | Description |
|------|-------------|
| `post-stop: stops the per-stack viewer (name derived from IMAGE_NAME)` | `stop.sh` removes the per-project `${USER_NAME}-${IMAGE_NAME}-owv` viewer (here `alice-isaac-owv`); the default-project case carries no `-<remainder>` suffix; two isolated stacks no longer collide (#237). |
| `post-stop: a distinct PROJECT_NAME scopes the viewer name (owv#55, isaac#238)` | With `PROJECT_NAME=alice-isaac-demo` in `.env.generated`, the post-stop hook derives the same suffix post/run used and targets `alice-isaac-owv-demo`, symmetric with what post/run created, so one stack's stop cannot leave another's viewer behind. |

## test/bats/smoke/headless_smoke_spec.bats (13)

Behavioral guard for the headless boot check (`script/ci/headless_smoke.sh`, isaac#461) and its GPU job script (`headless_smoke_job.sh`). The headless stage was only ever built, never started; base's compose gives it `restart: unless-stopped`, so a broken start command was a container restarting forever with every other check green. The smoke starts `run.sh -t headless -d` under its own compose project and requires `State.Status == running` and `RestartCount == 0` for a settle window. Run against a stub `run.sh` and a stub `docker` (hermetic, no docker, no GPU); baked into `/smoke_test/` by the devel-test stage.

| Test | Description |
|------|-------------|
| `headless_smoke: a running container with no restarts passes` | running + RestartCount 0 exits 0. |
| `headless_smoke: starts the headless stage detached, never another stage` | `run.sh` gets `-t headless -d`, never `stream`. |
| `headless_smoke: a restarting container fails (the #461 symptom)` | status `restarting` fails and says so. |
| `headless_smoke: a container that restarted but is running now still fails` | running with RestartCount 3 fails: a crash loop reports running between restarts. |
| `headless_smoke: an exited container fails` | status `exited` fails. |
| `headless_smoke: a container that is fine at first but restarts later fails (settle window)` | two healthy inspections followed by `restarting 3` fail the smoke and report `restarting`. |
| `headless_smoke: a healthy container is re-checked across the whole settle window` | a container that stays `running 0` passes and is inspected more than once. |
| `headless_smoke: no container for the project fails closed` | no container id resolved fails. |
| `headless_smoke: a failing run.sh fails the smoke` | a non-zero `run.sh` fails the smoke. |
| `headless_smoke: runs under its own compose project and tears it down, pass or fail` | `PROJECT_NAME` pinned in `.env.generated`; teardown is `COMPOSE_PROFILES='*' compose -p <proj> down`; the default project is never addressed. |
| `headless_smoke: the project defaults to '<derived>-headless-smoke'` | default project name. |
| `headless smoke job: force GPU locally, apply, build headless, smoke under a per-run project -- in order` | job script order and per-run `SMOKE_PROJECT`. |
| `headless smoke job: a failing smoke fails the job` | job exit status follows the smoke. |

## test/bats/smoke/stream_smoke_isolation_spec.bats (23)

Behavioral guard for `script/ci/stream_smoke.sh` compose-project isolation (the remaining axis of `ycpss91255-lab/omniverse_web_viewer#55`). The nightly Tier A GPU smoke used to bring its stack up in the DEFAULT project and tear it down by name with `docker rm -f "${USER}-${IMAGE}-stream" owv` -- the exact name a manually-run DEFAULT stack uses, plus the stale pre-isaac#238 literal `owv` (which matched nothing, leaving the real viewer on the serve port). base v0.42.0 removed `--instance` (base#666); the smoke now pins a distinct `PROJECT_NAME` (default `<derived>-smoke`, overridable via `SMOKE_PROJECT`) in `.env.generated`, brings the stack up with a plain `run.sh -t stream -d`, resolves its stream container BY PROJECT (`docker compose -p <proj> ps -q stream`), and tears down project-scoped (`docker compose -p <proj> down`) plus the isaac-owned per-project viewer. The spec runs the real driver against a stub `run.sh` + stub `docker` (both record argv) -- behavioral, hermetic (no docker, no GPU). The driver is baked into `/smoke_test/` next to this spec by the devel-test stage.

| Test | Description |
|------|-------------|
| `stream_smoke: brings the stack up under a distinct PROJECT_NAME, no --instance (owv#55)` | With `SMOKE_PROJECT=alice-isaac-demo`, the recorded `run.sh` argv carries `-t stream -d` with NO `--instance` (base#666), and the distinct project is written into `.env.generated` -- the bring-up is placed in a non-default compose project, never the default project a manual stream stack lives in. |
| `stream_smoke: resolves the stream container BY PROJECT, not by a global name (owv#55)` | The recorded `docker` argv carries `compose -p alice-isaac-demo ... ps -q stream` -- the container id is resolved via the project's own compose ps, so a co-hosted stack's identically-named container is never addressed. |
| `stream_smoke: teardown is project-scoped + the per-project viewer, not the bare name or literal owv (owv#55, isaac#238)` | Teardown runs `docker compose -p alice-isaac-demo ... down` plus `docker rm -f alice-isaac-owv-demo`; effective guards (`run ...; [ status -ne 0 ]`) that neither the bare default-project `alice-isaac-stream` nor the stale literal `owv` is ever a `docker rm -f` target. |
| `stream_smoke: project defaults to '<derived>-smoke' when SMOKE_PROJECT is unset (owv#55)` | With the override unset, the dedicated default project is `<derived>-smoke` (`alice-isaac-smoke`): it is written into `.env.generated`, teardown targets `compose -p alice-isaac-smoke ... down` + `alice-isaac-owv-smoke`, so a bare manual `run.sh -t stream -d` (project `alice-isaac`) never collides with the nightly smoke. |
| `stream_smoke: the stream container gets a per-run name, the hook is told, compose.yaml is restored (isaac#291)` | base v0.42.0 emits a fixed `container_name: ${USER_NAME}-isaac-stream` that ignores `PROJECT_NAME`. During the run, `run.sh` sees the stream service renamed to `${USER_NAME}-isaac-stream-isaac-smoke-7-1` (other services untouched) and `ISAAC_STREAM_CONTAINER=alice-isaac-stream-isaac-smoke-7-1` for the post-run hook; afterwards the derived `compose.yaml` is byte-identical to what setup generated. |
| `stream_smoke: teardown activates every profile so the profiled stream service is removed (isaac#291)` | Every project `down` runs with `COMPOSE_PROFILES='*'`; without it `compose down` skips the `profiles: [stream]` service and leaked the stream container + its Kit on every run. |
| `stream_smoke: reaps only OTHER projects under SMOKE_REAP_PROJECT_PREFIX, never a developer stack (isaac#291)` | With prefix `isaac-smoke-` and run project `isaac-smoke-9-1`, the leftover `isaac-smoke-8-1` project, its `alice-isaac-owv-isaac-smoke-8-1` viewer and `isaac-smoke-8-1-client-browser` are removed; the developer project `alice-isaac`, a foreign `isaac-perf`, this run's own project, `alice-isaac-stream` and `alice-isaac-owv` are never sweep targets. |
| `stream_smoke: no stale-project sweep unless SMOKE_REAP_PROJECT_PREFIX owns the run (isaac#291)` | Unset prefix (local runs) -> no project listing at all; a prefix that does not cover this run's own project is not trusted either. |
| `stream_smoke: a Kit 110 log with a connected peer passes on the default markers (isaac#291)` | A Kit 110 (Isaac Sim 6.0.1) log, lines verbatim from the GPU host, drives the real driver through the ready wait (`Started primary stream server` -> `App is loaded.`), the attach wait (`signaling headers` -> `Client connected to WebRTC server`) and the dwell to `PASS`. The pre-#291 defaults waited for the Kit 107 `Streaming server started.` line Isaac Sim 6.x never prints. |
| `stream_smoke: a peer that never completes the WebRTC handshake fails the attach (isaac#291)` | The same log cut after `Processing N signaling headers` (as far as a peer that never answers the SDP offer gets, i.e. the old curl probe at best) fails with `streams did not start`. |
| `stream_smoke: a stream container that restarted fails even though it is Running now (isaac#461)` | The liveness probe reads `{{.State.Running}} {{.RestartCount}}` and needs `true 0`; a container with RestartCount 4 that is Running now fails the smoke. |
| `stream_smoke: a busy signal port stops bring-up and names the holder (isaac#497)` | An occupied signal port reports the port and Docker container name before `run.sh` runs. |
| `stream_smoke: a busy media port stops bring-up with an unknown holder (isaac#497)` | An occupied media port with no visible owner reports `unknown`, logs load again and exits before bring-up. |
| `stream_smoke: a media port busy in the host network namespace stops bring-up (isaac#497)` | A host-network probe reporting the media port busy makes the driver reports the busy port before invoking `run.sh`. |
| `stream_smoke: free_port skips a busy host port and checks the selected viewer port again` | Marks the first candidate busy in the host-network probe and checks that the driver probes a free port, launches the viewer there and checks the same port for readiness. |
| `stream_smoke: skipping preflight reaches bring-up with a busy signal port (isaac#497)` | With `SMOKE_SKIP_PORT_PREFLIGHT=1`, the same signal-port conflict allows `run.sh` to run. |
| `stream_smoke: reports load at startup and elapsed time and load at readiness (isaac#497)` | Checks the three load averages before bring-up and again when Kit is ready, along with elapsed seconds. |
| `stream_smoke: ready timeout reports load, marker progress and port holders (isaac#497)` | A live container logs only the first ready marker. The timeout diagnostic includes the wait duration, load, both markers and both ports' holders. |
| `stream_smoke: passes custom signal and media ports to Kit (isaac#563)` | The Kit launch passes the exported ports 49200 and 47999 as Docker exec environment options. |
| `stream_smoke: passes default signal and media ports to Kit (isaac#563)` | With both variables unset and no host.yaml, the launch passes 49100 and 47998. |
| `stream_smoke: host.yaml overrides the environment signal port passed to Kit (isaac#563)` | With signal port 49291 in host.yaml and 49200 in the environment, the launch passes 49291. |
| `stream_smoke: client viewer and browser carry the smoke project label so the job reap filter selects them (isaac#812)` | The default client viewer and browser `docker run` both carry `--label com.docker.compose.project=<smoke project>`. |
| `stream_smoke: reaps a still-running viewer whose project has no running service container, keeps one whose project is alive (isaac#812)` | A running viewer or client container of another smoke project is removed when that project has no running Compose service container, and kept when it has one. |

## test/bats/smoke/stream_smoke_lib_spec.bats (25)

Pass/fail decision logic of the Tier A stream smoke (`script/ci/stream_smoke_lib.sh`, #233). Before #233 the smoke stopped at "Streaming server started.", so a Kit that boots, opens the signaling socket and then dies on the first real client attach passed green; the probe now attaches a client, asserts the observed stream-start sequence, and holds a dwell window. That logic is GPU-free and lives in a sourceable library so it is unit tested on every image build -- the GPU driver (`script/ci/stream_smoke.sh`) itself stays nightly-only (`ci-stream-smoke.yaml`). The liveness probe is the overridable `smoke_alive` hook: the driver binds it to `docker ps`, these specs bind it to stubs (including one that flips to dead mid-dwell).

| Test | Description |
|------|-------------|
| `port_in_use: a busy host network probe returns success` | Checks the Docker host-network invocation, viewer image and candidate port when the probe reports busy. |
| `port_in_use: a free host network probe returns one` | A probe exit status of 1 marks the port free. |
| `port_in_use: a failed Docker probe reports the error and treats the port as busy` | A Docker error reserves the candidate and reports its port and exit status on stderr. |
| `marker_line: present marker prints its 1-based line number` | A fixed-string marker resolves to its kit log line number. |
| `marker_line: absent marker -> rc 1, no stdout` | A missing marker fails without emitting a bogus line number. |
| `marker_line: missing log file -> rc 1 (no crash)` | An absent kit log is a failure, not a crash. |
| `sequence_line: in-order markers -> rc 0 + line of the LAST marker` | The ordered attach sequence resolves to its final line, which anchors the drop scan. |
| `sequence_line: out-of-order markers -> rc 1 naming the unmet marker` | Each marker must appear AFTER the previous one; the unmet one is named on stderr. |
| `sequence_line: truncated attach (no All Streams connected.) -> rc 1` | A half-connect (signaling headers only) is the exact case a boot-only Tier A used to pass -- it now fails. |
| `sequence_line: no markers given -> rc 1 (misuse is not a pass)` | Misuse fails closed rather than reading as a green run. |
| `drop_line: NVST_CCE_DISCONNECTED after the anchor -> rc 0 + line` | A client disconnect after connect counts as a stream drop. |
| `drop_line: 'Stream Server: streamN ... stopped' after anchor -> rc 0` | An individual stream stopping after connect counts as a drop. |
| `drop_line: Kit 110 'Client disconnected from WebRTC server' after anchor -> rc 0 (isaac#291)` | Kit 110's only peer-drop line counts as a drop; it is not in the Kit 107 regex, so a dropped client would otherwise pass the dwell. |
| `drop_line: a drop BEFORE the anchor is ignored (stale prior session)` | An earlier session's teardown must not fail this run's dwell. |
| `drop_line: healthy connected log -> rc 1 (nothing dropped)` | A healthy log reports no drop. |
| `alive: default hook is fail-closed (never a silent pass)` | A caller that forgets to bind a real liveness probe fails the smoke instead of assuming the container is up. |
| `wait_for: sequence already complete -> rc 0 without waiting` | An already-satisfied sequence returns immediately. |
| `wait_for: sequence never appears -> rc 1 (timeout)` | Timeout is reported distinctly from death. |
| `wait_for: Kit dies while waiting -> rc 2 (death, not timeout)` | A dead Kit during the connect wait is attributed as a death, not a slow start. |
| `dwell: alive + no drop for the whole window -> rc 0` | The healthy path holds the connection for the whole window. |
| `dwell: Kit SIGKILLed mid-dwell -> rc 2 (the #233 bug)` | The core regression: a Kit that dies part-way through the dwell fails the smoke. |
| `dwell: streams stop mid-dwell -> rc 3` | Streams stopping during the dwell fails the smoke with its own code. |
| `dwell: a pre-anchor drop does not fail the window` | The anchor keeps stale pre-connect drop lines from failing a healthy dwell. |
| `log_tail: prints the last N lines between markers` | Failure reporting emits a framed, bounded kit log tail. |
| `log_tail: missing log -> rc 0 and says so (teardown stays safe)` | The failure reporter never itself fails, so teardown still runs. |

## test/bats/smoke/docker_env.bats (5)

| Test | Description |
|------|-------------|
| `entrypoint.sh is installed and executable` | Entrypoint check |
| `base entrypoint, logging, and watchdog scripts are installed and executable` | The base orchestrator and its helpers are present and executable under `/usr/local/lib/base/` (isaac#249). |
| `bash is available on PATH` | Shell sanity |
| `NVIDIA's full streaming Kit experience is present and readable` | Checks that the image user can read the bundled `/isaac-sim/apps/isaacsim.exp.full.streaming.kit`. |
| `devel stage drops the NGC Kit healthcheck (idle containers are not 'unhealthy')` | The NGC base image's HEALTHCHECK greps a Kit log for `App is loaded`. devel / headless / stream / test idle with no Kit by design, so the devel stage (inherited by the others) resets it with `HEALTHCHECK NONE`. |

## test/bats/smoke/isaac_smoke.bats (7)

| Test | Description |
|------|-------------|
| `isaac-sim launchers exist and are executable` | `/isaac-sim/runheadless.sh` and `/isaac-sim/runapp.sh` both `0755` |
| `isaac-sim ships Python 3.12 in /isaac-sim/kit/python/bin/python3` | Isolated Python interpreter exists and reports `3.12` |
| `runtime user has a nonzero UID` | Checks the numeric runtime UID. |
| `runtime user has the base GID and can access Isaac Sim directories` | Checks numeric membership in `/etc/isaac/base-gid`, lists `/isaac-sim` and verifies write access to `kit/data`, `kit/cache` and `_testoutput`. |
| `HOME is writable` | Checks that the runtime user can write to `HOME`. |
| `optional training and URDF packages are absent from standalone Sim Python` | Each package import raises a top-level `ModuleNotFoundError` in the NVIDIA Python launcher (isaac#480). |
| `no pip_prebundle package lost its __init__.py (isaac#288)` | No dangling `__init__.py` symlink under any `pip_prebundle` -- the 6.0.1 build left `packaging` dangling under `omni.services.pip_archive`, breaking matplotlib plots and the Newton experience |

## test/bats/smoke/init_isaac_dirs_spec.bats (13)

| Test | Description |
|------|-------------|
| `script-under-test is baked into the test stage` | `init_isaac_dirs.sh` is present in the devel-test image for the spec to exercise |
| `fresh run creates all 10 namespaced dirs` | A clean run creates the full per-instance namespaced cache directory set |
| `second run is idempotent (no error, no double-mkdir noise)` | Re-running does not error or re-create existing dirs |
| `migration: pre-2026-05-21 layout is auto-moved to new namespaces` | Legacy cache layout is migrated into the namespaced layout |
| `migration skips when destination already exists (no overwrite)` | Migration does not clobber an existing destination |
| `WS_PATH comes from .env.generated, not the .env overlay` | `WS_PATH` is read from the setup-derived `.env.generated`; a stale `.env` value is ignored. |
| `no .env.generated yet: runs ./script/setup.sh apply to generate it` | On a fresh clone the script runs `./script/setup.sh apply` first (stubbed here), then creates the dirs. |
| `no .env.generated and no setup.sh: actionable error, no removed ./build.sh hint` | The error names `./script/setup.sh apply`, not the removed `./build.sh`. |
| `success hint names just docker, not the removed ./build.sh / ./run.sh` | The next-step hint is `just docker build` / `just docker run`. |
| `Kit screenshots dir is pre-created writable and a mode-000 one is repaired` | `documents/Kit/shared/screenshots` exists as 0755, and one that Kit created as mode 000 is reset to 0755. |
| `pre-run hook creates the cache dirs before compose can mount them as root` | The pre-run hook runs the script, so a `just docker run` before init no longer leaves root-owned mount sources. With root-owned sources, Kit failed `kit/cache/ogn_generated` with EACCES, never registered the ROS 2 OmniGraph nodes, and still exited 0. |
| `--help / -h print usage and exit 0 without creating anything` | `--help` and `-h` print the usage and exit 0 without running `setup.sh` or creating any dir. The script used to ignore the flag and run anyway. |
| `an unknown option is an error with usage, not a silent run` | An unknown option exits 2 with the usage on stderr and creates nothing. |

## test/bats/smoke/python_testing.bats (3)

| Test | Description |
|------|-------------|
| `pytest installed in devel-test stage` | `/isaac-sim/python.sh -m pytest --version` exits 0 — pytest importable via Isaac Sim's bundled Python |
| `pyyaml installed in devel-test stage` | `import yaml; print(yaml.__version__)` succeeds — YAML available for Python config / fixture loading |
| `pytest-cov installed in devel-test stage` | `pytest --help` mentions `--cov` — coverage plugin registered, enables `pytest --cov=<pkg>` invocations |

## test/bats/smoke/assert_pytest_baseline_isolation_spec.bats (2)

Behavioral guard for `test/assert_pytest_baseline.sh --gpu` (owv#55 second axis; first axis was isaac#239). The `--gpu` tier runs the integration suite via a foreground `script/run.sh -t test` whose EXIT trap `_app_cleanup` does a project-wide `compose down --remove-orphans`; left at the default `<user>-isaac` project that would reap a co-hosted manual stream stack. base v0.42.0 removed `--instance` (base#666); the tier now pins a distinct `PROJECT_NAME` in `.env.generated` (default `<derived>-baseline`, override `BASELINE_PROJECT`) before the `run.sh -t test` call. `assert_pytest_baseline.sh` is baked into `/smoke_test/` next to this spec so the devel-test bats suite can reach it. Hermetic — no docker, no GPU.

| Test | Description |
|------|-------------|
| `assert_pytest_baseline --gpu isolates the GPU pytest run in its own compose project (PROJECT_NAME, owv#55)` | Runs the script against a stub `run.sh` (records argv) + a fake `.env.generated`, and asserts the `-t test` invocation NO LONGER carries `--instance` and that the distinct `BASELINE_PROJECT` was written into `.env.generated` before `run.sh` fired — placing the GPU pytest tier in a non-default, isolated compose project so `_app_cleanup`'s project-wide teardown can never reap a co-hosted manual `stream` container. |
| `assert_pytest_baseline --gpu defaults the baseline project to <derived>-baseline when BASELINE_PROJECT is unset (owv#55)` | With the override unset, the pinned project defaults to a dedicated `<derived>-baseline` (`alice-isaac-baseline`, derived from the cache's own `PROJECT_NAME`), still distinct from the default project. |

## test/bats/smoke/assert_pytest_baseline_gpu_spec.bats (9)

A stub container runner supplies the JUnit report to `test/assert_pytest_baseline.sh --gpu`.

| Test | Description |
|------|-------------|
| `GPU baseline requires a container JUnit report` | Removes a stale report at the configured path and fails when the runner produces no replacement. |
| `GPU baseline requires at least one passing test` | Rejects a report where all collected tests were skipped. |
| `GPU baseline enforces the in-container collection floor` | An unfiltered run must meet the sum of the functional and performance floors. |
| `functional GPU pytest forwards not perf as one argument and enforces its floor` | Checks the exact marker expression and compares the JUnit count with the functional floor. |
| `perf GPU pytest forwards its marker and enforces its own floor` | Checks the exclusive run's marker and accepts or rejects the JUnit count against its separate floor. |
| `GPU baseline accepts a partially skipped suite at its collection floor` | Reads the report written to `test/alt.xml` and counts four passes and one skip. |
| `GPU baseline rejects an absolute JUnit path` | Exits with status 2 before the runner writes a report. |
| `GPU baseline rejects test failures even when other tests pass` | A failure blocks a suite that meets the floor and has passing tests. |
| `GPU baseline rejects test errors even when other tests pass` | A JUnit error independently blocks the same suite. |

## test/bats/smoke/checkout_identity_spec.bats (19)

The build, run and stop hooks refuse shared checkout names and suggest `just setup slug`. A stub records the arguments and working directory when `isolate` delegates to that recipe. The test stage supplies the identity script and all three pre hooks in `/smoke_test/`. The hosted test in `test_first_launch_just.py` checks the recipe source and the names written by the real commands.

| Test | Description |
|------|-------------|
| `checkout_identity: script is baked into the test stage` | `checkout_identity.sh` is present next to the spec. |
| `checkout_identity: help lists commands without source comments` | Removing comment lines still leaves `--help` able to show the guard syntax and describe `isolate` as “run just setup slug”. |
| `checkout_identity: slug is deterministic for one path` | The same checkout path always yields the same slug. |
| `checkout_identity: two checkouts with the same basename get different slugs` | `/a/isaac` and `/b/isaac` get different slugs, and neither is the shared `isaac`. |
| `checkout_identity: slug is a valid image name and compose project name` | The name matches `^isaac-[0-9a-f]{12}$`, including for a path with spaces, capitals and underscores. |
| `checkout_identity: slug hashes the physical path including its trailing newline` | A symlink resolves to the slug computed from the target directory’s `pwd -P` output. |
| `checkout_identity: isolate runs just setup slug in the checkout root` | The stub records one call with the checkout root, the two arguments and the same name as the slug command. |
| `checkout_identity: isolate leaves setup.local.toml creation to just` | With a stub that only records the call and slug, local configuration files stay absent. |
| `checkout_identity: isolate adds no Per-checkout comment or rules to existing settings` | Checks the comment before and after isolation and compares the complete file byte for byte. |
| `checkout_identity: isolate reports a missing just command` | A PATH without `just` produces a failure and a diagnostic naming the command. |
| `checkout_identity: isolate fails when just setup slug fails` | The stub exits with an error and isolation reports failure. |
| `guard: following the suggested command clears build run and stop` | Runs the suggested command, writes its slug as both generated names and checks all three guards. |
| `guard: build refuses the shared isaac image tag` | The refusal names the shared tag and gives `just setup slug` as the remedy. |
| `guard: build passes for a per-checkout image name` | A slugged `IMAGE_NAME` passes. |
| `guard: run and stop refuse the shared default project` | Both verbs reject `PROJECT_NAME=<hub>-isaac` and suggest `just setup slug`. |
| `guard: run and stop pass for a pinned distinct project (CI) on the shared image` | CI's per-run `PROJECT_NAME` pin passes even with `IMAGE_NAME=isaac`. |
| `guard: ISAAC_ALLOW_SHARED_IDENTITY=1 bypasses with a warning` | The explicit opt-out passes and prints a `WARN`. |
| `guard: no .env.generated yet -> nothing to check, passes` | No resolved identity means nothing to refuse. |
| `pre hooks: build/run/stop refuse a shared checkout and pass an isolated one` | The real baked hooks exit non-zero on the shared identity and zero on an isolated one. |

## test/bats/smoke/gpu_job_scripts_spec.bats (31)

Behavioral guard for the self-hosted GPU job scripts (`gpu_integration_job.sh`, `stream_smoke_job.sh`, and `stream_visual_e2e_job.sh`). These jobs run through the org reusable workflow `gpu-self-hosted.yml`, which owns the runner, the fork-PR gate, the pre-checkout workspace reclaim and the checkout, and then runs one repo script. This spec pins what those steps do: the order, the `WS_PATH` pin, which env reaches which command, the writable cache dirs, and that a failing step fails the job. The Docker stub executes the mounted startup script with a temporary home directory. Its fixture `run_tests.py` writes JUnit to `/tmp/r.xml` and a Kit log under `$HOME/.nvidia-omniverse/logs/Kit/Isaac-Sim Streaming (Newton)/6.2/`. The spec runs without Docker or a GPU.

| Test | Description |
|------|-------------|
| `GPU job setup forces GPU locally before apply when the runner lacks the toolkit` | With a failing `dpkg-query`, GPU detection returns false. The helper calls `set deploy.gpu_mode force --local` before `apply` and preserves the contents of `setup.toml`. |
| `gpu integration job: force GPU locally, apply, pin WS_PATH, build test, caches, gpu baseline, official startuptests -- in order` | The job runs startup tests after the GPU baseline, then runs the Python buckets. A baseline failure stops the job before both suites. |
| `gpu integration job: successful startuptests retain JUnit and the Kit log` | Checks the passing JUnit report in `artifacts/startuptests/r.xml` and the Kit log under `kit-logs/` with its app and version directories preserved. |
| `gpu integration job: failed startuptests fail the job and retain JUnit and the Kit log` | Checks that the job returns the fixture's exit code 23 and retains both the failing JUnit report and that run's Kit log. |
| `gpu integration job: JUnit failure fails the job even when run_tests.py exits zero` | A single `<testsuite>` reports one failure for `tests-startup.main.sh` with the message `Exit code: 55`. The job fails and retains the report and Kit log. |
| `gpu integration job: an error inside testsuites fails the job even when run_tests.py exits zero` | A suite inside `<testsuites>` reports one error and zero failures. The job fails and retains the report and Kit log. |
| `gpu integration job: a truncated JUnit report fails the job even when run_tests.py exits zero` | The report is missing its closing tag. The job fails and retains the truncated XML and Kit log. |
| `gpu integration job: works from any cwd (resolves the repo root itself)` | Invoked from `/`, the script resolves its own repo root. |
| `gpu integration job: a failed build fails the job before the GPU suite` | A build failure (`BUILD_RC=3`) exits non-zero and does not reach the baseline step. |
| `stream smoke job: force GPU locally, apply, pin WS_PATH, build stream, caches, smoke -- in order` | The job sets the local GPU override before applying the configuration, then builds and runs the smoke test with the pinned workspace and writable caches. |
| `gpu_job_cache_dirs makes the workspace world-writable (rootless Docker)` | Creates a restricted-permission file and directory, runs the integration job, and asserts both are widened to include other-read-write (and execute for directories) by the `chmod -R a+rwX` at the end of `gpu_job_cache_dirs`. On a rootless Docker daemon the container's non-root user maps to a host subuid, so the mounted workspace must be world-writable. |
| `stream smoke job: a failed smoke fails the job and prints the full kit log` | A failing smoke exits with its status and prints the kit log. |
| `stream smoke job: a failed smoke with no kit log still fails with the smoke's status` | A failing smoke with no log file still exits with the smoke's exit code. |
| `gpu integration job: replaces existing cache dirs with run links keyed by BASE_IMAGE and first GPU driver` | Both workspace mounts resolve to the run directory for the image tag and first reported driver. The initial run starts empty. |
| `gpu integration job: sanitizes the BASE_IMAGE override and still includes the driver` | The sanitized override replaces the image tag in the key and keeps the driver suffix. |
| `gpu integration job: a failed nvidia-smi query uses nodriver` | A failed query selects the `nodriver` key. |
| `gpu integration job: both cache links use RUNNER_TEMP when ISAAC_CI_CACHE_ROOT is unset` | Both workspace symlinks resolve to the current run under `$RUNNER_TEMP/isaac-ci-cache/<key>`. |
| `gpu integration job: both caches survive workspace cleanup between runs` | With both cache root variables unset, the seed in `$HOME/isaac-ci-cache` carries writes from a successful job into the next run after workspace cleanup. |
| `gpu integration job: baseline sees writable mounts and state dirs stay in the workspace` | The baseline sees writable cache mounts and ordinary workspace directories for Kit data, logs and other state. |
| `warm job sees a writable copy of each seeded cache and leaves the live seed untouched` | Both mounted copies contain the seed files with widened permissions. Writes through either mount leave the live seed intact. |
| `successful visual stream job promotes the whole run directory and removes the old seed` | The visual job holds the exclusive seed lock during both renames. The new seed has the run directory’s inode and the previous seed is removed. |
| `failed smoke job deletes only its run and preserves both seed caches byte for byte` | The smoke job returns its workload’s exit code and removes only its own run directory. |
| `SIGTERM after cache writes cancels the job and preserves both seed caches byte for byte` | SIGTERM after writes causes a nonzero exit. Both seed trees and a different run survive. |
| `tag ref type uses an empty cold cache` | A tag event starts empty and discards the run, including any residue from a previous attempt. |
| `tag ref path uses an empty cold cache` | A `refs/tags/` ref selects cold mode even without the ref type. |
| `ISAAC_CI_COLD_CACHE=1 uses an empty cold cache` | The explicit environment override starts with empty caches and preserves the seed. |
| `workflow_dispatch final acceptance uses an empty cold cache` | A manual dispatch with `inputs.final_acceptance` set to `true` selects cold mode. |
| `job startup removes day-old runs and preserves recent runs` | Startup removes a 25-hour-old run and keeps a 23-hour-old run. |
| `retention keeps exactly the current key and the most recent other key` | Pruning keeps the current key and the newest other key even when other keys have future timestamps. |
| `concurrent successful jobs use separate runs and publish one complete seed` | Two overlapping jobs see the original seed. Both caches in the final seed come from the same successful job. |
| `core GPU siblings in one run hold separate cache directories and identity locks` | Two parts of the same run (`pythontests-core`, `pythontests-sensors`) mount `run-<id>-<attempt>-<part>` directories and hold their own locks at the same time, so one never waits for or deletes the other (isaac#626). |

## test/bats/smoke/gui_stage_static_spec.bats (3)

In `setup.toml`, `stage:gui` sets `gui.mode = "force"` because `auto` would inherit the top-level `off`. The resolver test checks that only `gui` resolves to `gui=true`, enabling `DISPLAY` and the X11 socket mount for that service.

| Test | Description |
|------|-------------|
| `setup.toml disables GUI by default and explicitly for every non-GUI stage` | Checks that the top-level mode and each non-GUI stage override are `off`. |
| `every auto-emitted Dockerfile service stage has a setup.toml override` | Requires a section for each emitted Dockerfile stage and an explicit `gui.mode` of `off`, `auto`, or `force` in every stage section. |
| `effective GUI per stage: only gui mounts X11` | Validates each stage override key and resolves the Docker flags with `DISPLAY` unset and the parent GUI flag disabled. Expects `gui=true` for `gui` and `gui=false` for every other configured stage. |

## test/bats/smoke/pr_template_gui_spec.bats (4)

Both #428 specs read files from the checkout when run locally. In the devel-test image they read the Dockerfile, resolver libraries, setup.toml, contributor guide, and PR template under `/lint`. A missing input fails setup with its path.

| Test | Description |
|------|-------------|
| `PR template has an unchecked GUI screenshot item` | Checks that one unchecked Markdown item in the PR template mentions both GUI and a screenshot. |
| `contributor guide requires visual evidence for GUI PRs` | Checks the merge rule and looks for the execution command, Isaac Sim, and the scene in the guide. |
| `contributor guide points to the GUI runtime command and its instructions` | Checks that contributors can find the runtime command and its test instructions. |
| `GUI evidence instructions request GPU and driver details and omit personal identifiers` | Checks that the guide and template request GPU and driver details and contain no personal home paths or email addresses. |

## test/bats/smoke/workflow_pin_spec.bats (4)

Bats and hosted pytest parse job-level `uses` values with the same YAML reader. The expected caller files, current release pin and minimum supported tag come from `test/unit/pytest/gpu_pin.py`. See the [contributor guide](../../CONTRIBUTING.md#維護-ci) for the update procedure.

| Test | Description |
|------|-------------|
| `all expected workflow files call the shared GPU workflow` | Compares the set of active caller files with the expected set. |
| `every GPU workflow caller uses the supported release pin` | Checks that the central tag meets the minimum and every active GPU job calls that exact release. |
| `every core GPU job passes its part-specific run-scoped reap-container-filter` | Checks that all six core GPU jobs use the shared workflow and each cleanup filter names its Compose project for that run, attempt and part (isaac#344, #626, #849). |
| `each core GPU reap-container-filter names the BASELINE_PROJECT its part runs` | Runs the real `gpu_integration_job.sh` once per part against stubs with `ISAAC_GPU_PART=<part>`, `GITHUB_RUN_ID=111 GITHUB_RUN_ATTEMPT=2`, captures the `BASELINE_PROJECT` it exports, renders that job's filter with the same values and asserts they name the same compose project (isaac#344, #626). |

## test/bats/smoke/setup_apply_no_warn_spec.bats (2)

Sources base `_report_config_components` with stubbed loggers (no Docker needed). One spec runs it on the committed `config/` and asserts no `config_files_unprovisioned` WARN, the other on a temporary tree with a regular file directly under `config/` and asserts the WARN still fires, so the first spec cannot pass vacuously (isaac#776). The remaining empty-restart WARN is base#2137/#2148.

## test/bats/smoke/run_bats_spec.bats (8)

`script/ci/run_bats.sh` (isaac#434): the devel-test stage runs its specs through it, and CI passes the groups a PR did not touch in `BATS_SKIP_GROUPS`. Builds a throwaway spec tree (core x2, stream, gui, one untagged) and counts what bats selects.

| Test | Description |
|------|-------------|
| `run_bats: no skip list selects every spec` | Unset `BATS_SKIP_GROUPS` selects all 5 tests. |
| `run_bats: an empty skip list selects every spec` | An empty value behaves as unset. |
| `run_bats: a skipped group's specs are not selected` | `stream` skipped leaves 4. |
| `run_bats: several skipped groups are all dropped` | `stream,gui` skipped leaves 3. |
| `run_bats: untagged (base-owned) specs always run` | Skipping every tagged group still runs the untagged spec (the shared layer is always checked). |
| `run_bats: whitespace around group names is ignored` | ` stream , gui ` is read as `stream,gui`. |
| `run_bats: an unknown group fails instead of silently skipping nothing` | Exit 2 naming the bad group on stderr. |
| `run_bats: it really runs the selected specs (exit status follows them)` | A failing gui spec fails the run, and passes once `gui` is skipped. |

## test/bats/smoke/assert_pytest_baseline_group_spec.bats (7)

`test/assert_pytest_baseline.sh --group <group>` (isaac#434): the per-scope hosted job. A stub `docker` records the container command, so the spec observes marker selection and coverage without docker.

| Test | Description |
|------|-------------|
| `assert_pytest_baseline --group: an unknown group exits 2 before any docker call` | Exit 2, the bad group named, no docker call. |
| `assert_pytest_baseline --group: a missing value exits 2` | `--group` with no value is a usage error. |
| `assert_pytest_baseline --group: cannot be combined with --gpu` | Exit 2, no docker call. |
| `assert_pytest_baseline --group stream: selects the group with -m and skips coverage` | The container runs `-m stream` with no `--cov`, and the group is checked against its own floor. |
| `assert_pytest_baseline --group core: keeps the framework coverage gate` | `--cov-fail-under=80` stays for `core`. |
| `assert_pytest_baseline --group stream: a group below its own floor fails` | A count under the floor exits 1 with `ratchet violation`. |
| `assert_pytest_baseline --group stream: only that group is counted` | The other groups' floors are not consulted. |

## test/bats/smoke/coverage_gate_wiring_spec.bats (6)

| Test | Description |
|------|-------------|
| `hosted pytest measures CI scripts and enforces 80 percent coverage` | Captures the full hosted command with a Docker stub and checks its CI source and threshold flags. |
| `threshold detector rejects a script without --cov-fail-under` | Self-check of the `has_threshold` detector: runs a temporary copy with the threshold removed and confirms the detector reports no threshold. The real script losing its threshold is caught by the first test. |
| `group probe can disable hosted coverage` | `HOSTED_COVERAGE=off --group core` runs with no `--cov` flags. |
| `full hosted run rejects disabled coverage before invoking docker` | `HOSTED_COVERAGE=off` without `--group` exits 2 and never reaches Docker. |
| `hosted core probe disables coverage` | `test/check_hosted_core.sh` sets `HOSTED_COVERAGE=off`. |
| `only the probe and baseline scripts mention HOSTED_COVERAGE` | No workflow, recipe or other script can switch the coverage gate off. |

## test/bats/smoke/uid_matrix_spec.bats (6)

`script/ci/uid_matrix.sh` (isaac#474): builds `devel-base` (default; `UID_MATRIX_TARGET=devel` selects the full `devel` build) for several host UID/GID pairs and checks the runtime user. The spec uses a Docker stub. Hosted CI runs the Sim matrix with `--no-gpu`, and the `core-gpu` job imports `isaacsim` as each user. To run the same GPU checks on the Lab base, use `BASE_IMAGE=nvcr.io/nvidia/isaac-lab:3.0.0 script/ci/uid_matrix.sh`.

| Test | Description |
|------|-------------|
| `uid_matrix: --help prints usage without Docker` | Exit 0, usage printed. |
| `uid_matrix: an unknown option fails before any Docker call` | Nonzero exit, no docker call. |
| `uid_matrix: dry-run plans each host identity on the Sim base` | One plan per UID/GID case including the GID-conflict case. |
| `uid_matrix: --no-gpu dry-run honors the base and devel target overrides` | `BASE_IMAGE` and `UID_MATRIX_TARGET` overrides are passed through; no GPU flags. |
| `uid_matrix: every devel identity checks, creates and removes a file in each MJCF data directory, kit/data, kit/cache and _testoutput` | Replays the CPU probe for all four identities and checks each write and removal. |
| `core-gpu: a failing GPU UID matrix fails the pytest part and the full job` | A matrix failure propagates to the job, for the `pytest` part and for the unsplit `all` run. |

## test/unit/pytest/ — hosted unit (pytest, not in the bats count above)

Run `./test/check_hosted_core.sh` on a host with Docker to repeat the core CI check for name scanning. It runs the hosted gate against a temporary Git checkout three times with `HOSTED_COVERAGE=off`, because the probe checkout holds no `script/ci` tests and the 80% coverage total applies only to the full hosted run. A synthetic name matches a tracked file, an unset list produces the scanner’s skip message and a passing pytest result, and an explicitly skipped pytest case fails the gate.

When editing coverage exclusions in `framework/pyproject.toml`, run `./test/assert_pytest_baseline.sh` before and after the edit. Compare the `Stmts` column of the `TOTAL` row for the number of statements counted across `framework/isaac_devkit` and `script/ci`. Coverage includes Python files in nested CI directories even when the selected group never imports them.

The hosted suite runs without Isaac Sim. Run `./test/assert_pytest_baseline.sh` to check collection against each group’s floor and enforce 80% combined coverage for the framework and CI Python scripts.

`test/test_assets.py` deliberately pins the two test USDs to Isaac Sim 4.2 paths. By default, the fetch helper verifies both cached files and new downloads against these SHA-256 digests so tests use the same bytes on every run.

| Asset path | SHA-256 |
|------------|---------|
| `/Assets/Isaac/4.2/Isaac/Robots/Jetbot/jetbot.usd` | `4bc3d23936b2677f1274e450933855f4d7edce85032fd0ec02d7191c4b25f6f1` |
| `/Assets/Isaac/4.2/Isaac/Props/Blocks/nvidia_cube.usd` | `0d0f5cc395883c4e81b6ef11aa5f0fa3732b467e3860d139466142d60bd0d803` |

| File | Collected | Scope |
|------|:---------:|-------|
| `test_base_just_commands.py` | 45 | `core`. Checks help for the Docker, base and template modules in four languages, the README’s optional OmniHub setting, configuration reads and drift after a local file edit, and Docker lifecycle previews. Covers repeated base init repairs, completion install and removal for Bash, Zsh, Fish and all three together, template argument errors and scaffolding, and the version pin used by both README installers. |
| `test_isaac_just_commands.py` | 19 | `core`. Checks the root recipe inventory, argument errors, build previews for all five stages, rejection of a shared checkout identity, and stream viewer startup and removal. Verifies the hosted build matrix, the no-cache devel build, installation of the README-pinned just before each build, workflow path filters and independence from the CI gate. |
| `test_documentation_policy.py` | 2 | `docs`. Checks the contribution guide’s no-comment rule, both exception paths and the camera preparation script’s SHA-256 check. Scans tracked tests and their documentation for obsolete source paths. |
| `test_local_checks.py` | 7 | `core` (#672). Local Git fixtures check docs, stream and shared changes, full hosted selection, and the receiving ref after successful or rejected pushes from a different checked-out branch. |
| `test_gui_readme_acceptance_wiring.py` | 18 | `gui`. Checks the release bundle commands, workflow and gate, no-display control, and cleanup on success, failure and signals. |
| `test_gui_readiness.py` | 4 | `gui`. Waits for the Cube menu and both windows, and classifies each missing prerequisite as a readiness timeout. |
| `test_gui_runtime_cleanup.py` | 4 | `gui`. Checks that success, run failure, SIGINT and SIGTERM preserve the expected exit status and remove only the two tags built by that run. |
| `test_gpu_vram_labels.py` | 35 | `core`. Checks the fifteen expected GPU workflow callers (the six core GPU jobs in `main.yaml`, plus `gui-runtime`, `gui-readme-acceptance`, `stream-smoke`, `stream-visual-e2e`, `headless-smoke`, `headless-readme-acceptance`, `headless-just-commands`, `stream-readme-acceptance`, and `core-official-nativepython`), each caller’s runner labels and run-attempt cleanup filter, and the use of the run attempt in CI scripts’ Compose project names (isaac#625). Checks each reservation tier and verifies that only `core-gpu-perf` requests `vram-gb-all`, queues last, and honors the event and dependency guards (isaac#818, isaac#849). |
| `test_kit_timing.py` | 4 | `core`. Checks that every Kit runner in `test/integration/pytest/` times its boot, each boot counts once, file durations add up to the suite total, and the JSON report matches the terminal rows (isaac#527). |
| `test_container_min_privilege.py` | 14 | `core`. Checks privileged mode, host device bindings, three added capabilities, seccomp, PID and IPC isolation, shared memory size and host networking. Checks all four READMEs for stale claims about using the host PID namespace (isaac#549). |
| `test_install_plugins.py` | 7 | `core`. Checks empty plugin configurations, tagged installs from local Git repositories and cleanup after installation failures. |
| `test_first_launch_just.py` | 2 | `core`. Checks that the recipe calls the slug helper and contains no `sha256sum`. Runs the recipe and its `isolate` alias twice each and checks both persisted names, the absence of the isolation comment and preservation of unrelated settings. Checks that stream uses the generated Compose project before starting the installed Kit launcher. |
| `test_base_commands_ci.py` | 6 | `docs`. Checks the hosted base job and gate, and drives real PTY children to verify menu detection, Escape, exit codes and timeouts. |
| `test_commands_table.py` | 28 | `docs`. Requires Isaac CI evidence for every base command, checks the sample-copy command and hook coverage, rejects unknown local recipes, and checks public Dockerfile stage coverage. Also checks the Nova Carter and stream rows state what CI verifies, that the Nova Carter and OmniHub rows render as pending until a GPU CI run, and that the `build -t test` row is backed by a `test` entry in the build-stage matrix. Also checks CI job resolution, deterministic regeneration, drift detection, contributor guidance and links from all four READMEs and this guide (#836). |
| `test_first_launch_docs.py` | 44 | `docs`. Checks that all four READMEs list `python3` in the host prerequisites when a just recipe invokes it. Also checks that each README lists `curl`, explains `--force` for a mismatched just, names the NGC base image, and describes the no-`DISPLAY` GUI, busy port 5173, `just test` default and Ctrl+C exit 130 behavior (#775). Also checks four-language parity, just recipe expansion and launch order, the sample-copy command, scenario navigation and the downstream repository link, badges and EULA defaults. Checks each README against consent defaults in `setup.toml` and requires it to mention `PRIVACY_CONSENT` when unset. Synthetic cases verify that adding a consent default requires documenting its exact value (isaac#794). Checks the clone and cd instructions, the Nova Carter section and its contents link, the identical headless commands with the official USD URL and all six output kinds, and the absence of tracked Nova Carter assets (isaac#810). |
| `test_commands_table_cli.py` | 1 | `core`. Writes the CI command table to a temporary file and verifies that the CLI detects line-ending drift. |
| `test_bucket_watchdog.py` | 5 | `core`. Checks runner argument forwarding, captured case output, process-group termination at the case timeout, nonzero exits and conflicting stream options. |
| `test_headless_readme_observer.py` | 6 | `core`. Verifies default and mounted playback, the mounted RGB camera and sample count, and scene shutdown on success or timeout. |
| `test_official_report_checks.py` | 13 | `core`. Checks JUnit case totals, failure, error and skip counts, allowed actuator skips, and required RTX regression results in Kit reports. |
| `test_stream_viewer_url.py` | 5 | `core`. Checks the default port probe, a viewer URL written across two log reads, a port taken during launch, and invalid fallback URLs. |
| `test_tui_drive.py` | 4 | `core`. Uses a controlling terminal to check menu cancellation, exit status before the menu appears, and timeout handling. |
| `test_visual_e2e_helpers.py` | 9 | `core`. Checks TCP and UDP availability, repeatable port selection, explicit reservations, invalid or occupied ports, and exhausted candidates. Rejects truncated RGBA frames. |
| `test_visual_e2e_scene.py` | 1 | `core`. Builds the visual acceptance scene on an in-memory USD stage and checks its geometry, bound colors, lighting, active camera and readiness message. |
| `test_coverage_badge.py` | 7 | `core`. Asserts `framework/pyproject.toml` keeps `include_namespace_packages = true` so untested scripts in directories without `__init__.py` (such as `script/ci/visual_e2e/`) count at 0%. Verifies the visible release version and measured percentage against a pytest-cov report, and rejects GPU and group-only badge runs. Checks the badge color at the 90% boundary before rounding. Runs coverage on a temporary tree and checks that an untested file in a nested directory without `__init__.py` appears at 0%. |
| `test_readme_container_permissions.py` | 4 | `docs`. Checks that each operations guide explains the local privilege override in its container permissions section (isaac#549). |
| `test_readme_dev_commands_ci.py` | 19 | `docs`. Checks the README development-commands CI job runs the exact README commands in order, isolates the badge run, rejects missing commands, failed or wrongly counted collections and a missing recipe listing, and that the Nova Carter and stream needle lines match the README (#832). |
| `test_upstream_watch.py` | 45 | `core`. Checks the upstream issue watcher's comment classification and state transitions on fixture API responses. Also checks paginated API responses and CLI diagnostics on API failure. |
| `test_bot_upstream_watch_workflow.py` | 6 | `core`. Checks the upstream watch workflow's triggers, permissions and the watcher script call. |
| `test_framework_purity.py` | 9 | `core`. Checks the framework purity lint on the checkout and on fixtures with application-specific terms, out-of-scope files, or missing configuration. Verifies that the core CI job runs the lint. |
| `test_repository_purity.py` | 1 | `core` (#136). Reports tracked text lines containing `forklift` or `modela` outside the documented exceptions. |
| `test_git_common_mount.py` | 3 | `core` (#574). Checks that a normal clone needs no extra mount, a linked worktree mounts its shared Git directory at the same absolute path, and both hosted Docker invocations receive the common directory as a volume during execution and collection. |
| `test_operator_volumes.py` | 20 | `core`. Checks the pre-run hook’s advisory volume coverage against base’s TOML merge rules (isaac#528). Checks that missing bind sources are reported after cache initialization with resolved paths and a mkdir hint. Covers existing files and directories, relative operator mounts, home-directory expansion, named volumes, undefined variables, multiple missing sources and TOML parse warnings (isaac#603). Checks mounts for the selected stage, the `test` service alias, and command arguments resembling a target flag. A missing source in an inactive stage allows startup (isaac#631). |
| `test_dockerfile_apt_mirror.py` | 2 | `core`. Runs the Dockerfile mirror command on deb822 sources with and without a legacy `sources.list`. Checks the archive mirror and the original security URI. |
| `test_dockerfile_sim_dependencies.py` | 2 | `core`. The Dockerfile omits optional training and URDF packages and uses the NumPy bundled by NVIDIA (isaac#480). |
| `test_setup_isaac_sample.py` | 24 | `core`. Checks the sample and merged TOML, repository links in the public guides and sample, the mount instructions and scene command in all four READMEs, and the headless CI helper. Exercises new and existing local files, conflicting tables, missing or duplicate model source lines, and literal path characters (#338, #336). |
| `test_readme_image_differences.py` | 4 | `docs`. Checks the pinned NVIDIA image, build stages, source links for the comparison rows and tracking issues for temporary workarounds. |
| `test_stage_names_docs.py` | 5 | `docs` (isaac#86). Checks the driver stage name and all four viewer guides for stream build, one interactive workload using the installed launcher, and the HTTP port emitted by the run hook. |
| `test_arch_overview.py` | 8 | `docs` (isaac#274). Checks the [architecture overview](../arch/overview.html), ADR rows and links, numbered sections, SVG labels and captions, dark mode, and restrictions on scripts, disclosures and external images. |
| `test_check_stale_naming.py` | 16 | `core`. Checks name boundaries, scoped exceptions and file/line diagnostics, including retired names in checkout identity and archived ADR redirects. Also covers working-tree scans, unavailable Git metadata and CI integration. |
| `test_cli_help.py` | 9 | `core`. Each Python CLI prints its command description and exits successfully under `python -OO`. |
| `test_check_forbidden_names.py` | 13 | `core`. Checks case-insensitive matches, redaction in filenames and matched lines, tracked-file scope, the skip reason when the secret is unavailable, Git errors, and the current checkout. Checks the workflow secret bindings for the standalone scan and hosted core tests (isaac#487). Checks that a dot in a configured name matches literally. |
| `test_import_safety.py` | 16 | Imports the package and every module discovered by `pkgutil.iter_modules`, checks for leaked `omni`, `pxr` and `isaacsim` modules, and checks that the scene and sensor modules are included. |
| `test_no_module_top_isaac_import.py` | 20 | Checks package sources for Isaac imports executed at module load. Regression cases cover try/except, nested control flow, class bodies and function-local imports. The deprecated LiDAR API check scans only `framework/`. |
| `test_output_mode_warmup.py` | 11 | Exercises the first Jetbot RGB callback before, at, and after its deadline. Covers a cold renderer, a renderer that produces color without a callback, and a callback delivered before the drawable event or before a slow update returns (#636, #651). |
| `test_output_hub_warmup.py` | 3 | Checks early completion, sources arriving after 900 fast renders, and missing sources at the wall-clock deadline (#609). |
| `test_output_hub.py` | 31 | Fake sources exercise callback delivery for RGB, depth, joint state, IMU and both lidars (isaac#365, isaac#88). The float32 depth frame preserves both `+inf` and a finite input value (isaac#608). Lidar callbacks receive C-contiguous float32 `(N,3)` points or paired float32 `(N,)` ranges and angles. Tests cover filtered registration with a list or one-shot iterator, idle readers, unregistering, a shared copy for multiple consumers, skipped `None` readings, and `ValueError` for unknown kinds or malformed data, including non-finite lidar values. |
| `test_output_parity_rgb.py` | 8 | `core`. The RGB comparison cases cover the exact-match rule, the inclusive 3× noise and 0.10 limits for each metric, and rejection of differences that passed the former fixed limits (isaac#590). |
| `test_output_python_lidar.py` | 9 | Checks 3D Cartesian points, zero-range filtering, polar 2D scans, and sensor configuration. Each lidar reader delivers identical geometry again only when the GMO timestamp changes (#609). |
| `test_output_python_readers.py` | 16 | Checks independent physics sensor clocks and RGB and depth timing estimates at 50 and 60 Hz. Mock sensors check RGB and depth resolution order `(H, W)`, sensor sharing at matching prims and resolutions, separate sensors for different resolutions, contiguous pixel buffers, joint and IMU field mapping, and suppression of warm-up readings and stale IMU frames. Three AST guard cases check for legacy reader APIs (isaac#590). RGB and depth sharing a render product each deliver a given sample once, including when depth becomes ready later (#609). |
| `test_output_python.py` | 11 | Checks the estimated time and step of each new 2D and 3D scan and skips a second read of the same sample. Delivers 3D and 2D callbacks separately and together through `setup_output` on a USD stage with fake RTX data. Checks direct and nested sensor paths and reports missing mounts and empty subtrees. Synthetic GMO checks rotary and solid-state grids, angle order, empty bins, and duplicate returns (isaac#578). |
| `test_output.py` | 8 | Checks spec defaults, keyword-only sensor arguments, Python reader creation, callback delivery and unregistration. With `ISAAC_OUTPUT_MODE` unset or set to `ros` or `both`, checks the output type and calls the same registered reader. Checks the absence of the mode resolver module and the `mode` and `environ` parameters. |
| `test_no_custom_exceptions.py` | 7 | Checks the public sensor error base, removal of five unused exports, and references to the removed classes in framework and test sources (isaac#593). |
| `test_removed_modules.py` | 4 | Checks that both retired devkit helpers have no source file and cannot be found by Python’s import machinery (isaac#593). |
| `test_no_ros_import_in_devkit.py` | 30 | 逐檔檢查原始碼（含註解與 docstring）沒有 `rclpy` 或 `isaacsim.ros2`。在新的 Python 程序中匯入整個套件及所有子模組，逐次確認未載入 ROS 模組。另檢查預設 Kit 擴充套件、已移除的兩個模組及三個公開名稱。 |
| `test_default_driver.py` | 10 | Checks the required USD path, relative and package path resolution, verbatim HTTPS and Omniverse URLs, inherited stage and lifecycle hooks, playback with a fake Kit, and Kit-free imports of the driver and launcher. |
| `test_run_scene_just.py` | 8 | Checks the subcommand listing for `just run`, scene recipe registration, argument forwarding for paths containing spaces and scene shutdown on interruption. |
| `test_run_stream_just.py` | 4 | Runs `just run stream` with a Docker stub. Checks delayed viewer readiness, the default and fallback ports, a configured public host and foreground startup after a viewer URL timeout. |
| `test_run_scene.py` | 21 | Checks custom driver discovery, USD precedence, CLI dispatch and the Python script entry point. Covers remote USD URLs with the default driver, custom driver fallback, output selection, and YAML robot and object models. |
| `test_scene_outputs.py` | 7 | `core`. Checks joint-state and camera JSON output, the latest frame after a burst, the waiting status on the next idle sample, missing sensor reports and invalid output selections. |
| `test_sensor_removal.py` | 5 | Checks the scene YAML migration error, retired framework modules and active references. Scans YAML files and YAML examples throughout `config/` for the retired top-level `sensor` field (#612). |
| `test_usd_model_gains.py` | 9 | `core`. Checks that non-finite joint drive gains raise a finiteness error, finite negative gains raise the non-negative error, and valid gains and the default are accepted. |
| `test_usd_sensor_runner.py` | 1 | Checks that the USD integration probe accepts finite positive lidar ranges when the default GMO buffer supplies no scan-completion flag (#612). |
| `test_material_removal.py` | 4 | Checks that the material module, obsolete tests and references are gone and that scene spawning does not construct or bind visual materials (#567). |
| `test_scene_builder.py` | 104 | Checks YAML loading and validation, model path resolution (including `models.search_path` and `package://`), instance expansion, and rejection of sensor settings in scene, robot and object entries. A temporary scene YAML is loaded and its robot spawn spec is checked against the USD under the model mount. Both `load_scene` and `to_spawn_specs` reject an enabled ground without a USD path (#592). Ground specs resolve the USD against `models.search_path` and report the searched roots when the file is missing. A ground `usd_path` with a URL scheme such as `https://` or `omniverse://` is passed to the spawn unchanged, while `package://` is still resolved (#798). The pure `to_spawn_specs` adapter checks ordered ground, light, robot and prop specs, scalar-first orientation, mobility, structural variants, and JSON serialization. The YAML `variant` must be a mapping with string set names and selections. Missing USD variant sets and selections raise errors that identify the YAML key, prim path and available choices (#650). Before resolving models, scene loading rejects material fields at the top level, in `robot`, `environment`, and `environment.light`, in object entries, and in spawn overrides (#567). It also checks the override allowlist and rejects five physics keys across robot, prop, light and ground settings, with an error directing authors to configure physics in the model. |
| `test_sensor_dispatch.py` | 31 | `core` (isaac#610). In-memory USD stages exercise all five sensor types and their official APIs, depth RenderProduct targets across the stage, authored schema list operations, lidar emitter elevations, and errors for indeterminate lidars. Three cases cover depth cameras in referenced robots and in loaded and unloaded payloads. Also checks RTX extension enablement, host import safety, ambiguous multi-target depth products, and both hosted installs of `usd-core`. |
| `test_no_urdf_import.py` | 4 | Enforces the USD-only boundary and verifies that the USD helpers remain importable. |
| `test_isaac_driver.py` | 112 | Checks that the config-only API enables WebRTC for modes 1 and 2, honors both UI settings and passes the public endpoint. Checks that no code imports the former driver shim (#645). Checks the full streaming experience in both streaming modes, the default and explicit UI settings, and rejection of an invalid picture before Kit starts. Also checks that the physics engine arguments precede `kit.extra_args`, that the TOML override selects Newton, and that a Kit fallback or an invalid engine stops the run before the lifecycle starts. Also covers both livestream helpers, including a launch config without `disable_viewport_updates` (exactly `{"headless": True}` outside streaming, plus `hide_ui` in streaming), USD resolution against the repository root and verbatim remote URLs (a custom driver passes the same string to the stage API and the I/O plugin), boot extension ordering, Kit-free construction, and the absence of a `SCENE` class attribute. Endpoint tests cover shell resolver parity, missing or empty configuration, invalid values, disabled streaming, and overrides from `PUBLIC_IP` and explicit Kit arguments under either endpoint name. A fake `SimulationApp` records headless mode, streaming experience, and the boot arguments followed by whitespace-split `ISAAC_KIT_EXTRA_ARGS` in `extra_args`, including the injected endpoint. The tests check caller `sys.argv` during and after construction, invalid livestream rejection before startup, signal registration and lifecycle order, traceback output before close, and `ISAAC_IO_PLUGIN` invocation and error handling before timeline play. In-memory stages verify that the driver sets a missing `timeCodesPerSecond` in the session layer and synchronizes the Kit timeline before play. An authored rate is preserved, with a ratio logged only for a mismatch (#768). `TestPlayTimeline` checks implementation-first warm start, package fallback, and the warning when neither manager exposes `enable_default_callbacks`. It verifies the three 60 Hz pacing settings, timeline looping and end time, then `app_utils.play()` followed by one `app_utils.update_app(steps=10)` call. Direct `SimulationApp.update()` calls fail the test. Clean exit and SIGTERM close Kit with code 0 and no traceback. A failure in `setup()` or `main()` flushes the traceback before `close(exit_code=1)`. An engine mismatch also closes Kit with code 1 before the stage opens. `TestOpenStage` covers the official stage API, both readiness conditions, timeouts, and open errors. |
| `test_prim_summary.py` | 3 | Checks the `PrimSummary` fields, link and joint classification from USD prim records, and empty-stage handling. |
| `test_example_directory.py` | 1 | Checks that the repository root has no `example` directory. |
| `test_dockerfile_entrypoint_orchestrator.py` | 7 | Runs the base orchestrator with a downstream hook that sources the repo bringup. Verifies logging order, hook exports reaching the watchdog and workload, an argument containing spaces, and the workload exit code. Also checks the bringup shebang, separation of base helpers and devel image wiring (isaac#249). |
| `test_dockerfile_no_ros.py` | 4 | Checks image inputs, build arguments and environment settings for obsolete ROS configuration. |
| `test_stage_structure.py` | 2 | Checks all nine active Dockerfile stages and their parent images, plus the GUI mount policy in `setup.toml` (#427). The hosted `core-unit` job also generates Compose and checks the six service-to-build-target mappings across all profiles. |
| `test_dockerfile_uid_agnostic.py` | 13 | Dockerfile host-user setup (isaac#474): no literal official uid or `isaac-sim` group name, official ids probed from the base USER, sudoers by `#UID`, group joined by numeric gid, POSIX sh MJCF loop, MJCF group write inherited by both targets, creation of group-writable `kit/data`, `kit/cache`, and `_testoutput` directories, recursive ownership guard, and hosted CPU and self-hosted GPU matrix wiring. |
| `test_check_no_recursive_chown.py` | 27 | `core`. `script/ci/check_no_recursive_chown.py` (isaac#474): flags recursive chown outside `${HOME}/` in any option order, variable targets, `/`, `/opt`, `find -exec chown`, `xargs chown`, continuation lines; accepts safe forms and the real Dockerfile; CLI exit codes; `core-unit` runs the script. |
| `test_test_groups.py` | 29 | Test-group contract (isaac#434), `core`: every pytest module has exactly one `pytestmark` group (static AST check over `test/unit/pytest`, `test/integration/pytest`, and `test/integration/no_ros`, with unmarked / two-group / unknown-group / function-level-marker detector self-tests on temp trees); every bats spec has exactly one `# bats file_tags=<group>` (non-group tags allowed, `test_tags` may not name a group) plus per-group bats counts; the collection-time plugin `test/group_markers.py` aborts a subprocess pytest run for an ungrouped or two-group test, accepts a grouped one, and `-m <other group>` collects nothing without an unknown-marker warning; the plugin and `script/ci/scope_groups.py` agree on the five groups; `test/pytest-baseline.txt` has a floor per group that sums to the total, the bats counts meet the `BATS_BASELINE_*` floors, and the 'Tests by group' table above matches the specs and the baseline. Strict marker collection checks the three GPU timing node IDs. |
| `test_changed_groups.py` | 91 | `core`. Scope selection for CI (isaac#434), `script/ci/changed_groups.py`: push / dispatch / tag run every group; a PR runs the groups its paths belong to plus `docs`; docs-only paths touch only `docs`; a shared layer (Dockerfile, compose, `setup.toml`, config, `.base`, `main.yaml`, the CI scripts) runs all five; a test file follows the group it declares (not a path pattern); `ci-<group>-*` workflow files follow the group in their name; an unknown or deleted path is `core`, never nothing; dispatch group list validated; outputs (`build`, `stages`, `bats_skip`) per scenario; the CLI prints `$GITHUB_OUTPUT` lines and reads the PR diff with `git diff --name-only base...head` (stub `git`). Each stream smoke input must select `stream` on its own, with the shared entrypoint and pre-hooks selecting all five groups (isaac#459). A merge group selects all five groups and the CLI enables every flag without PR SHAs (isaac#453). An `apps/` path is no longer a stream path and falls back to `core` (isaac#484). Changes under `script/local/run/` select core, stream and headless alongside docs. When a PR changes `test/pytest-baseline.txt`, the CLI reads both revisions with `git show`. Numeric changes and added or removed hosted and Bats group keys select their groups. Both GPU integration floors select core and GUI GPU selects gui. The hosted total adds no group. A missing file, an invalid assignment or an unknown key selects all five groups (#816). Checks the promotion and cold-cache outputs for formal and release-candidate tags. |
| `test_ci_gate.py` | 58 | `core`. The required-check summary job (isaac#434), `script/ci/gate_result.py`: success and skipped jobs pass; failure or cancelled fails; `changes` not succeeding fails even when everything else is skipped (nothing was checked); empty needs fails; CLI exit codes 0 / 1 / 2. Checks that the CLI reads `EVENT_NAME`, PR and merge queue runs report all 15 GPU jobs as skipped by policy even when results are missing or failed, and hosted failures still fail the gate. Pushes evaluate scoped GPU results, and a full release requires GPU success on every event (isaac#858). Checks the printed job name and status for a cancelled hosted job. |
| `test_release_promotion.py` | 14 | `core`. Checks which refs trigger promotion and whether the release tree matches the latest validated RC. |
| `test_release_stream_evidence_wiring.py` | 13 | `core`. Checks release step order, token permissions and artifact upload. Removing the verification step breaks the wiring assertion. A GitHub CLI stub exercises full and formal downloads, a release-only re-run whose artifact attests an earlier attempt in both lanes (full and formal pin only SHA and run ID, and a wrong SHA or run ID still blocks), missing RC validation, bad evidence and an invalid lane. |
| `test_release_gate.py` | 33 | `core`. Offline tag-push fixtures exercise scope selection and publication eligibility and follow the cold-cache input through all direct and nested GPU calls. The gate CLI receives `EVENT_NAME=push` (isaac#858) and requires successful results from every job on a full release, including exclusive GPU timing, stream visual E2E (#673) and the headless hosted tests (#716). |
| `test_release_gate_structure.py` | 166 | `core` (isaac#861). Parses `main.yaml` with a YAML parser and runs `script/ci/check_release_gates.py`: `release` must need `gate`, require `needs.gate.result == 'success'`, and carry no `continue-on-error` or `always()`; `gate` must need every other job (each of the 15 GPU jobs, including `core-gpu-perf`) and run `gate_result.py` as a single unconditional command (no extra lines, `||`, `;`, shell override or `exit`) with `NEEDS_JSON` and `EVENT_NAME` forwarded. The gate must be a top-level `&&` factor of `release.if` (`|| true`, `|| failure()`, negation and parenthesised alternatives all fail), and no upstream job may use `continue-on-error` or a job-level `failure()` condition. Each mutated workflow copy (dependency removed, bypass added) must fail the check, and the CLI exits 1 on a mutated file. |
| `test_physics_engine.py` | 18 | `core`. Parses the loopback-only host sample and checks the default engine, Kit arguments for `physx` and `newton`, isolation from legacy sources, invalid choices, and active engine verification at startup. |
| `test_host_config_docs.py` | 12 | `docs`. Parses the YAML examples in each localized operations guide and checks the runtime TOML keys, UI override and all four port settings. Each guide also shows how to opt in to telemetry in the setup configuration. |
| `test_stream_ui.py` | 17 | `stream`. Covers both picture modes, caller precedence, host-file fallback and invalid settings. Launches the smoke script against a Kit stand-in to check the picture selection, advertised endpoint and browser URL for default and per-host settings. |
| `test_verify_stream_evidence.py` | 34 | `stream`. Verifies the real GPU frame and result, run identity, WebRTC sample selection, PNG decoding and verdict thresholds. Covers missing, malformed and black evidence, a lit frame without red and a HUD-only frame (both fine for idle mode, rejected for release), and CLI error reporting. An unpinned attempt accepts any valid attested attempt but still pins SHA and run ID, and the GPU job must not set `VISUAL_E2E_REQUIRE_RED`, which the verifier assumes. |
| `test_stream_visual_job.py` | 16 | Checks that a preflight failure preserves this attempt’s attestation, that stale output from an earlier attempt is cleared before it is written, and that the real attestation passes the verifier. Checks that port selection and the viewer HTTP readiness probe run in the host network namespace. Verifies that the producer receives the viewer's signal and media ports through the wrapper environment and that the E2E script omits direct Kit port arguments. Also covers per-run ports, the shared viewer image default, producer and client startup, failure artifacts and teardown. |
| `test_stream_visual_scene.py` | 3 | Kit startup, known scene content and recovery after a stage replacement. |
| `test_stream_visual_probe.py` | 11 | Browser frame sampling, Chromium flags, session and timeout limits, Tier B alignment, and failure diagnostics. |
| `test_stream_visual_verdict.py` | 25 | Checks pixel statistics, red-cube thresholds and WebRTC requirements. The README idle-stage probe accepts a clean-host HUD-only frame or a warm-host grid frame at mean luma ≥ 0.2, peak luma ≥ 32 and bright fraction ≥ 0.005. The HUD-only frame fails when red is required. All-black frames and uniform grey frames below the peak threshold fail even without the red requirement. |
| `test_stream_readme_acceptance.py` | 25 | `stream` (isaac#830). Checks CI scope, release gating and evidence upload for `stream-readme-acceptance`. The driver sets `deploy.gpu_mode` to `force` locally before applying setup. Stubbed README launches verify HTTP 200 at the advertised viewer URL, a non-black video frame, and project cleanup. The Playwright shell runs the mounted probe through a Node stub, and a probe error fails acceptance. A session that dies as HTTP 200 is returned fails acceptance before Playwright starts. A session that dies during a successful probe fails at the start of `stop_session`. In both cases the exit trap stops the project. When the host already holds 5173, both launches must use alternate ports and the driver skips listener creation and removal. If 5173 was free before launch and the viewer advertises another port, the driver accepts it and skips the listener only if a fresh probe finds 5173 busy. When the first viewer uses 5173, the driver reserves it for the fallback check and removes its listener afterward. |
| `test_stream_visual_wiring.py` | 5 | 驗證 stream 組觸發條件、GPU 工作流程、每次執行的產物上傳、必要檢查，以及容器清理篩選器只命中同一次執行與嘗試的容器。 |
| `test_main_workflow_scope.py` | 48 | `core`. Structure of `main.yaml` after the split (isaac#434): exact job set; no `paths:` filter on any trigger and no `schedule`; PR / main / tag / dispatch triggers; `gate` needs every other job and runs `always()` and passes `toJSON(needs)` and the event name to `gate_result.py`; the ten job outputs forward their matching scope-step values; each scoped job needs `changes` and checks its own flag; `docs-unit` checks the docs flag; all six core GPU jobs need `core-unit` (isaac#626); `stream-smoke` (stream group, isaac#434 PR3) calls `./.github/workflows/ci-stream-smoke.yaml` and needs `stream-unit`; `core-build` receives `stages` and `BATS_SKIP_GROUPS`; `release` waits for `gate`. The merge queue requests checks (isaac#453). All 15 GPU callers carry the PR and merge queue guard, and hosted jobs follow their scope flags (isaac#858). |
| `test_official_nativepython.py` | 16 | `core`. Scoped and manual GPU workflow, PR and merge queue exclusion (isaac#858), required CI gate, artifact upload, Docker network and mounts, the complete NVIDIA bucket, and failure propagation for JUnit, both examples and the driver launch probe (#437). Checks the step timeout and verifies that a timed-out case and its children are killed while the next case completes. Pins the 1500 s watchdog default in code and the test guide. Observes case output before allowing the case to exit and checks that both success and failure reach the runner (#558). |
| `test_official_pythontests.py` | 24 | `core`. Checks per-part GPU workflow and artifact wiring, sequential bucket execution within a job, bucket selection by argument, and failure on Docker errors or failed, skipped, missing, malformed, or incomplete JUnit results. Also checks retained Kit logs, RTX regression coverage, and the actuator skip allowlist (isaac#438, #440). Exercises timeouts for a single requested bucket and for a bucket in a sequence, including container removal, cleanup warnings, and completion of later buckets. Checks that an empty or truncated JUnit report is replaced and that a valid failing report retains its cases when the timeout failure is appended. Verifies the documented bucket timeouts in this guide and the 600-second build and cleanup allowance for each job (#611). Checks all 14 sensor launchers to verify that only experimental RTX receives the tiled-data exclusion (isaac#637). Verifies that the sensors launcher sees the patched camera tests and that a source mismatch aborts the launch with an upstream reference (isaac#648). Checks that the core bucket runs when an official camera test file is missing. Checks that the sensors camera patch overlay is mounted from under the job working directory, not the system temporary directory or the uploaded report directory, and is removed afterwards (isaac#807). |
| `test_camera_readiness_patch.py` | 6 | `core`. The CI prepare script rejects either modified upstream file before writing the overlay. The prepared tests stop polling when data arrives, exhaust 30 updates if point clouds or RGB/depth frames stay empty, enforce the original assertions and destroy the camera before stage closure. |
| `test_core_gpu_split.py` | 26 | `core`. The six core GPU jobs of `main.yaml` (isaac#626): all exist and `gate` needs them, each runs its own `ISAAC_GPU_PART` with a step timeout below the job timeout, each selects exactly one `vram-gb-<N>` label from the allowed set, artifacts and reap filters are distinct and an artifact name always comes with a path, each part runs only its own suites (stubbed), an unknown part and an unknown bucket fail. |
| `test_official_startuptests.py` | 3 | `core`. The scoped GPU job calls the official Isaac Sim suite helper, the helper has no Isaac Lab dependency, and the reusable workflow uploads `artifacts/startuptests` on success and failure (isaac#436). |
| `test_workflow_naming.py` | 42 | `core`. Workflow naming rule and lint (isaac#443), `script/ci/lint_workflow_names.py` + `doc/workflow-naming.md`: the real `.github/workflows/` follows the rule (and the glob finds `main.yaml` and `ci-stream-smoke.yaml`, no vacuous pass; the pre-rename stream smoke file is gone); detector self-tests on temp trees for bad file names (`.yml`, no category, uppercase, underscores), bad display names (parenthesised note, wrong case, wrong category), non-kebab job ids, a CI job with no group prefix, job-level `name:`; the allowed CI ids (`changes` / `gate` / `release` / `<group>-...`) and a bot job needing only kebab-case; exemptions are by exact file name and each carries a reason; `main.yaml` is exempt from file and display name but not from the job rule; base's `init.sh` still generates `base-version-monitor.yaml` under that name and only creates it when absent (the reason it keeps its name); the doc lists every category, group and exemption; retired names (`RETIRED_NAMES` in the lint: the old job ids, the old stream smoke file name and display name) are reported in docs while the new file name and history (changelog, ADRs) are not. |
| `test_track_isaac_sim.py` | 24 | `core`. Official Isaac Sim stable tag filtering, version ordering, suite and script changes, Traditional Chinese PR text, deduplication and the Dockerfile pin (isaac#442). |
| `test_bot_isaac_sim_version_workflow.py` | 13 | `core`. Weekly and manual triggers, optional version override, tracker invocation, gate independence, required write permissions and the built-in token passed to the tracker (isaac#442). |
| `test_track_isaac_sim_inventory.py` | 10 | `core`. Offline tar-layer fixtures for `read_layer`, `image_layers`, `image_inventory` and `inventory_diff`: whiteout, opaque whiteout, oversized metadata, index manifests and history mismatch (isaac#442). |
| `test_track_isaac_sim_run.py` | 20 | `core`. Offline `run()` flow with faked registry, git and gh: same version opens nothing, new version opens a PR and an inventory issue, an existing branch, PR or issue opens nothing, `--dry-run` writes nothing, and main.yaml is dispatched after the PR is created (isaac#442). |
| `test_workflow_triggers.py` | 4 | `core`. No nightly run (isaac#434 PR3): only the upstream release trackers `base-version-monitor.yaml` and `bot-isaac-sim-version.yaml` may have a `schedule`; the glob must find workflows (no vacuous pass); `ci-stream-smoke.yaml` has no `schedule` but keeps `workflow_dispatch` and is callable (`workflow_call`) from `main.yaml`; it still runs `script/ci/stream_smoke_job.sh` through the pinned org `gpu-self-hosted.yml` with the 30 minute budget. |
| `test_workflow_pins.py` | 37 | 核對五個 GPU 呼叫端（`main.yaml`、`ci-stream-smoke.yaml`、`ci-headless-smoke.yaml`、`ci-stream-visual-e2e.yaml`、`ci-official-native-python.yaml`）、有效的作業 `uses`、集中版本與 Dependabot 的每週更新設定。11 個參數案例涵蓋 `v0.4.0` 版本下限、數字排序與無效標籤。從入口追蹤 bash 呼叫，比對基準、官方原生 Python 與串流畫面 E2E 作業的清理篩選器是否包含腳本設定的專案前綴、執行編號與嘗試次數。暫存腳本案例驗證前綴不符與缺少篩選器時均會失敗（isaac#564）。`core-gpu` 各部分案例（isaac#626）驗證六個替身的呼叫順序、攔截新增的 Docker 指令，並比對篩選器與實際專案名稱。單獨改動腳本或篩選器前綴均須比對失敗（isaac#344、#403、#408）。涵蓋 `SMOKE_PROJECT=` 寫法，並檢查 stream-smoke 與 headless-smoke 的篩選器前綴（isaac#577）。 |
| `test_owv_published_image.py` | 8 | `docs`. Checks viewer submodule removal, script image tags, the hook’s release pin and links from all four READMEs to the localized viewer override instructions (isaac#284). |
| `test_readme_cleanup_text.py` | 4 | `docs`. One case per operations guide (isaac#381) checks the inline force-removal warning, the compose project label lookup, the nominal per-tag size and when shared layers can be reclaimed. |
| ~~`test_xc_compose_project_isolation.py`~~ | 0 | Retired with the cross-container tests. Previously covered 4 cases. Hosted guard for the isaac-side root cause of `ycpss91255-lab/omniverse_web_viewer#55`: the cross-container round-trip's default `COMPOSE_PROJECT` is the dedicated `xc-isaac-roundtrip` (not the `${DOCKER_HUB_USER}-${IMAGE_NAME}` stream-stack project, e.g. `<user>-isaac`), so its project-level teardown can never reach a co-hosted manual `stream` container; asserts the dedicated literal, the isolation intent (distinct from any `${user}-${image}` derivation, which would still coincide), and that the `XC_COMPOSE_PROJECT` env override still wins. Loads the integration module by file path with env cleaned -- pure, no docker/GPU. |
| ~~`test_xc_roundtrip_asset_migration.py`~~ | 0 | Retired with the cross-container tests. Previously covered 4 cases. Hosted guard for the cross-container round-trip migration onto the official Jetbot asset (isaac#325): expected camera topic / frame_id are `/jetbot/camera/color/image_raw` / `jetbot_camera_color_optical_frame`; the ament `camera_subscriber` sibling is pointed at that topic via its `camera_topic` parameter (no ament package change); the test module fetches the USD through `fetch_test_asset("jetbot")`; the Isaac runner takes `--robot-usd` and no longer imports `example_driver` or references camera_bot. Reads the real module + runner source; no docker, GPU or network. |
| ~~`test_render_settings.py`~~ | ~~13~~ | Moved out of this repository with `viz_render.py` (isaac#309). The capture-noise runner now contains its own converged-render recipe. |
| `test_no_sim_version.py` | 3 | `core`. Checks that the module cannot be imported, its source file is absent, and framework and test sources have no references to the module or helper (isaac#593). |
| `test_adr_drop_isaac_lab.py` | 3 | `docs`. Checks the replacement backend and URDF owner in ADR-0026, the amendment in ADR-0017 and the archived ROS templates. |
| `test_adr_layout.py` | 5 | `docs`. Resolves local links in the retained decisions and checks the base-contract link in all four README languages. |
| `test_no_ros_isaaclab_residue.py` | 8 | `docs` (#475, #576). Checks that the convergence PRD draft is absent and scans tracked text files for its filename stem, excluding the changelog and this test inventory. Checks that the retired Action Graph guide is absent and scans active repository text files for references to it. Checks the no-ROS integration README for ROS and Isaac Lab terms, the image smoke test for the ROS extension, and both UID matrix files for the Lab path variable. |
| `test_readme_multi_instance.py` | 32 | `docs`. Eight checks per language (isaac#289, isaac#754) cover slug naming and lookup in the first-launch guide, the guard remedy and isolation alias in both guides, the link between the guides, the ADR-0019 link and the removal of historical migration and multi-instance notes, per-instance cache and project guidance, headless ports, and the absence of personal identifiers. |
| `test_no_ai_attribution.py` | 30 | PR commit checks (isaac#413, isaac#414). Clean commits, ordinary mentions, and human co-author names containing Claude pass. Model names and versions, anthropic.com co-author, author, or committer addresses, generation notices (including Markdown links), and session trailers flag the offending commit SHAs. Coverage includes indentation, mixed case, and versions written without a space (`Claude Sonnet4.5`, `Claude Opus4`, and `Claude-3`). With a stubbed git log, an empty range succeeds and an invalid range reports an error with exit code 2. Omitting both the range and `--stdin` is a usage error. |
| `test_model_mount_docs.py` | 4 | `docs`. Checks that the model mount section of each README identifies the sample config, its volume entries, `config/isaac/config.local.toml`, `models.search_path` and the scene command. |
| `test_no_private_repo_links.py` | 2 | `docs`. Scans tracked files for links to repositories under the organization and fails on any repository other than isaac, isaac_ros_io and base (including its former name). A second case hashes every word in tracked files and fails when one matches a withheld repository name, so the test source holds only digests. The README files, operations guides, sample setup file and `.base/` are skipped until their own cleanup lands. |
| `test_standalone_scripts.py` | 2 | Checks that the retired workspace directory stays absent and tracked Python files contain no references to the retired control extension. |
| `test_ros_scripts_removed.py` | 11 | Guards against references to retired ROS scripts and the return of cross-container tests, checks the no-ROS integration layout, and verifies the documentation updates. |
| `test_shell_startup.py` | 1 | `core`. Checks that interactive Bash loads `.bashrc.d` scripts and leaves the retired `swc` function undefined. |
| `test_config.py` | 62 | Exercises TOML layers, validation, diagnostics, repository-relative paths and the module CLI. |
| `test_repo_config.py` | 9 | `core`. Checks cache exclusions from the Docker build, the GPU runtime configuration key, every Python search directory in the workspace mount, and pre-created Kit extension folders. Verifies default EULA acceptance, the absence of telemetry consent from the default environment, and the absence of an SSH port declaration in the Dockerfile. |
| `test_test_assets.py` | 15 | Checks the Isaac Sim 4.2 Jetbot and NVIDIA cube asset pins, adapter use of the fetch helper, hits, misses, offline errors and unknown names. Interrupted downloads leave the cache empty on both attempts. A corrupt cache triggers one download, and only a replacement with the expected digest takes its place. |
| `test_headless_smoke_wiring.py` | 8 | Checks the headless smoke workflow, its CI scope and the scripts installed in the image. Smoke and README acceptance run for the headless scope outside PRs and the merge queue. A full release always selects README acceptance (isaac#858). Checks that headless CI applies the model config and validates the OmniHub setting before launch. |
| `test_headless_just_commands_wiring.py` | 40 | `headless`. Checks detached headless startup with `--build`, foreground teardown and retention, start help and build/run behavior, no-cache forwarding, exec arguments and status, the opt-in guard for daemon-wide pruning and its fixtures, decoy survival, the driver timeout, the missing-URL diagnostic in the console or Kit logs, scene and stream hook evidence, failure logs for project containers, workflow scope and gate, Compose cleanup label, and verbatim command list. |
| `test_producer_stage_removed.py` | 25 | `docs`. Checks the retired stream producer across build stages, CI, tracked files and the four workspace guides. |

## test/integration/ — GPU integration

### test/integration/pytest/

The GPU suite collects **57 tests** across both directories under `test/integration/`.
`test/assert_pytest_baseline.sh --gpu` passes `GPU_PYTEST_MARK_EXPR` to pytest inside the Isaac test container.
`not perf` selects 54 functional cases (`GPU_INTEGRATION_BASELINE`). `perf` selects
the PhysX and Newton timeline clock cases and the post-warmup step-time case (`GPU_PERF_BASELINE` = 3).
All three also belong to the `core` group. Leaving the expression unset runs the entire suite against the combined floor.
Each JUnit report must meet its collection floor, include at least one pass and contain zero failures and errors.

For `test/integration/pytest/`, the terminal summary prints a `[FILE-TIMING]` row per file and a `TOTAL` row. Each row splits elapsed time, including fixture setup and teardown, into Kit construction (`kit_boot_sec`) and the remaining time (`test_body_sec`). Set `KIT_TIMING_JSON` to a file path to save the same measurements.

| Test | Description |
|------|-------------|
| `test_camera_headless.py::test_driver_opens_authored_cameras_headless` | 從 `framework/` 匯入 driver 並載入由 USD 定義的相機，驗證 color、depth 兩個 USD Camera prim 的路徑、CUDA 與 Vulkan 初始化及正常結束標記。 |
| `test_example_gpu_integration.py` (6) | 在官方 Grid 環境 USD 上執行 Jetbot 場景，檢查場景啟動與結束、CUDA 與 Vulkan 初始化、底盤剛體、連桿與關節數量、底盤下的 Camera prim，以及 SIGINT 關閉流程。 |
| `test_usd_sensor_integration.py` (7) | Reads all five sensor types from a generated USD rig. Checks RGB pixels, floor depth and the authored render product, IMU orientation, and positive lidar returns on the authored scan planes. |
| `test_joint_drive_integration.py` (1) | Creates a revolute USD joint, applies a runtime drive and reads the angular stiffness and damping back from its DriveAPI. |
| `test_output_hub_gpu.py` (9) | The runner warms up the official Jetbot scene until all six sources deliver. It checks the elapsed-time budget before each render. The 900-second fixture reserves the final 120 seconds for the physics-only steps, resumed rendering and shutdown. Callback markers report RGB uint8 `480x640x3`, depth float32 `480x640`, joint names and IMU orientation length 4 (isaac#365, isaac#384). The sky-facing camera must report at least one `+inf` depth pixel, with no zeros or NaNs (isaac#608). The USD-authored 3D and 2D lidars must each deliver a populated frame. The lidar markers check float32 `(N,3)` points and equal-length float32 `(N,)` ranges and angles (isaac#88). The final nonempty 3D lidar frame must contain finite points within the sensor-local range bounds and enough ground returns with low world-space Z error (isaac#591). After rendering, eight physics-only steps produce zero RTX callbacks and all four kinds deliver again when rendering resumes (#609). |
| `test_output_hub_geometry_gpu.py` (3) | Compares the 3D callback with valid rows of the official same-frame GMO. An 8 m offset wall checks Cartesian XYZ and the 2D scan’s forward ranges and signed angles (isaac#578). |
| `test_output_parity_gpu.py` (1) | Captures output in three fresh Kit boots (`legacy`, `legacy2`, and `new`) of the same Jetbot scene, with HubCam set to a height of 3 m and pointed down at the lit ground. The legacy captures use the authored camera aperture. Each capture starts timeline playback, then polls the camera, joint and IMU sources for 600 ticks and saves images from the final 50 ticks for comparison. At every saved tick both the global AA settings and all render products targeting HubCam must read back as disabled (global op 0, product token `none`, limited ops false). The noise comparison (`legacy` vs `legacy2`) measures RGB variation across independent AA-off boots. The candidate comparison (`legacy` vs `new`) requires bit-exact RGB when the legacy captures match. When the legacy captures differ, the candidate mean absolute difference and fraction of differing values must each be at most the greater of 0.10 and three times the corresponding legacy measurement from that run. Both comparisons report RGB differences and camera parameters before and after source creation. The candidate requires exact depth equality and identical tick sets and values for joint and IMU readings. It checks OutputHub image shapes and C-contiguity and reports raw experimental camera array shapes, dtypes, and C-contiguity. The raw camera checks require 480×640 spatial dimensions, accept depth shapes `480x640` and `480x640x1`, and accept either raw contiguity value. The first compared experimental frames must contain nonzero RGB values, an RGB mean above 10, and more than one distinct finite depth value (isaac#590). |
| `test_kit_extra_args_integration.py` (2) | Passes a TOML override to a fresh driver process. A marker in `kit.extra_args` is visible through carb settings. An empty list leaves the marker absent. |
| `test_build_scene_adapter.py` (9) | The runner references the official Grid environment USD as ground (#592) and fetches the Jetbot and NVIDIA cube USDs from the Isaac Sim 4.2 paths pinned by SHA-256 in `test/test_assets.py` (#325). Checks clean exit, light creation, the robot and its `/World/Robot/chassis` prim, a dynamic cube with `RigidBodyAPI`, the authored collision schema on `/World/ground/GroundPlane/CollisionPlane` and the prop collision schemas, and identity orientation for zero roll, pitch and yaw. The Robotiq 2F-85 case selects the `Physx_Loop` variant of the `Physics` set and verifies that `right_outer_finger_joint` is a `PhysicsRevoluteJoint` on the composed stage (#650). |
| `test_capture_noise.py` (3) | Capture-speckle fix (isaac#266): one Kit boot (`_capture_noise_runner.py`) builds a lit room and captures it TWICE through the SAME render product -- once as replicator creates it, once after `apply_converged_render_settings` (inlined from the former `viz_render` module) authors the recipe on the RenderProduct prim. Asserts the default leg is CLEAN, i.e. NGX-denoised (isaac#294: since #285 set `gpu_capabilities = all` the container gets the `ngx` capability, so the old "default must still be noisy" guard was inverted -- a default leg back near 53 now means NGX dropped out again), that the mode reads back as `PathTracing` off the live prim (a carb `/rtx/rendermode` write reads back unchanged, so this is what separates "applied" from "attempted"), and that the converged frame is clean (absolute ceiling, no relative-to-default check since both legs are now clean) with no fully black pixels. The metric is neighbouring-pixel mean absolute difference, NOT frame `std`: `std` is dominated by scene contrast, which is why every failed hypothesis in the issue "left std unchanged" and looked equally inert. Reference on the RTX 5090: pre-#285 default 53.0 vs converged 2.1; post-#285 default ~0.41 vs converged ~1.53 (CI run 34233956492). |
| `test_driver_joint_motion.py` (6) | The #447 regression shares one Jetbot run per engine (PhysX and Newton). The wheel test checks the active engine and requires both wheels to move more than one radian in the commanded direction. The settings test checks that the 60 Hz rate limit and fixed stepping are enabled and timeline looping is off. The clock test requires monotonic `omni.timeline` time, 60 updates per simulated second (±15%), and fewer than 69 updates per wall-clock second (upper bound only, detects removal of the 60 Hz rate limit). |
| `test_isaac_driver_integration.py` (1) | Exercises the driver lifecycle in Kit. |
| `test_open_stage_sublayers.py` (1) | Checks a local three-layer USD sublayer chain and the error for an unsupported extension in one Kit session. The HTTP case checks that the server received a GET and that the payload child prim is composed when the driver returns, with the stage `OPENED` and zero files pending. Set `ISAAC_OPEN_STAGE_DELAYED_PAYLOAD=0` to skip the HTTP case (#588). |

### test/integration/no_ros/

The `[FILE-TIMING]` report excludes the test files in this directory.

[Suite files and purpose](../../test/integration/no_ros/README.md)

| Test | Description |
|------|-------------|
| `test_scene_default_driver.py` (2) | Opens the Jetbot USD through the launcher, checks its default prim and observes the timeline advancing over 20 updates with no ROS modules loaded. A generated USD rig checks RGB, depth, IMU and lidar summaries and the missing joint-state report. |
| `test_io_plugin_integration.py` (2) | Boots the Jetbot with the default extensions and checks that the fake I/O plugin creates its marker only when configured. Both cases verify that no ROS client or bridge module was loaded. |
| `test_output_python_gpu.py` (3) | Starts the first-callback deadline (`MODE_RGB_WAIT_SEC`, default 300 s) when the Jetbot camera render product first supplies `LdrColor`. Reports elapsed time to that render and to the Python RGB callback. The 900 s Kit subprocess timeout bounds cold startup. After at least 30 warm-up steps, checks that 300 steps have p95 below 33.3 ms and that the graph has zero ROS 2 bridge nodes (#390, #636, #651). |

For the #651 cold-start check, run the complete Jetbot output module ten times
in succession. Start each run in a fresh Kit process and container with empty
writable Kit and NVIDIA compute caches. Record `[MODE STARTUP]`, RGB count,
first tick, step p95 and pytest exit status for each run. For the reverse
control, run `test_rgb_callback_receives_frame` twice with
`MODE_RGB_WAIT_SEC=2`, using the same cold-start conditions. On the second
run, have the RGB reader discard every sample. Native color must still appear,
with zero callbacks, first tick -1 and a failing RGB assertion. Track step
timing in #663 and cold-render latency or Vulkan allocation failures in #664.
