# Operations and driver reference

[First launch](../README.md)

## Differences from the official NVIDIA image

The default `BASE_IMAGE` is `nvcr.io/nvidia/isaac-sim:6.2.0.1`. Its Isaac Sim Python runtime, Newton components and ROS 2 bridge extension come from NVIDIA. Isaac Lab workloads use the separate `isaac_lab` project. The runtime stages use the bundled NumPy and add no separate Isaac Lab or Torch installation.

| Area | What this repository changes |
|---|---|
| Identity and storage (`sys`, `devel`) | The official image runs with UID/GID 1234 and uses `/isaac-sim` as its home. At build time we match the host UID/GID so bind-mounted files keep their owner. The user gets a writable home with `~/.cache` and `~/.nv`, plus write access to Kit data, cache and test output. |
| Kit startup (`devel`) | The build creates `extsUser`, `kit/exts` and `kit/extsPhysics` under `/isaac-sim` so Kit finds its extension directories without scanning the working directory. |
| Launch modes | The official entrypoint runs `runheadless.sh`. Our `gui`, `headless` and `stream` stages start idle so you can launch the driver with `just docker exec`. Only `gui` mounts X11. The stream driver uses NVIDIA’s `isaacsim.exp.full.streaming.kit` and can read the advertised address from `config/config.toml`. |
| Driver hooks | `kit.extra_args` passes extra arguments to Kit. `io.plugin` loads an application hook before the simulation timeline starts. |
| Development and tests | `sys` uses the Ubuntu package mirror selected by `APT_MIRROR_UBUNTU` in `setup.toml` and configures locale and time zone. `devel-base` adds Git, Vim, tmux and other shell tools. The Compose service `test` builds `devel-test`, which adds pytest, Bats, ShellCheck and Hadolint. |

In `devel` and its derived stages, `/usr/local/lib/base/entrypoint.sh` starts logging and sources `script/entrypoint.sh` (installed as `/entrypoint.sh`) in the same shell. Use this hook to export variables for the watchdog and workload. Return control to the base entrypoint so it can arm the watchdog and run the requested command.

The `devel` stage disables the official Kit log health check because the container can be healthy while it waits for a driver.

See the [Dockerfile](../Dockerfile), [stage settings](../setup.toml) and [driver](../framework/isaac_devkit/driver.py).

## Scenes and troubleshooting

From the host, run `just run scene <usd>` with a path visible inside the container. Relative paths start at the repository root (`~/work`). The default driver opens the USD, plays the timeline and updates until you quit. For custom behavior, pass a Python file defining one `IsaacDriver` subclass. Its `USD` takes precedence when set.

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

For ROS I/O, set `plugin = "module:function"` under `[io]` in `config/config.local.toml` or in the file selected by `--config` or `ISAAC_CONFIG`. The driver calls the plugin before playback. With the default empty string, the default driver loads no ROS modules.

To view D455 color and depth images in RViz, set the topics and fixed frame to match your robot’s ROS bring-up. [Original profile and handoff](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

To run a standalone Python example, choose a headless script from the [official Isaac Sim examples](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples). Replace `path/to/your_scene.py` with the script’s path inside the container. Relative paths start at the repository root (`~/work`).

```bash
just docker exec -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

```

Kit writes its session log to `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log` on the host. To follow the newest one:

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

`docker logs` on the container shows only its idle main process (`sleep infinity`), not the scripts you exec in.

### Startup warnings you can ignore

Kit prints a few warnings on every launch that do not affect the run:

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`, about 40 lines in the first 2 seconds. OmniHub is an optional local cache service for Nucleus assets. Its helper (`/usr/local/bin/hub`) exits with `Permission denied` inside the container, so Kit loads assets directly.
- `Extensions config 'extension.toml' doesn't exist '~/work/<dir>'`, one per top-level directory of the repo (about 15). These came from images built before this fix: the experience file's `extsUser` extension folder was missing from the image, the container user could not create it, and Kit searched the working directory for extensions instead. The image now creates the folder. If you still see these warnings, rebuild the stage with `just docker build -t <stage>`.

### Stopping a driver script

Ctrl+C in an interactive `just docker exec` reaches the script. Its SIGINT handler then shuts Kit down. But if the exec client is not a TTY, or if it is killed (a closed terminal, `timeout`, CI), the signal never reaches the script and **Kit keeps running** inside the container. To stop it reliably, record the PID when you start the script, as the example above does with `echo $$ > /tmp/isaac-driver.pid`. Then send SIGINT to that process's child, which is the Python that `python.sh` started:

```bash
just docker exec -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

Each container uses a private PID namespace, so `pkill` inside it sees only that container's processes. Avoid a bare `pkill -f <script>` because it can still match other processes in the same container. To stop everything in this checkout, use `just docker stop` to remove its containers and stop any Kit running inside.

## One image and one compose project per checkout

Every checkout of this repo on a host used to resolve the same image tag (`<hub>/isaac:<stage>`) and the same compose project (`<hub>-isaac`). `just docker build` then pruned the image another checkout had built, and `just docker stop` / `run` removed another checkout's containers (upstream: [base#1550](https://github.com/ycpss91255-lab/base/issues/1550), [base#1551](https://github.com/ycpss91255-lab/base/issues/1551), [base#1552](https://github.com/ycpss91255-lab/base/issues/1552)). Until base fixes that:

- Run `just setup slug` when setting up a checkout. If a shared name is detected later, the guard suggests `just setup slug` again. The recipe saves the image and Compose project names in the gitignored `setup.local.toml`. Both names start with `isaac-` followed by the first 12 hex digits of the SHA-256 hash of the checkout root’s `pwd -P` output, including its trailing newline. `./script/checkout_identity.sh isolate` is an alias for the same recipe. `./script/checkout_identity.sh show` prints the resolved names. Run `./script/checkout_identity.sh --help` to list the commands and their arguments.
- The pre build / run / stop hooks refuse to act on the shared names. `ISAAC_ALLOW_SHARED_IDENTITY=1` overrides that; CI's build steps use it.
- `just docker run` does not rebuild an image that already exists (base#1552). After pulling changes, run `just docker build -t <stage>` before `just docker run -t <stage>`.
- Disk cost: each checkout or worktree that builds has its own image tags (`<hub>/<slug>:<stage>`). The nominal size shown by `docker images` for a stage tag is at least 31.9 GB, the on-disk size the [README](../README.md#quick-start-headless) records for the pinned `6.2.0.1` base image alone. Shared layers mean removing a tag reclaims less disk space, and another checkout adds disk space only for layers it does not share. Deleting the checkout directory leaves the images in the Docker daemon.
- Before deleting a checkout, run `./script/checkout_identity.sh show` (requires `.env.generated`) and copy the slug from its `image: <hub>/<slug>:<stage>` line for cleanup. If the checkout is already gone, look up the image in `docker images`. Do not guess the slug from the directory name. A custom `PROJECT_NAME` can differ from `<hub>-<slug>`. Copy the project from the label output on the row for the deleted checkout's image.

  ```bash
  SLUG='<slug>'
  docker ps -a --format '{{.Label "com.docker.compose.project"}}  {{.Image}}  {{.Names}}'
  PROJECT='<project>'
  docker ps -a --filter "label=com.docker.compose.project=${PROJECT}" --format '{{.Names}}'
  docker ps -aq --filter "label=com.docker.compose.project=${PROJECT}" | xargs -r docker rm -f  # kills running containers. Use only for a checkout that no longer exists, never a live one
  docker images --filter "reference=*/${SLUG}:*"
  docker images --filter "reference=*/${SLUG}:*" --format '{{.Repository}}:{{.Tag}}' | xargs -r docker rmi
  ```

  Untagging an image with `docker rmi` frees nothing from shared layers another checkout still uses until the last tag referencing them is gone. The filters match the exact project and image slug. Do not widen them to `isaac*` and do not run `docker image prune -a`: the shared `test-tools:<base version>` image (next bullet) must not be removed by this procedure.
- One image stays shared: every build also builds the lint/bats tool image `test-tools:<base version>`, named by the pinned base version only. Every checkout and every repo on the host that pins the same base version writes the same tag, so do not delete it while another checkout may be building. `just docker build --clean-tools` removes it for all of them. It comes from base's `build.sh` and is tracked upstream on [base#1551](https://github.com/ycpss91255-lab/base/issues/1551).
- Containers started before isolating stay in the shared project. List them with `docker compose -p <hub>-isaac ps -a` and stop yours by name. `ISAAC_ALLOW_SHARED_IDENTITY=1 just docker stop` stops the whole shared project, other checkouts' containers included.

## Running one simulation per checkout

Run one simulation per checkout, using separate checkouts configured with `just setup slug` for parallel runs ([ADR-0019](adr/0019-remove-same-repo-multi-instance.md)).

- For a project started manually with Compose, run `docker compose -p <name> down` with the same project name used at startup.
- Each instance needs its own isolated `isaac-sim/` cache and data tree. Sharing writable cache directories silently corrupts the Kit cache of an already running instance. See [Cache layout](#cache-layout).
- Parallel headless runs need no port overrides. Override ports only for streaming.

## Runtime configuration

Isaac and the viewer use the defaults in `config/config.toml`. Put any local changes in `config/config.local.toml`, which Git ignores. The six `stream.*` settings apply to the stream stage. The physics, model and Kit settings apply to gui, headless and stream. Git and Docker ignore overrides matching `config/*.local.toml` or `config/config.*.toml`, such as `config/lab.local.toml` and `config/config.lab.toml`. Git tracks `config/config.toml`.

For one launch, use `just run stream --config lab.toml` or `just run scene robot.usd --config lab.toml`. The CLI takes priority over the shell’s `ISAAC_CONFIG=lab.toml`, followed by `ISAAC_CONFIG` in the `[environment]` table of `setup.local.toml` and then `setup.toml` (for example, `env_12 = "ISAAC_CONFIG=lab.toml"`). Base passes setup environment entries into the container. A selected file replaces `config/config.local.toml` and can override any subset of keys. Relative paths start at the checkout root. An empty or comments-only override uses all the defaults and still appears in the `[config] read:` line. The loader prints the files it reads and exits on an invalid or missing selected file.

| Setting | Default | Effect |
| --- | --- | --- |
| `physics.engine` | `"physx"` | Selects the physics engine at launch. Accepts `physx` or `newton`. |
| `models.search_path` | `["models"]` | Scene YAML searches these directories in order. Relative entries start at the checkout root. Absolute entries refer to the container. |
| `kit.extra_args` | `[]` | Kit receives each string as one argument, preserving spaces. |
| `stream.public_ip` | `"auto"` | Address advertised to Kit and the viewer. `auto` selects the IPv4 address of the default-route interface at startup. An explicit IPv4 address or hostname also works. |
| `stream.serve_port` | `5173` | Browser viewer HTTP (TCP). |
| `stream.signal_port` | `49100` | WebRTC signaling (TCP). |
| `stream.media_port` | `47998` | WebRTC media (UDP). |
| `stream.ui` | `"ui"` | Use `ui` for the full interface or `scene` for the scene only. |
| `stream.startup_timeout_s` | `60` | Positive integer seconds to wait for the viewer listener. |

Run `just stream check` (or `just stream check --config lab.toml`) to inspect the LAN IP, settings, port holders and suggested free ports without writing a file. Ports accept integers from 1 to 65535. If a port is busy, stop the owning checkout with `just docker stop` or change the named key in your active override and retry. Isaac exits on a missing model search directory.

## Model mounts and scene YAML

Mount a directory of USD models. Scene YAML resolves relative model paths under the container directories in `models.search_path`, searching from left to right.
Keep the scene YAML in your project. Set `robot.model` to the path of the robot USD relative to a directory in `models.search_path`.

If your scene YAML sets `environment.ground_plane: true`, set `environment.ground_overrides.usd_path` to the ground USD as well. Omitting the path raises a `ValueError`. Remove the old `ground_overrides.size` setting and define the dimensions in the asset.

To validate a USD asset, use Isaac Sim’s [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) tool.

## Connecting to the WebRTC livestream

[Connecting to the WebRTC livestream](../README.md#stream-viewer)

The [NVIDIA WebRTC Streaming Client](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html) also accepts the server hostname without a port. Connect one client at a time.

Move `network.public_ip`, `livestream.ports.serve/signal/media` and `livestream.ui` from the old `config/host.yaml` into `config/config.local.toml` as shown below. Move the top-level `physics_engine` value to `engine` under `[physics]`. The default remains `physx`. Move the YAML file aside after migration. Kit manages its HTTP extension port (default 8011).

```toml
[stream]
public_ip = "sim.local"
serve_port = 5174
signal_port = 49200
media_port = 48000
ui = "scene"
startup_timeout_s = 60
```

The stream stage passes the address and ports to the viewer through its environment.

All stages use PhysX by default. Newton currently cannot provide `joint_state`. To select Newton, add the following to `config/config.local.toml`.

```toml
[physics]
engine = "newton"
```

Run the [driver GPU test](../test/integration/pytest/test_driver_joint_motion.py) to verify that the selected engine is active and both Jetbot wheels respond to the driver.

To override the viewer image, set `OWV_IMAGE` in the environment when starting the stream container. For LAN viewing, allow the viewer HTTP port, WebRTC signaling (TCP) and the configured media port (UDP) between client and server.

## Driver configuration

Example commands in the driver section run inside the development container.

For a custom `IsaacDriver`, set `USD` to the stage path inside the container and call `run()`. Override `setup(stage)` to initialize after playback starts, `main()` to run a custom update loop, and `shutdown()` to release resources when that loop returns.

`IsaacDriver.BOOT_EXTENSIONS` defaults to `("isaacsim.core.nodes",)`. Kit also receives the physics engine arguments and `kit.extra_args`. The default PhysX engine adds no engine extension. Selecting Newton adds `--enable isaacsim.physics.newton`. The stream stage prepends its streaming arguments. To use ROS 2 with this driver, set `io.plugin` to the external plugin’s `module:function` and pass any Kit extensions it requires through `kit.extra_args`. Define sensors in the robot or object USD loaded by the scene.

When a driver builds a scene from YAML with `build_scene`, use `variant` under `robot` or an `objects` entry to map USD variant set names to selections. For the Robotiq 2F-85 gripper, `variant: {Physics: Physx_Loop}` selects `Physx_Loop` when the asset is referenced. If the asset does not define the set or selection, `build_scene` raises `ValueError` with the prim path, YAML key and available choices.

### Extra Kit arguments (`kit.extra_args`)

Add one string per argument in `config/config.local.toml`. Spaces inside a string are preserved.

```toml
[kit]
extra_args = ["--/app/isaac_test/marker=1"]
```

### Install plugin sources for a build

With Python 3.11+ and Git, run the helper on a TOML fixture and a new or empty destination. The example installs the contents of tag `v1.0` into `/opt/isaac/plugins/camera`.

```toml
[plugins]
"example/camera" = { version = "v1.0" }
```

```sh
python3 script/docker/install_plugins.py fixture.toml /opt/isaac/plugins
```

Each key is a GitHub `owner/repo` shorthand or an HTTPS or local `file://` repository URL. Each repository needs a distinct directory name and an exact Git tag. An absent or empty `[plugins]` table installs nothing. A missing version, unknown tag, or failed fetch reports the plugin and exits nonzero before publishing any plugins. Wiring this helper into the image build awaits base#2021.

### Startup plugin (`io.plugin`)

`IsaacDriver.run` reads `io.plugin` (`module:function`). After the stage is built and before the timeline plays, it imports the module and calls `function(stage, robot_prim, config)` once. `config` is an opaque dict (currently `usd_path` and `robot_prim`, the stage's default prim path). Unset or empty calls nothing and imports no ROS module. A malformed value, a module that cannot be imported, or a missing function each fail at startup with an error naming the cause. Only `IsaacDriver.run` supports it; `script/standalone_livestream_smoke.py` does not.

Set `plugin = "module:function"` under `[io]` in `config/config.local.toml` or in the file selected by `--config` or `ISAAC_CONFIG`.

```toml
[io]
plugin = "my_pkg.io:setup_io"
```

The base no longer ships the ROS 2 app templates. See the [original Python and C++ packages and downstream discussion](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18).

### Python output API (isaac#365)

`isaac_devkit.output.setup_output` always delivers simulation data through Python callbacks without ROS. It does not read an environment variable to select the output path. Kinds: `rgb` (uint8 `(H, W, 3)`), `depth` (float32 `(H, W)`), `joint_state` (`names` / `positions` / `velocities` / `efforts`), `imu` (`lin_acc` / `ang_vel` / `orientation`, order `w, x, y, z`), `lidar_3d` (C-contiguous float32 `(N, 3)` XYZ points in meters), and `lidar_2d` (paired float32 `(N,)` vectors of `ranges` in meters and increasing `angles` in radians on a fixed grid from the USD lidar profile; unfilled ranges are `-1`, and each bin keeps the last GMO return). The GPU to CPU copy happens only for kinds that have a registered consumer. The `isaac_ros_io` plugin provides ROS output through `io.plugin`.
RGB, depth, and both lidar callbacks deliver each sample once. Physics-only steps after a render produce no more callbacks for that sample.

Depth is delivered as the official API returns it. Pixels with no object are `+inf` (use `np.isfinite`, not `== 0`).

Each callback carries `stamp` (simulation seconds, `float`), `physics_step` (`int`) and `stamp_estimated` (`bool`). IMU and joint-state callbacks use the time and step reported by the sensor (`stamp_estimated=False`). In the default `SimulationApp.update()` loop, RGB and depth cameras estimate the represented state two physics steps before readout. RTX lidar estimates it five steps before readout for each new scan. Elapsed seconds use the configured physics timestep. Both estimates set `stamp_estimated=True` and can vary in accuracy by host and driver loop. Camera and lidar readers skip repeated samples. The hub delivers each sensor independently. [Timing measurements and upstream API request](https://github.com/isaac-sim/IsaacSim/issues/960).

```python
from isaac_devkit.output import CameraOutput, JointOutput, setup_output

out = setup_output(
    cameras=[CameraOutput("rgb", "/World/Robot/cam", 640, 480)],
    joint=JointOutput("/World/Robot"),
)
out.register(lambda f: print(f.kind, f.stamp, f.physics_step, f.stamp_estimated),
             kinds=["rgb", "joint_state"])
# per app.update():
out.step()
```

## Cache layout

Kit stores runtime state under `${WS_PATH}/isaac-sim/`. Check `WS_PATH` in `.env.generated`. A standalone clone mounts the checkout. Under an ancestor named `*_ws`, the detected workspace can be that ancestor.

| Host | Container | Purpose |
|------|-----------|---------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data (`user.config.json`, pipapi envs) |
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `~/.cache/ov` | Omniverse cache (shader build, mostly) |
| `isaac-sim/ov/data` | `~/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `~/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `~/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `~/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `~/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `~/Documents` | User Documents (USD scenes etc.) |

Self-hosted GPU jobs run setup inside the runner container, where the package database cannot report whether the Docker host has the NVIDIA Container Toolkit. Before generating Compose, each job sets `deploy.gpu_mode` to `force` in the checkout’s `setup.local.toml` so Compose requests GPU devices.

GPU jobs that use the shared cache helper mount a separate copy of the Kit and CUDA compute caches for each run. The runner uses `ISAAC_CI_CACHE_ROOT` when set. Otherwise it uses `$RUNNER_TEMP/isaac-ci-cache`, falling back to `$HOME/isaac-ci-cache` if `RUNNER_TEMP` is unset. GitHub Actions clears `RUNNER_TEMP` between jobs, so the default cache lasts for one job.

The seed lives under `<key>/seed` within the cache root. The key combines the Dockerfile `BASE_IMAGE` tag (overridable with `ISAAC_CI_CACHE_KEY`) and the NVIDIA driver version (`nodriver` if unavailable).

A warm job copies the seed into `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>[-<part>]` beside it. Split jobs append their part name, as in `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>-pytest`. A successful job replaces the seed under a lock. Failed and cancelled jobs discard their copy. RC and patch tags, the manual **final_acceptance** input, and `ISAAC_CI_COLD_CACHE=1` start with empty caches and discard them on exit. The runner cleans up abandoned runs older than a day and retains the two most recent keys.

A push of an RC tag (`vX.Y.Z-rcN`) or a patch tag (`vX.Y.Z`, Z > 0) selects all CI groups. GPU jobs receive `ISAAC_CI_COLD_CACHE=1` with three exceptions. `stream-readme-acceptance` configures a Compose project for each run attempt. `headless-readme-acceptance` and `headless-just-commands` start from fresh release bundles in temporary directories. Release requires every job in `gate` to succeed, including `stream-visual-e2e`. A missing or skipped result blocks publication.

The stream visual job uploads its evidence on success and failure. For RC and patch tags, the release job downloads this run’s artifact, checks its attested commit SHA and run ID (the attempt is whatever the artifact attests, so re-running only the failed release job still passes), and recomputes the red-cube verdict from the saved video frame and the last passing WebRTC sample.

Pull requests and the merge queue do not run the GPU jobs. `gate` checks the hosted results and lists the expected GPU skips. Pushes to main run all groups, including `docs-unit` and the GPU jobs. For formal promotion (`vX.Y.0`), CI checks the tag against the validated RC and skips the tests and image builds. Attach local GPU results to a PR that touches GPU paths (isaac#858).

Kit creates `isaac-sim/documents/Kit/shared/screenshots` with mode 000 when the directory does not exist yet. `init_isaac_dirs.sh` pre-creates it as 0755 and repairs a mode-000 one.

The containers report no health status (`HEALTHCHECK NONE`). The NGC base image's check greps a Kit log for `App is loaded`, but these containers idle with no Kit by design, so it marked every one of them `unhealthy`.

First headless launch spends 1–3 min compiling shaders; subsequent launches start in `< 30s` thanks to the persisted caches.

## Container user

The container runs as a host-UID-aligned non-root user (`USER_NAME` from `.env.generated`, UID 1000 by default). The user is added, by numeric gid, to the group of the base image's official account (probed from its `USER`, not hard-coded) so it can read `/isaac-sim/*` (mode `0750`). The MJCF importer and its UI grant this group write access to their `data` directories and the importer’s `data/mjcf` directory so the UI can export beside the source XML. Files written through `~/work` (mounted to `${WS_PATH}` on the host) keep their host owner — no `chown` dance.

Interactive Bash loads `~/.bashrc.d/*.sh` using the upstream Bash configuration. The legacy ROS workspace helper `swc` has been removed.

## Container permissions

The defaults grant the minimum permissions needed for headless simulation and livestreaming. If your GUI or a special device needs more access, copy only the required settings below into `setup.local.toml`. To expose a single device, replace `/dev:/dev` with its mapping, such as `/dev/video0:/dev/video0`.

```toml
[security]
privileged = true

[[devices.bindings]]
path = "/dev:/dev"

[[security.cap_add]]
cap = "SYS_ADMIN"

[[security.cap_add]]
cap = "NET_ADMIN"

[[security.cap_add]]
cap = "MKNOD"
```

## EULA

Setup sets `ACCEPT_EULA=Y` by default to accept the license. Telemetry requires a separate opt-in. To opt in, add `env_2 = "PRIVACY_CONSENT=Y"` under `[environment]` in `setup.toml` and run `just docker setup apply` before starting a new container. [NVIDIA container environment variables](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html#environment-variables)

## Promoting a release candidate

For a major or minor release (`vX.Y.0`), CI compares its Git tree with the highest-numbered `vX.Y.0-rcN`. Publication requires identical trees and a successful latest `main.yaml` push run for that RC tag and commit. The formal tag skips the test suite and image build. To run the same check locally, fetch all tags, authenticate `gh` with Actions read access, and run `script/ci/check_release_tree.sh v1.2.0` with the version to promote.

Before creating the formal GitHub Release, the release job downloads the stream visual evidence from that RC run and verifies it against the RC commit and run ID (the attempt is whatever the artifact attests, so a release-only re-run of the RC still passes). Missing or expired artifacts block promotion. RCs tagged before stream evidence was attested have no `attestation.json`, and artifacts are retained for 90 days by default, so the first formal version after this change must use an RC tagged after the change, and an RC whose artifact has expired must be tagged again.

For the checks that validate an RC before promotion, see the [RC and patch release checks](test/TEST.md#rc-and-patch-release-checks-673).

## Test commands

To run one Bats group in the test image, use `bats --filter-tags core /smoke_test/`. Replace `core` with the group you want to run.

[The GUI test image](../test/gui/Dockerfile) adds Xvfb to this checkout’s `gui` image. The runtime test uses Xvfb with GLX to trigger the Cube menu action and verify the new USD prim. See the [local test commands](test/TEST.md#gui-runtime-428).

Export `FORBIDDEN_NAMES` as a comma-separated list before running the hosted core tests to scan tracked files. If the variable is unset, the scanner reports `SKIPPED` and the tests continue.
