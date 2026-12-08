# isaac

**[English](README.md)** | **[繁體中文](doc/README.zh-TW.md)** | **[简体中文](doc/README.zh-CN.md)** | **[日本語](doc/README.ja.md)**

A reusable base repository for NVIDIA Isaac Sim 6.2.0. The Docker development environment is built on [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base).

Downstream projects pin this repository as a Git submodule and import the shared Python framework from [framework/isaac_devkit/](framework/isaac_devkit/). Import the driver with `from isaac_devkit.driver import IsaacDriver`. [src/](src/README.md) contains driver scripts outside the downstream framework contract.

Scene spawning and articulation drive defaults use Isaac Sim Core Experimental (`isaacsim.core.experimental`). Configure asset physics in sim_asset for asset_converter to write into USD. `IsaacDriver` starts Kit with `isaacsim.SimulationApp`. Downstream application nodes (CoreSAM, AGV bring-up) and the ROS 1 / ROS 2 bridge for Noetic interop live in sibling docker folders.

## Prerequisites

- NVIDIA Linux x86_64 driver `595.58.03` (version tested by NVIDIA for Isaac Sim 6.2.0). [Official requirements](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080` (or equivalent), VRAM `>= 16 GB`
- Docker + nvidia-container-toolkit
- ~50 GB free disk. A runtime image is about 21 GB, including the 20.7 GB NGC base. Stages share layers. Allow extra space for BuildKit and 5–10 GB for caches after the first launch.

NGC image (`nvcr.io/nvidia/isaac-sim:6.2.0.1`, the 6.2.0 GA build -- see the `Dockerfile` `BASE_IMAGE` comment for why not `:6.2.0`) is publicly pullable — no `docker login nvcr.io` required.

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

See the [Dockerfile](Dockerfile), [stage settings](setup.toml) and [driver](framework/isaac_devkit/driver.py).

## Quick Start

From a fresh clone, run these two first-time steps from the repo root:

```bash
./script/checkout_identity.sh isolate   # first time only — gives this checkout its own image tag + compose project
./script/init_isaac_dirs.sh             # first time only — runs ./script/setup.sh apply, creates the 10 host-owned cache dirs
```

> The cache dirs must exist and be owned by you **before** a container mounts them. Otherwise the docker daemon creates them as **root**, and Kit cannot write its caches. `init_isaac_dirs.sh` creates them, and the pre-run hook runs it again before every `just docker run`. If they are already root-owned, the script stops and prints a `chown` fix.
>
> `just docker run -t <stage>` checks the top-level bind mounts and those for the selected stage in the merged `setup.toml` and `setup.local.toml`. If a source is missing, the command lists its path and stops before starting the container. For a directory such as `./models`, run `mkdir -p ./models` from the repository root. For a file mount, put the file at the source path.

Then pick **one** path. The stages are independent: build only the stage you are going to run. The devel build is **not** needed before the headless path.

| You want to | Build | Run |
|---|---|---|
| Run a headless scene | `just docker build -t headless` | `just docker run -t headless -d`, then [Headless: bring Isaac up and run a scene](#headless-bring-isaac-up-and-run-a-scene) |
| An interactive shell to develop in | `just docker build` (devel) | `just docker run` |
| Watch the sim over WebRTC | `just docker build -t stream` | `just docker run -t stream -d`, then [Connecting to the WebRTC livestream](#connecting-to-the-webrtc-livestream) |

A cold build pulls the 20.7 GB NGC base image. Pull time depends on network speed. Later builds reuse cached layers across stages.

Production stages (both idle on startup — exec driver scripts into the running container):

```bash
just docker run -t headless -d                             # pure sim, no streaming (ISAAC_LIVESTREAM=0)
just docker run -t stream -d                               # sim + WebRTC streaming (ISAAC_LIVESTREAM=2)
just docker exec -t stream /isaac-sim/python.sh <script>   # run a driver script
```

> Stage tree: `devel-base` -> `devel` (shared layer: isaac code + common config) -> `gui` / `stream` / `headless`. Only the `gui` service mounts X11 (`["stage:gui"] "gui.mode" = "force"` in `setup.toml`; top-level `[gui]` sets `mode = "off"`, so `devel` and the other stages mount none): `just docker run -t gui`. Two stages auto-emitted as profile-gated compose services per [base #215](https://github.com/ycpss91255-lab/base/issues/215): `headless` (pure sim, `ISAAC_LIVESTREAM=0`) and `stream` (sim + WebRTC, `ISAAC_LIVESTREAM=2`). Both idle on startup — the container stays up and you exec driver scripts in via `just docker exec -t <stage> <cmd>`. Use `just docker run -t <stage> -d` to launch.

### Headless: bring Isaac up and run a scene

Start the headless container once for the session.

```bash
just docker build -t headless
just docker run -t headless -d
```

Run `just --list --list-submodules` from the repository root to see the arguments and description for `run scene`.

From the host, run `just run scene <usd>` with a path visible inside the container. Relative paths start at the repository root (`~/work`). The default driver opens the USD, plays the timeline and updates until you quit. For custom behavior, pass a Python file defining one `IsaacDriver` subclass. Its `USD` takes precedence when set.

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

For ROS I/O, set `ISAAC_IO_PLUGIN=module:function` in the container environment. The driver calls the plugin before playback. With the variable unset or empty, the default driver loads no ROS modules.

To view D455 color and depth images in RViz, set the topics and fixed frame to match your robot’s ROS bring-up. [Original profile and handoff](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

To run a standalone Python example, choose a headless script from the [official Isaac Sim examples](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples). Replace `path/to/your_scene.py` with the script’s path inside the container. Relative paths start at the repository root (`~/work`).

```bash
./script/exec.sh -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

just docker stop
```

Kit writes its session log to `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log` on the host. To follow the newest one:

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

`docker logs` on the container shows only its idle main process (`sleep infinity`), not the scripts you exec in.

> Commands with a quoted `bash -c '...'` go through `./script/exec.sh` instead of `just docker exec`. In base v0.42.0, the `just` recipe re-splits its arguments, so the quoted command and any `>` would run on the host. base fixed this in v0.43.0-rc5 (base PR #1298), and this repo still pins v0.42.0 (#297).

### Startup warnings you can ignore

Kit prints a few warnings on every launch that do not affect the run:

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`, about 40 lines in the first 2 seconds. OmniHub is an optional local cache service for Nucleus assets. Its helper (`/usr/local/bin/hub`) exits with `Permission denied` inside the container, so Kit loads assets directly.
- `Extensions config 'extension.toml' doesn't exist '/home/<user>/work/<dir>'`, one per top-level directory of the repo (about 15). These came from images built before this fix: the experience file's `extsUser` extension folder was missing from the image, the container user could not create it, and Kit searched the working directory for extensions instead. The image now creates the folder. If you still see these warnings, rebuild the stage with `just docker build -t <stage>`.

### Stopping a driver script

Ctrl+C in an interactive `just docker exec` reaches the script. Its SIGINT handler then shuts Kit down. But if the exec client is not a TTY, or if it is killed (a closed terminal, `timeout`, CI), the signal never reaches the script and **Kit keeps running** inside the container. To stop it reliably, record the PID when you start the script, as the example above does with `echo $$ > /tmp/isaac-driver.pid`. Then send SIGINT to that process's child, which is the Python that `python.sh` started:

```bash
./script/exec.sh -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

Each container uses a private PID namespace, so `pkill` inside it sees only that container's processes. Avoid a bare `pkill -f <script>` because it can still match other processes in the same container. To stop everything in this checkout, use `just docker stop` to remove its containers and stop any Kit running inside.

### One image and one compose project per checkout

Every checkout of this repo on a host used to resolve the same image tag (`<hub>/isaac:<stage>`) and the same compose project (`<hub>-isaac`). `just docker build` then pruned the image another checkout had built, and `just docker stop` / `run` removed another checkout's containers (upstream: [base#1550](https://github.com/ycpss91255-lab/base/issues/1550), [base#1551](https://github.com/ycpss91255-lab/base/issues/1551), [base#1552](https://github.com/ycpss91255-lab/base/issues/1552)). Until base fixes that:

- `./script/checkout_identity.sh isolate` writes `[[image.rules]] rule = "string:isaac-<dir>-<hash>"` (and `[project] name`) into the gitignored `setup.local.toml`. The image tag, the compose project and the container names all follow it. `./script/checkout_identity.sh show` prints what this checkout resolves to. Run `./script/checkout_identity.sh --help` to list the commands and their arguments.
- The pre build / run / stop hooks refuse to act on the shared names. `ISAAC_ALLOW_SHARED_IDENTITY=1` overrides that; CI's build steps use it.
- `just docker run` does not rebuild an image that already exists (base#1552). After pulling changes, run `just docker build -t <stage>` before `just docker run -t <stage>`.
- Disk cost: each checkout or worktree that builds has its own image tags (`<hub>/isaac-<dir>-<hash>:<stage>`). The nominal size shown by `docker images` is about 21 GB per stage tag. Shared layers mean removing a tag reclaims less disk space. Deleting the checkout directory leaves the images in the Docker daemon.
- Cleaning up a deleted checkout: take the `isaac-<dir>-<hash>` name from `./script/checkout_identity.sh show` (run it before deleting the directory; it needs `.env.generated`) or from `docker images`. A custom `PROJECT_NAME` can differ from `<hub>-<slug>`. Copy the project from the label output on the row for the deleted checkout's image.

  ```bash
  SLUG='isaac-<dir>-<hash>'   # exact name, e.g. from "image: <hub>/<SLUG>:<stage>"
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

### Running multiple instances

One instance per checkout is the deliberate default. This repo removed its built-in support for running several instances from one checkout ([ADR-0019](src/doc/adr/0019-remove-same-repo-multi-instance.md)). To run N instances, use multi_run to launch this repo's `compose.yaml` N times. The design is recorded in [multi_run#15](https://github.com/ycpss91255-lab/multi_run/issues/15).

- Give each instance a unique compose project name with `-p <name>`. This keeps `just docker stop` scoped to its own instance and prevents a new run from adopting a stale instance.
- Each instance needs its own isolated `isaac-sim/` cache and data tree. Sharing writable cache directories silently corrupts the Kit cache of an already running instance. See [Cache layout](#cache-layout).
- Parallel headless runs need no port overrides. Override ports only for streaming.

Available GPU memory sets the practical instance count. On a 32607 MiB card, each running Isaac instance used about 3.9 GiB, enough for 6–7 instances. Divide your card's available memory in GiB by 3.9 for an estimate. The instances share GPU compute, so each runs more slowly.

## Mounting local USD models

Mount a directory of USD models, such as [sim_asset](https://github.com/ycpss91255-lab/sim_asset) or the output of `asset_converter`. Scene YAML resolves relative model paths under the container directories in `MODEL_PATH`, searching from left to right.
Keep the scene YAML in your project. Set `robot.model` to the path of the robot USD relative to a directory in `MODEL_PATH`.

If your scene YAML sets `environment.ground_plane: true`, set `environment.ground_overrides.usd_path` to the ground USD as well. For example, convert the `sim_asset` model `env/room/ground` and use the exported USD path. Omitting the path raises a `ValueError`. Remove the old `ground_overrides.size` setting and define the dimensions in the asset.

To validate a USD asset, use Isaac Sim’s [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) tool.

1. If `setup.local.toml` already exists, merge the sample’s `environment.env_10` and volume entries into it, keeping your checkout identity and other mounts. For a new file, run `cp setup.isaac_sample.toml setup.local.toml`.
2. Edit the model mount’s `source` to point to your models. Keep its read-only target at `/home/${USER_NAME}/models/sim_asset` so scenes resolve the same paths on every machine. If you add model mounts, add their container paths to `MODEL_PATH`, separated by colons.
3. Start the container with `just docker run -t headless -d`.

Base replaces the entire `[[volumes]]` list when it applies the local configuration. Keep every mount from `setup.toml` in your copy and update it whenever the repo adds a mount. Before starting the container, `just docker run` warns about missing source and target pairs and continues startup. A local configuration without a volume list inherits the repository mounts.

## Connecting to the WebRTC livestream

Isaac Sim 6.2.0 uses the NVCF (`omni.services.livestream.nvcf`) livestream protocol. Connect with the desktop client or a browser-based viewer:

1. Download the **Isaac Sim WebRTC Streaming Client** from [NVIDIA docs — manual livestream clients](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html). Use the client version NVIDIA lists there for your Isaac Sim release.
2. While `stream` is running, launch the client and enter Server: `<server-ip>` (use `localhost` for same-machine, the server's LAN IP otherwise). **Do not add `:8011` or any port suffix** — the client manages signaling/data ports internally; appending a port routes through the wrong path and yields a black screen.
3. Click Connect. First-time shader compile takes 1–3 min before the viewport renders.

### Browser-based viewer (omniverse_web_viewer)

The [`omniverse_web_viewer`](https://github.com/ycpss91255-lab/omniverse_web_viewer) repo provides a browser-based client as a sidecar container. The post-run hook pulls the pinned image `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0` if it is missing locally.

For first-time setup, copy the host sample. Its loopback address supports a browser on the same host. For remote access, set `network.public_ip` to an address the client can reach.

```bash
cp config/host.yaml.example config/host.yaml

# Bring up the idle stream container + host.yaml + web-viewer.
# The post-run hook (base #440) copies host.yaml in and starts the viewer.
just docker run -t stream -d

# Launch Isaac Sim into the container -- an explicit step (run = infra,
# exec = workload). Either a driver script:
just docker exec -t stream /isaac-sim/python.sh <driver.py>
# ...or, for a no-driver quick stream, the livestream wrapper:
#   just docker exec -t stream /usr/local/bin/runheadless-host-config.sh

# Watch Isaac Sim load: Kit's session log on the host (docker logs only
# shows the container's idle main process)
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"

# Open Chrome -> http://<host-ip>:5173
# Boots straight into the live stream (stream-only auto-launch; no UI Option screen)

# Stop everything (the post-stop hook removes the web-viewer)
just docker stop
```

`config/host.yaml` is a gitignored, per-host file mounted in both containers. The web-viewer entrypoint uses `network.public_ip` for `SIGNALING_SERVER`. On the Isaac side, `runheadless-host-config.sh` passes the address to Kit as `--/exts/omni.kit.livestream.app/primaryStream/publicIp`. The Python `IsaacDriver` also sets this argument when `ISAAC_LIVESTREAM` is `1` or `2`. For the driver, `PUBLIC_IP` overrides the file value, and an explicit endpoint in `ISAAC_KIT_EXTRA_ARGS` takes precedence over both.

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

Omit `ui` or set it to `scene` to stream only the scene. The stream wrapper (`runheadless-host-config.sh`) launches Kit directly and passes `--/app/window/hideUi=true` for `scene` or `--/app/window/hideUi=false` for `ui`. The Python `SimulationApp` driver sets the `hide_ui` config key to `True` for `scene` or `False` for `ui`. [NVIDIA SimulationApp configuration](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/py/source/extensions/isaacsim.simulation_app/docs/index.html#isaacsim.simulation_app.SimulationApp.DEFAULT_LAUNCHER_CONFIG)

To use Newton, set the top-level `physics_engine` key in `config/host.yaml` before starting the stream container (the stream ignores this key under `livestream:`).

```yaml
physics_engine: newton
```

Omit the key or set it to `physx` to use PhysX. Selecting `newton` also enables the `isaacsim.physics.newton` Kit extension.
Headless containers and scripts run directly skip the stream post-run hook, so set the `ISAAC_PHYSICS_ENGINE` environment variable to `physx` or `newton` in those environments.

Run the [dual-engine GPU test](doc/test/TEST.md#same-usd-on-physx-and-newton-420) to check joint motion over ten simulated seconds on the same NVIDIA Cartpole USD. Each engine prints its measurements as a `[REFERENCE_PHYSICS]` JSON record.

To use a different viewer version, set `OWV_IMAGE=ghcr.io/ycpss91255-lab/omniverse_web_viewer:<tag>` in the environment or the `.env` overlay when running `just docker run -t stream -d`.

Requirements: Chrome or Chromium (Firefox incompatible). One interactive client per running Isaac Sim.

Notes:

- The streaming kit app simultaneously listens on `8011` (NVCF signaling, FastAPI/uvicorn), `49100` (self-host WebRTC), and `8211` (kit API / streaming viewer). The WebRTC Streaming Client picks the right one — leave the port off.
- **Only one client can connect at a time** (NVIDIA limitation). A second connection attempt is rejected.
- `[network]` sets `mode = "host"` in `setup.toml`, so the container's listen port = host's listen port. Make sure the host firewall allows `8011/tcp` and `49100/tcp` (e.g. `sudo ufw allow 8011/tcp && sudo ufw allow 49100/tcp`).
- In `setup.toml`, `[deploy]` sets `gpu_capabilities = "all"`, which includes `video` — without it, nvidia-container-runtime does not mount NVENC libs (`libnvidia-encode.so`, `libnvcuvid.so`), so the server connects but cannot encode frames → black screen.
- Verify the listeners from the server: `ss -tln | grep -E ':8011|:49100'` should show both `LISTEN ... :8011` and `LISTEN ... :49100`.

## Driver configuration

The base `IsaacDriver` enables only `isaacsim.core.nodes` at boot. To use ROS 2 with this driver, set `ISAAC_IO_PLUGIN` to the external plugin’s `module:function` and pass any Kit extensions it requires through `ISAAC_KIT_EXTRA_ARGS`. Define sensors in sim_asset TOML. asset_converter writes them into the robot or object USD that the scene loads.

When a driver builds a scene from YAML with `build_scene`, use `variant` under `robot` or an `objects` entry to map USD variant set names to selections. For the Robotiq 2F-85 gripper, `variant: {Physics: Physx_Loop}` selects `Physx_Loop` when the asset is referenced. If the asset does not define the set or selection, `build_scene` raises `ValueError` with the prim path, YAML key and available choices.

### Extra Kit arguments (`ISAAC_KIT_EXTRA_ARGS`)

`IsaacDriver.run` reads `ISAAC_KIT_EXTRA_ARGS`, splits it on whitespace, and appends the tokens to the Kit arguments it boots with (after the built-in boot arguments). Unset, empty or whitespace-only leaves behaviour unchanged. Only `IsaacDriver` reads this variable; the scripts under `src/script/` do not support it.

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

`IsaacDriver.run` reads `ISAAC_IO_PLUGIN` (`module:function`). After the stage is built and before the timeline plays, it imports the module and calls `function(stage, robot_prim, config)` once. `config` is an opaque dict (currently `usd_path` and `robot_prim`, the stage's default prim path). Unset or empty calls nothing and imports no ROS module. A malformed value, a module that cannot be imported, or a missing function each fail at startup with an error naming the cause. Only `IsaacDriver.run` supports it; the scripts under `src/script/` do not.

```bash
export ISAAC_IO_PLUGIN='my_pkg.io:setup_io'
/isaac-sim/python.sh my_driver.py
# or, on one line:
ISAAC_IO_PLUGIN='my_pkg.io:setup_io' /isaac-sim/python.sh my_driver.py
```

The base no longer ships the ROS 2 app templates. See the [original Python and C++ packages and downstream discussion](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18).

### Python output API (isaac#365)

`isaac_devkit.output.setup_output` always delivers simulation data through Python callbacks without ROS. It does not read an environment variable to select the output path. Kinds: `rgb` (uint8 `(H, W, 3)`), `depth` (float32 `(H, W)`), `joint_state` (`names` / `positions` / `velocities` / `efforts`), `imu` (`lin_acc` / `ang_vel` / `orientation`, order `w, x, y, z`), `lidar_3d` (C-contiguous float32 `(N, 3)` XYZ points in meters), and `lidar_2d` (paired float32 `(N,)` vectors of `ranges` in meters and increasing `angles` in radians on a fixed grid from the USD lidar profile; unfilled ranges are `-1`, and each bin keeps the last GMO return). The GPU to CPU copy happens only for kinds that have a registered consumer. The `isaac_ros_io` plugin provides ROS output through `ISAAC_IO_PLUGIN` (ADR-0025 has been superseded).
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

All Isaac Sim runtime state persists under `${WS_PATH}/isaac-sim/` on the host. `WS_PATH` resolves to the repo root, so this is `isaac-sim/` in your checkout. It is gitignored and kept out of the docker build context by `.dockerignore`:

| Host | Container | Purpose |
|------|-----------|---------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data (`user.config.json`, pipapi envs) |
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `/home/${USER_NAME}/.cache/ov` | Omniverse cache (shader build, mostly) |
| `isaac-sim/ov/data` | `/home/${USER_NAME}/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `/home/${USER_NAME}/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `/home/${USER_NAME}/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `/home/${USER_NAME}/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `/home/${USER_NAME}/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `/home/${USER_NAME}/Documents` | User Documents (USD scenes etc.) |

Self-hosted GPU CI mounts a separate copy of the Kit and CUDA compute caches for each run. The runner stores the seed under `${ISAAC_CI_CACHE_ROOT:-$HOME/isaac-ci-cache}/<key>/seed`. The key combines the Dockerfile `BASE_IMAGE` tag (overridable with `ISAAC_CI_CACHE_KEY`) and the NVIDIA driver version (`nodriver` if unavailable).

A warm job copies the seed into `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>` beside it. A successful job replaces the seed under a lock. Failed and cancelled jobs discard their copy. Release tags, the manual **final_acceptance** input, and `ISAAC_CI_COLD_CACHE=1` start with empty caches and discard them on exit. The runner cleans up abandoned runs older than a day and retains the two most recent keys.

A push of an RC tag (`vX.Y.Z-rcN`) or a patch tag (`vX.Y.Z`, Z > 0) selects all CI groups and sends `ISAAC_CI_COLD_CACHE=1` to the GPU jobs. Release requires every job in `gate` to succeed, including `stream-visual-e2e`. A missing or skipped result blocks publication.

Pre-2026-05-21 layout (`cache/{kit,ov,pip,glcache,computecache}`, flat `logs/`, flat `data/`) is auto-migrated to the new namespaced paths by `./script/init_isaac_dirs.sh` on first run after upgrade (issue #21 fix-A). Pre-existing shader / pip / compute caches are preserved through the move.

Kit creates `isaac-sim/documents/Kit/shared/screenshots` with mode 000 when the directory does not exist yet. `init_isaac_dirs.sh` pre-creates it as 0755 and repairs a mode-000 one.

The containers report no health status (`HEALTHCHECK NONE`). The NGC base image's check greps a Kit log for `App is loaded`, but these containers idle with no Kit by design, so it marked every one of them `unhealthy`.

First headless launch spends 1–3 min compiling shaders; subsequent launches start in `< 30s` thanks to the persisted caches.

## Container user

The container runs as a host-UID-aligned non-root user (`USER_NAME` from `.env`, UID 1000 by default). The user is added, by numeric gid, to the group of the base image's official account (probed from its `USER`, not hard-coded) so it can read `/isaac-sim/*` (mode `0750`). The MJCF importer and its UI grant this group write access to their `data` directories and the importer’s `data/mjcf` directory so the UI can export beside the source XML. Files written through `/home/${USER_NAME}/work` (mounted to `${WS_PATH}` on the host) keep their host owner — no `chown` dance.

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

`ACCEPT_EULA=Y` and `PRIVACY_CONSENT=Y` are injected via `setup.toml [environment]`. Note: Isaac Sim 6.x reads privacy consent from `OMNI_ENV_PRIVACY_CONSENT` (the name adopted in 5.1, different from pre-5.1 versions); the `PRIVACY_CONSENT=Y` we currently set is harmless but has no effect — set explicitly if you want telemetry opt-in.

## Smoke Tests

Run `./script/test --changed` for local lint and the affected hosted pytest groups (docs always runs), or `./script/test --all` for the full hosted suite. The changed check compares the working tree, including new non-ignored paths, with the merge base of `HEAD` and `origin/main`. Set `ISAAC_TEST_BASE` to use a different base. Docker is required.

Enable the pre-push hook once per clone with `git config --local core.hooksPath .githooks`. It checks each outgoing branch commit in a temporary worktree. Existing branches use the remote tip as the base, new branches use `<remote>/main`, and `ISAAC_TEST_BASE` overrides either. A lint or test failure stops the push.

See [doc/test/TEST.md](doc/test/TEST.md).

For a manual CI run, set `groups` to a comma-separated list such as `gui,stream`. CI includes the `docs` group automatically.

Every test belongs to exactly one scope group (`core`, `gui`, `stream`, `headless`, `docs`): a pytest module sets `pytestmark = pytest.mark.<group>` (run one group with `pytest -m <group>`), a bats spec carries `# bats file_tags=<group>`. A test with no group fails collection. `test/pytest-baseline.txt` keeps one floor per group. See the group table in TEST.md.

To run one Bats group in the test image, use `bats --filter-tags core /smoke_test/`. Replace `core` with the group you want to run.

The GUI runtime test uses Xvfb with GLX in Docker to trigger the Cube menu action and verify the new USD prim. See the [local test commands](doc/test/TEST.md#gui-runtime-428).

For GUI changes, attach a screenshot or recording showing the loaded scene and include the command, GPU model and driver version. See the [contributor guide](CONTRIBUTING.md).

The `stream-smoke` GPU job connects a client and checks that the stream stays alive. The `stream-visual-e2e` GPU job checks that Chromium receives advancing frames showing the red test cube.

The `core-gpu-pythontests-asset` job runs the official Isaac Sim `asset` and `deprecated` Python test buckets in sequence. Both JUnit reports are included in the `official-tests-pythontests-asset` artifact.

The default wall-clock limits per Python bucket are `asset` 900s, `deprecated` 300s, `core` 2700s, and `sensors` 4500s. Each job’s bucket limits plus 600 seconds for build and cleanup must fit within its step limit (30 minutes for asset and deprecated together, 80 for core, and 90 for sensors). Set `BUCKET_TIMEOUT_SECONDS` to apply the same limit in seconds to every bucket. On timeout, the job removes that bucket's container, records the failure, and continues with the remaining buckets.

The scoped `core-official-nativepython` job runs NVIDIA’s standalone Python test bucket and the livestream and hello_world examples. Case output appears in the CI log as the case runs. Each bucket case has a 1500-second timeout by default. The run step has a 55-minute limit within the 60-minute job. See [TEST.md](doc/test/TEST.md#official-isaac-sim-standalone-tests-437) for local execution and artifacts.

Workflow and job names follow [doc/workflow-naming.md](doc/workflow-naming.md); `script/ci/lint_workflow_names.py` checks them.

## Python testing toolkit (devel-test stage)

The `devel-test` stage ships `pytest`, `pyyaml`, and `pytest-cov` installed into Isaac Sim's bundled Python (`/isaac-sim/python.sh`), so consumer repos can run Python unit / integration tests inside the container. The runtime `devel` stage stays lean — the testing dependencies are only paid for in `devel-test`.

Usage:

```bash
just docker build -t test                                                 # build the devel-test stage (compose service `test`)
just docker run -t test -- /isaac-sim/python.sh -m pytest test/unit/
just docker run -t test -- /isaac-sim/python.sh -m pytest --cov=<pkg> test/
```

From the repository root on the host, run `./test/assert_pytest_baseline.sh` to measure `isaac_devkit` coverage in Docker using the exclusions in `framework/pyproject.toml`.

Export `FORBIDDEN_NAMES` as a comma-separated list before running the hosted core tests to scan tracked files. If the variable is unset, the scanner reports `SKIPPED` and the tests continue.

System `python3` cannot install these packages (PEP 668 blocks `pip` on the Isaac base image) — always invoke `/isaac-sim/python.sh -m pytest ...` instead of `pytest ...`.

GPU integration tests (Isaac Sim must boot, e.g. headless camera prim smoke test, #127) run through the `test` compose service, which gets an NVIDIA GPU reservation from the `["stage:devel-test"]` override in `setup.toml` (`"deploy.gpu_mode" = "force"`, base #493):

```bash
just docker run -t test -- /isaac-sim/python.sh -m pytest \
    test/integration/pytest/test_camera_headless.py
```

The scoped `core-gpu-pythontests-core` and `core-gpu-pythontests-sensors` CI jobs run the official Isaac Sim `core` and `sensors` Python buckets in parallel. See the [test guide](doc/test/TEST.md#official-isaac-sim-python-buckets-438-440) for scheduling, artifacts, and known exceptions.

Run pytest against `test/integration/` to include both the GPU integration tests and the [no-ROS checks](test/integration/no_ros/README.md).

`./test/assert_pytest_baseline.sh --gpu` checks the GPU JUnit report independently. The run must meet `GPU_INTEGRATION_BASELINE`, pass at least one test and report zero failures and errors.

The headless camera test checks the stdout markers `[BOOT OK]`, `[CAMERA PRIM]` and `[EXIT CLEAN]`. The driver closes Kit with exit code 0 on success. On a lifecycle exception, it prints the traceback and flushes output before closing with exit code 1. See [doc/test/TEST.md](doc/test/TEST.md).

## Promoting a release candidate

For a major or minor release (`vX.Y.0`), CI compares its Git tree with the highest-numbered `vX.Y.0-rcN`. Publication requires identical trees and a successful latest `main.yaml` push run for that RC tag and commit. The formal tag skips the test suite and image build. To run the same check locally, fetch all tags, authenticate `gh` with Actions read access, and run `script/ci/check_release_tree.sh v1.2.0` with the version to promote.

For the checks that validate an RC before promotion, see the [RC and patch release checks](doc/test/TEST.md#rc-and-patch-release-checks-673).

Maintainers can find the version bot’s required permissions and the GPU workflow pin update procedure in the [contributor guide](CONTRIBUTING.md#維護-ci).
