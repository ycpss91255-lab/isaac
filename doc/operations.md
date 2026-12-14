# Operations and driver reference

[First launch](../README.md)

## Differences from the official NVIDIA image

The default `BASE_IMAGE` is `nvcr.io/nvidia/isaac-sim:6.2.0.1`. Its Isaac Sim Python runtime, Newton components and ROS 2 bridge extension come from NVIDIA. Isaac Lab workloads use the separate `isaac_lab` project. The runtime stages use the bundled NumPy and add no separate Isaac Lab or Torch installation.

| Area | What this repository changes |
|---|---|
| Identity and storage (`sys`, `devel`) | The official image runs with UID/GID 1234 and uses `/isaac-sim` as its home. At build time we match the host UID/GID so bind-mounted files keep their owner. The user gets a writable home with `~/.cache` and `~/.nv`, plus write access to Kit data, cache and test output. |
| Kit startup (`devel`) | The build creates `extsUser`, `kit/exts` and `kit/extsPhysics` under `/isaac-sim` so Kit finds its extension directories without scanning the working directory. |
| Launch modes | The official entrypoint runs `runheadless.sh`. Our `gui`, `headless` and `stream` stages start idle so you can launch the driver with `just docker exec`. Only `gui` mounts X11. The stream driver uses NVIDIA’s `isaacsim.exp.full.streaming.kit` and can read the advertised address from `config/host.yaml`. |
| Driver hooks | `ISAAC_KIT_EXTRA_ARGS` passes extra arguments to Kit. `ISAAC_IO_PLUGIN` loads an application hook before the simulation timeline starts. |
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

For ROS I/O, set `ISAAC_IO_PLUGIN=module:function` in the container environment. The driver calls the plugin before playback. With the variable unset or empty, the default driver loads no ROS modules.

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
- Disk cost: each checkout or worktree that builds has its own image tags (`<hub>/<slug>:<stage>`). The nominal size shown by `docker images` is about 21 GB per stage tag. Shared layers mean removing a tag reclaims less disk space. Deleting the checkout directory leaves the images in the Docker daemon.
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

To preview worktree cleanup, use `scripts/worktree-prune.sh <workspace> --dry-run` from [software_factory’s worktree-tools](https://github.com/ycpss91255-lab/software_factory/tree/agent/worktree-tools). The [handoff issue](https://github.com/ycpss91255-lab/software_factory/issues/618) tracks the former `just cleanup-merged` recipe and merge train.

## Running multiple instances

Run one instance per checkout, using separate checkouts configured with `just setup slug` for parallel runs ([ADR-0019](adr/0019-remove-same-repo-multi-instance.md)).

- For a project started manually with Compose, run `docker compose -p <name> down` with the same project name used at startup.
- Each instance needs its own isolated `isaac-sim/` cache and data tree. Sharing writable cache directories silently corrupts the Kit cache of an already running instance. See [Cache layout](#cache-layout).
- Parallel headless runs need no port overrides. Override ports only for streaming.

## Model mounts and scene YAML

[Archived example scene](https://github.com/ycpss91255-lab/isaac_physics_test/issues/36) and [model directory map](https://github.com/ycpss91255-lab/sim_asset/issues/148).

Mount a directory of USD models, such as [sim_asset](https://github.com/ycpss91255-lab/sim_asset) or the output of `asset_converter`. Scene YAML resolves relative model paths under the container directories in `MODEL_PATH`, searching from left to right.
Keep the scene YAML in your project. Set `robot.model` to the path of the robot USD relative to a directory in `MODEL_PATH`.

If your scene YAML sets `environment.ground_plane: true`, set `environment.ground_overrides.usd_path` to the ground USD as well. For example, convert the `sim_asset` model `env/room/ground` and use the exported USD path. Omitting the path raises a `ValueError`. Remove the old `ground_overrides.size` setting and define the dimensions in the asset.

To validate a USD asset, use Isaac Sim’s [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) tool.

## Connecting to the WebRTC livestream

[Connecting to the WebRTC livestream](../README.md#stream-viewer)

The [NVIDIA WebRTC Streaming Client](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html) also accepts the server hostname without a port. Connect one client at a time.

To create the gitignored per-host file, copy `script/host.yaml.example` to `config/host.yaml`. The post-run hook copies it into Isaac and mounts it in the viewer. The web-viewer entrypoint uses `network.public_ip` for `SIGNALING_SERVER`. On the Isaac side, `runheadless-host-config.sh` passes the address to Kit as `--/exts/omni.kit.livestream.app/primaryStream/publicIp`. The Python `IsaacDriver` also sets this argument when `ISAAC_LIVESTREAM` is `1` or `2`. For the driver, `PUBLIC_IP` overrides the file value, and an explicit endpoint in `ISAAC_KIT_EXTRA_ARGS` takes precedence over both.

For `SimulationApp(config)` scripts, `parse_livestream_env` enables the WebRTC extension in headless mode for `ISAAC_LIVESTREAM=1` or `2`. `IsaacDriver` loads NVIDIA’s bundled streaming experience for both values.
When the driver uses `PUBLIC_IP`, it raises `ValueError` if the value contains characters outside `[A-Za-z0-9.-]`.

In `config/host.yaml`, use `livestream.ui` to show the menus, panels, and Stage tree. The example also overrides all four ports. Copy only the settings you need before starting the stream container.

```yaml
livestream:
  ui: ui
  ports:
    signal: 49200
    media: 48000
    serve: 5174
    api: 8222
```

Ports accept integers from 1 to 65535. With a port omitted, WebRTC signaling (`signal`) uses 49100, WebRTC negotiates `media` via SDP, the browser viewer (`serve`) uses 5173, and Kit chooses its HTTP `api` port.

Open the URL printed after `Viewer:` by `just run stream`. It uses `network.public_ip` (default `localhost`) and the port the viewer bound, including the fallback when the requested port is busy.

For configured ports, `runheadless-host-config.sh` passes `ISAAC_SIGNAL_PORT` to Kit as `--/exts/omni.kit.livestream.app/primaryStream/signalPort` and `ISAAC_MEDIA_PORT` as `--/exts/omni.kit.livestream.app/primaryStream/streamPort`, matching NVIDIA’s Isaac Sim 6.2 launcher.

Omit `ui` or set it to `scene` to stream only the scene. The stream wrapper (`runheadless-host-config.sh`) launches Kit directly and passes `--/app/window/hideUi=true` for `scene` or `--/app/window/hideUi=false` for `ui`. The Python `SimulationApp` driver sets the `hide_ui` config key to `True` for `scene` or `False` for `ui`. [NVIDIA SimulationApp configuration](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/py/source/extensions/isaacsim.simulation_app/docs/index.html#isaacsim.simulation_app.SimulationApp.DEFAULT_LAUNCHER_CONFIG)

To use Newton, set the top-level `physics_engine` key in `config/host.yaml` before starting the stream container (the stream ignores this key under `livestream:`).

```yaml
physics_engine: newton
```

Omit the key or set it to `physx` to use PhysX. Selecting `newton` also enables the `isaacsim.physics.newton` Kit extension.
Headless containers and scripts run directly skip the stream post-run hook, so set the `ISAAC_PHYSICS_ENGINE` environment variable to `physx` or `newton` in those environments.

Run the [driver GPU test](../test/integration/pytest/test_driver_joint_motion.py) to verify that the selected engine is active and both Jetbot wheels respond to the driver.

To override the viewer image, set `OWV_IMAGE` in the environment when starting the stream container. For LAN viewing, allow the viewer HTTP port, WebRTC signaling (TCP) and negotiated media (UDP) between client and server.

## Driver configuration

Example commands in the driver section run inside the development container.

For a custom `IsaacDriver`, set `USD` to the stage path inside the container and call `run()`. Override `setup(stage)` to initialize after playback starts, `main()` to run a custom update loop, and `shutdown()` to release resources when that loop returns.

The base `IsaacDriver` enables only `isaacsim.core.nodes` at boot. To use ROS 2 with this driver, set `ISAAC_IO_PLUGIN` to the external plugin’s `module:function` and pass any Kit extensions it requires through `ISAAC_KIT_EXTRA_ARGS`. Define sensors in sim_asset TOML. asset_converter writes them into the robot or object USD that the scene loads.

When a driver builds a scene from YAML with `build_scene`, use `variant` under `robot` or an `objects` entry to map USD variant set names to selections. For the Robotiq 2F-85 gripper, `variant: {Physics: Physx_Loop}` selects `Physx_Loop` when the asset is referenced. If the asset does not define the set or selection, `build_scene` raises `ValueError` with the prim path, YAML key and available choices.

### Extra Kit arguments (`ISAAC_KIT_EXTRA_ARGS`)

`IsaacDriver.run` reads `ISAAC_KIT_EXTRA_ARGS`, splits it on whitespace, and appends the tokens to the Kit arguments it boots with (after the built-in boot arguments). Unset, empty or whitespace-only leaves behaviour unchanged. Only `IsaacDriver` reads this variable; `script/standalone_livestream_smoke.py` does not support it.

```bash
export ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1'
/isaac-sim/python.sh my_driver.py
# or, on one line:
ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1' /isaac-sim/python.sh my_driver.py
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

### Startup plugin (`ISAAC_IO_PLUGIN`)

`IsaacDriver.run` reads `ISAAC_IO_PLUGIN` (`module:function`). After the stage is built and before the timeline plays, it imports the module and calls `function(stage, robot_prim, config)` once. `config` is an opaque dict (currently `usd_path` and `robot_prim`, the stage's default prim path). Unset or empty calls nothing and imports no ROS module. A malformed value, a module that cannot be imported, or a missing function each fail at startup with an error naming the cause. Only `IsaacDriver.run` supports it; `script/standalone_livestream_smoke.py` does not.

```bash
export ISAAC_IO_PLUGIN='my_pkg.io:setup_io'
/isaac-sim/python.sh my_driver.py
# or, on one line:
ISAAC_IO_PLUGIN='my_pkg.io:setup_io' /isaac-sim/python.sh my_driver.py
```

The base no longer ships the ROS 2 app templates. See the [original Python and C++ packages and downstream discussion](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18).

### Python output API (isaac#365)

`isaac_devkit.output.setup_output` always delivers simulation data through Python callbacks without ROS. It does not read an environment variable to select the output path. Kinds: `rgb` (uint8 `(H, W, 3)`), `depth` (float32 `(H, W)`), `joint_state` (`names` / `positions` / `velocities` / `efforts`), `imu` (`lin_acc` / `ang_vel` / `orientation`, order `w, x, y, z`), `lidar_3d` (C-contiguous float32 `(N, 3)` XYZ points in meters), and `lidar_2d` (paired float32 `(N,)` vectors of `ranges` in meters and increasing `angles` in radians on a fixed grid from the USD lidar profile; unfilled ranges are `-1`, and each bin keeps the last GMO return). The GPU to CPU copy happens only for kinds that have a registered consumer. The `isaac_ros_io` plugin provides ROS output through `ISAAC_IO_PLUGIN`.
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

For the per-step cost benchmark and its run instructions, see the [OutputHub benchmark handoff](https://github.com/ycpss91255-lab/isaac_physics_test/issues/37).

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

Self-hosted GPU CI mounts a separate copy of the Kit and CUDA compute caches for each run. The runner uses `ISAAC_CI_CACHE_ROOT` when set. Otherwise it uses `$RUNNER_TEMP/isaac-ci-cache`, falling back to `$HOME/isaac-ci-cache` if `RUNNER_TEMP` is unset. GitHub Actions clears `RUNNER_TEMP` between jobs, so the default cache lasts for one job.

The seed lives under `<key>/seed` within the cache root. The key combines the Dockerfile `BASE_IMAGE` tag (overridable with `ISAAC_CI_CACHE_KEY`) and the NVIDIA driver version (`nodriver` if unavailable).

A warm job copies the seed into `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>` beside it. A successful job replaces the seed under a lock. Failed and cancelled jobs discard their copy. Release tags, the manual **final_acceptance** input, and `ISAAC_CI_COLD_CACHE=1` start with empty caches and discard them on exit. The runner cleans up abandoned runs older than a day and retains the two most recent keys.

A push of an RC tag (`vX.Y.Z-rcN`) or a patch tag (`vX.Y.Z`, Z > 0) selects all CI groups and sends `ISAAC_CI_COLD_CACHE=1` to the GPU jobs. Release requires every job in `gate` to succeed, including `stream-visual-e2e`. A missing or skipped result blocks publication.

The stream visual job uploads its evidence on success and failure. Before publication, the release job downloads this run’s artifact, checks its attested commit SHA and run ID (the attempt is whatever the artifact attests, so re-running only the failed release job still passes), and recomputes the red-cube verdict from the saved video frame and the last passing WebRTC sample.

Pull requests and the merge queue do not run the GPU jobs. `gate` judges only the hosted jobs for those events and lists each GPU job as skipped by policy. A push to main and a release tag run the GPU jobs, and `gate` requires them to succeed. Attach local GPU results to a PR that touches GPU paths (isaac#858).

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

Setup sets `ACCEPT_EULA=Y` by default to accept the license. Telemetry requires a separate opt-in. To opt in, add `env_2 = "PRIVACY_CONSENT=Y"` under `[environment]` in `setup.toml` and run `./script/setup.sh apply` before starting a new container. [NVIDIA container environment variables](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html#environment-variables)

## Promoting a release candidate

For a major or minor release (`vX.Y.0`), CI compares its Git tree with the highest-numbered `vX.Y.0-rcN`. Publication requires identical trees and a successful latest `main.yaml` push run for that RC tag and commit. The formal tag skips the test suite and image build. To run the same check locally, fetch all tags, authenticate `gh` with Actions read access, and run `script/ci/check_release_tree.sh v1.2.0` with the version to promote.

Before creating the formal GitHub Release, the release job downloads the stream visual evidence from that RC run and verifies it against the RC commit and run ID (the attempt is whatever the artifact attests, so a release-only re-run of the RC still passes). Missing or expired artifacts block promotion. RCs tagged before stream evidence was attested have no `attestation.json`, and artifacts are retained for 90 days by default, so the first formal version after this change must use an RC tagged after the change, and an RC whose artifact has expired must be tagged again.

For the checks that validate an RC before promotion, see the [RC and patch release checks](test/TEST.md#rc-and-patch-release-checks-673).

## Test commands

To run one Bats group in the test image, use `bats --filter-tags core /smoke_test/`. Replace `core` with the group you want to run.

[The GUI test image](../test/gui/Dockerfile) adds Xvfb to this checkout’s `gui` image. The runtime test uses Xvfb with GLX to trigger the Cube menu action and verify the new USD prim. See the [local test commands](test/TEST.md#gui-runtime-428).

Export `FORBIDDEN_NAMES` as a comma-separated list before running the hosted core tests to scan tracked files. If the variable is unset, the scanner reports `SKIPPED` and the tests continue.
