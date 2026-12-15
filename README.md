# isaac

[![CI](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml/badge.svg)](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml)

![Language](https://img.shields.io/badge/Language-Python%20%7C%20Bash-blue?style=flat-square)
![Testing](https://img.shields.io/badge/Testing-pytest%20%7C%20Bats-orange?style=flat-square)
![ShellCheck](https://img.shields.io/badge/ShellCheck-Compliant-brightgreen?style=flat-square)
![Coverage](doc/badge/coverage.svg)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue?style=flat-square)](LICENSE)

**[English](README.md)** | **[繁體中文](doc/README.zh-TW.md)** | **[简体中文](doc/README.zh-CN.md)** | **[日本語](doc/README.ja.md)**

Run a USD scene in NVIDIA Isaac Sim and read its joint and sensor data through Python.

Using this repository constitutes acceptance of the [NVIDIA Isaac Sim EULA](https://www.nvidia.com/en-us/agreements/enterprise-software/isaac-sim-additional-software-and-materials-license/). The following defaults apply in `setup.toml`.
- `ACCEPT_EULA=Y` accepts the NVIDIA Isaac Sim EULA on your behalf.
- `PRIVACY_CONSENT` is unset, so NVIDIA telemetry is declined. To opt in, see the [operations guide](doc/operations.md).

## Table of contents

- [Quick start (headless)](#quick-start-headless)
- [Desktop GUI](#desktop-gui)
- [WebRTC streaming](#webrtc-streaming)
- [Example: official NVIDIA robot](#example-official-nvidia-robot)
- [Import a model and read its outputs](#import-a-model-and-read-its-outputs)
- [Configuration](#configuration)
- [ROS 2](#ros-2)
- [Development and tests](#development-and-tests)
- [Differences from the NVIDIA container](#differences-from-the-nvidia-container)
- [Related repositories](#related-repositories)

## Quick start (headless)

**Prerequisites**

Use a Linux x86_64 host that meets the Minimum Spec column of NVIDIA’s Isaac Sim 6.2.0 requirements: Ubuntu 22.04 or 24.04, Intel Core i7 (7th generation) or AMD Ryzen 5, 4 cores, 32 GB RAM, 50 GB SSD, GeForce RTX 4080 with 16 GB VRAM, and Linux driver 595.58.03. Install Docker Engine, Compose v2 and NVIDIA Container Toolkit. The just installer below needs `curl` or `wget`, and the host commands (`just run scene`, `just run stream`, `just stream check`) require Python 3.10 or newer (`python3`). Ubuntu includes `python3` by default but not always `curl`; if only `wget` is present, use the `wget` command below. Your account needs Docker access and must be able to pull from NGC and GHCR. [NVIDIA requirements](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)

Clone [isaac](https://github.com/ycpss91255-lab/isaac) outside directories ending in `_ws` so the checkout mounts at `~/work`.

```bash
git clone https://github.com/ycpss91255-lab/isaac.git
cd isaac
```

Run all remaining commands from the checkout root. Install the project’s pinned just version.

```bash
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

If the host has no `curl` but has `wget`, run this equivalent command instead. It installs the same pinned version.

```bash
wget --https-only --secure-protocol=TLSv1_2 -qO- https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

Run `export PATH="$HOME/.local/bin:$PATH"` in the same shell so it finds the installed `just`. Add the line to your shell startup file for new shells.

The installer checks only whether `~/.local/bin/just` exists, so a just elsewhere on `PATH` does not trigger an error. If that file exists, the installer exits 1 with `already exists`, whatever its version. Compare `just --version` with the output of `./.base/dist/script/base/just-version.sh`. When they differ, add `--force` after `bash -s --` to replace the file. Non-interactive shells need `~/.local/bin` in `PATH` as well.

Configure this checkout once for all launch modes.

```bash
just setup slug
just docker setup apply
```

The first build pulls the base image `nvcr.io/nvidia/isaac-sim:6.2.0.1` from NGC. It is about 10.7 GB to download and 31.9 GB on disk. On a host with no image cache and no `docker login`, the pull needed no NGC credentials and the first build took 12 minutes (729 s) in one measurement. Time depends on your network.

Play the USD bundled with Isaac Sim.

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

Before playback, the driver sets `timeCodesPerSecond` in the session layer to the physics step rate if the root layer omits it. If the root layer specifies a value, the driver preserves it and warns only when it differs from the physics step rate.

After the USD opens and playback starts, look for the `[isaac_driver] scene` line in the terminal. It shows the USD path, the `defaultPrim` path (`<none>` if unset), the number of prims and articulation roots in the running stage, and the timeline state (`playing=True` during playback).

Press Ctrl+C to stop playback. `just run scene` then exits with code 130 and just prints `recipe scene failed`. This is expected and does not indicate a failure. Terminating the foreground `just run scene` command also shuts down that scene and leaves the headless container ready for the next run.

Before switching modes, stop this checkout’s containers from the host.

```bash
just docker stop
```

## Desktop GUI

From a local desktop with an X11 `DISPLAY` set (XWayland counts), start the GUI container and open the Isaac Sim window. The GUI CI exercises X11 only. Setup also detects `WAYLAND_DISPLAY` when it computes `GUI`, but a Wayland-only session is not verified. When neither is set, setup computes `GUI=false`, but the gui stage is forced on (`gui.mode = "force"` in `setup.toml`). The container still starts, but `isaac-sim.sh` fails with `GLFW initialization failed` and no window opens.

```bash
just docker build -t gui
just docker run -t gui -d
just docker exec -t gui /isaac-sim/isaac-sim.sh
```

## WebRTC streaming

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just run stream
```

Open the `Viewer:` URL printed by `just run stream` in Chrome or Chromium. By default it uses the host’s default-route IPv4 address and TCP port 5173. The browser client comes from [omniverse_web_viewer](https://github.com/ycpss91255-lab/omniverse_web_viewer). Stream commands on the host require `iproute2` and Python 3.10 or newer.

## Example: official NVIDIA robot

NVIDIA’s public Nova Carter robot loads from S3 at runtime, so the host needs network access to S3. The asset stays outside this repository and NVIDIA licenses it separately. We plan to replace it with our own model.

Complete `just setup slug` and `just docker setup apply` first. If you just ran WebRTC streaming or the desktop GUI, run `just docker stop` before starting the headless container. To end playback before the final command, press Ctrl+C as described in [Quick start](#quick-start-headless).

`joint_state` requires the default PhysX engine. If you select Newton with `engine = "newton"` in `config/config.local.toml`, the sensor currently finds no joints and the driver keeps printing `waiting for sample`. See [isaac#902](https://github.com/ycpss91255-lab/isaac/issues/902).

```bash
just docker build -t headless
just docker run -t headless -d
just run scene https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
just docker stop
```

On each launch, the client prints many `[carb.omniclient.plugin] OmniHub ... Hub failed to launch` warnings. These are expected and the robot still loads. The first Isaac app launch took about 22 seconds. With the cache populated, the full capture took about 43 seconds. Both times were measured on the client and vary with the network.

Once playback starts, the driver reports the scene and its outputs.

```text
[isaac_driver] scene usd=https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd defaultPrim=/nova_carter prims=1381 articulations=1 playing=True
```

- `joint_state` — The sample from `/nova_carter/chassis_link` has shape `[7]`. The seven joints, in order, are `joint_caster_base`, `joint_wheel_left`, `joint_wheel_right`, `joint_swing_left`, `joint_swing_right`, `joint_caster_left`, `joint_caster_right`.
- `rgb` — There are 12 cameras. For example, `front_owl` reports shape `[480, 640, 3]`. During the first few seconds, the driver prints `waiting for sample`. The robot is stationary, so the view changes little. The `--ground` floor has no material, which makes the RGB images look mostly white.
- `depth` — `{"kind": "depth", "status": "無此輸出"}` is expected because Nova Carter has no depth camera.
- `imu` — There are 5 IMUs. On `chassis_imu`, `lin_acc` was approximately `[0.0155, 0, 9.8066]` and `ang_vel` was zero.
- `lidar_3d` — `XT_32` produced a point cloud with shape `[15676, 3]`. The first sample can have shape `[0, 3]`, or the driver may still be waiting for a sample.
- `lidar_2d` — `front_RPLidar` reported shape `[3200]`, count 463, min 0.40 m and max 3.80 m. `rear_RPLidar` reported count 0 because there were no objects behind the robot.

## Import a model and read its outputs

Stop the current session. During first-time setup, `just setup slug` created `setup.local.toml` in the checkout root, so there is no need to copy the sample file.

Open `setup.local.toml` and append every `[[volumes]]` entry from `setup.isaac_sample.toml`, keeping the existing image and project settings. Do not overwrite the whole `setup.local.toml` with the sample file. Doing so would discard the image and project names written by `just setup slug`.

Base replaces the entire volume list when the local file defines `[[volumes]]`. Keep all repository mounts. If any are missing, `just docker run` prints `[run] WARNING: setup.local.toml is missing these mounts from setup.toml:` followed by the missing mounts.

Edit one line in `setup.local.toml`. On the model mount’s `source = "/path/to/models"` line, replace the quoted value with the absolute host path (no spaces) of the directory containing the USD and its `Payload/` directories. Mount this common parent once so relative references resolve. Keep the mount read-only. In `config/config.local.toml`, set `models.search_path` to the absolute directories inside the container, in search order. The sample mount is `/home/<user>/models`.

Replace `my robot.usd` below with the model’s path relative to the mounted directory. If the host path changes later, edit the same source line, run `just docker setup apply`, and restart the session.

```bash
just docker setup apply
just docker build -t headless
just docker run -t headless -d
just run scene "/home/$USER/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

`--ground` adds a floor and three boxes in front of the robot so depth cameras and lidar have surfaces to detect. `joint_state` is currently unavailable under Newton. Each active source prints a JSON summary once per second. Compare `names` and `positions` across joint samples, or inspect the shape and range of sensor data. `無此輸出` means the USD has no source of the requested kind.

When loading a model, `just run scene` warns for each prim whose `Physics` variant set has no selection. The warning lists the variants available on that prim. Select the variant you need in the USD before reloading the scene.

To suppress `Hub failed to launch` warnings, disable the optional OmniHub cache with `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"` before applying the mount.

## Configuration

### Start with the defaults

Start Isaac without creating a configuration file. Isaac and the viewer use the defaults in `config/config.toml`. Leave this tracked file unchanged. To change a setting, create `config/config.local.toml`. Git and Docker ignore override files matching `config/*.local.toml` or `config/config.*.toml`.

The physics, model and Kit settings apply to gui, headless and stream.

| Key | Default | Accepted values | Description |
| --- | --- | --- | --- |
| `physics.engine` | `"physx"` | `physx` or `newton` | Select the physics engine at launch. |

| Key | Default | Accepted values | Description |
| --- | --- | --- | --- |
| `models.search_path` | `["models"]` | List of non-empty strings | Scene YAML searches these directories in order. Relative paths start at the checkout root. Absolute paths refer to directories inside the container. A missing directory is an error. |

Example `config/config.local.toml` with one override per section.

```toml
[physics]
engine = "newton"

[models]
search_path = ["models"]

[stream]
serve_port = 5174

[io]
plugin = ""

[kit]
extra_args = ["--/app/name=Robot Lab"]
```

After you mount a model directory, list its absolute container path first, for example `search_path = ["/home/<user>/models", "models"]`. A listed directory must exist, or startup fails with an error.

### Change a port or IP address

Use the `[stream]` settings for the stream stage.

| Key | Default | Accepted values | Description |
| --- | --- | --- | --- |
| `stream.public_ip` | `"auto"` | Lowercase `auto`, IPv4 address or hostname | Address for Kit and the viewer. At startup, `auto` selects the IPv4 address of the default-route interface. |
| `stream.serve_port` | `5173` | Integer from 1 to 65535 | Browser viewer HTTP port (TCP). |
| `stream.signal_port` | `49100` | Integer from 1 to 65535 | WebRTC signaling port (TCP). |
| `stream.media_port` | `47998` | Integer from 1 to 65535 | WebRTC media port (UDP). |
| `stream.ui` | `"ui"` | `ui` or `scene` | Show the full interface with `ui` or just the scene with `scene`. |
| `stream.startup_timeout_s` | `60` | Positive integer | Seconds to wait for the viewer to start listening. |

If a port is busy, startup stops and reports the holder (`unknown` if unidentified) and the key to change. Run `just stream check` to list the LAN IP, settings, port holders and suggested free ports. The command writes nothing. Copy the suggested port into `config/config.local.toml` under the reported key, then retry. For example, if it suggests 5174 for the viewer HTTP port, set `serve_port = 5174` under `[stream]` (see the example in the first subsection). If a port is held, `just stream check` still prints the suggested free ports and exits with code 1. It also exits with code 1 when `public_ip = "auto"` and no default route exists. It exits with code 0 when every port is free and the address resolves.

If another checkout holds the port, run `just docker stop` in that checkout to free it.

If `config/host.yaml` exists, the loader exits with a migration error. Move its settings to `config/config.local.toml`. Put the network and livestream keys under `[stream]`.

- Move the top-level `physics_engine` key to the `[physics]` section as `engine`. The default remains `physx`. To use Newton, set `engine = "newton"`.
- Move `network.public_ip` to `stream.public_ip`.
- Map `livestream.ports.serve`, `livestream.ports.signal` and `livestream.ports.media` to `serve_port`, `signal_port` and `media_port`, respectively.
- Move `livestream.ui` to `ui`. Omit `livestream.ports.api`, which was dropped.
- Set the new `startup_timeout_s` key to change the viewer timeout.

Move the old file aside after migration.

### Switch between configuration files

For one launch, use `just run stream --config lab.toml` or `just run scene robot.usd --config lab.toml`. The loader uses this order to select the override file.

1. The file passed with `--config <file>`.
2. `ISAAC_CONFIG` in the shell, then in `[environment]` in `setup.local.toml`, then in `setup.toml`. To select a file in either setup file, add `env_12 = "ISAAC_CONFIG=lab.toml"` under `[environment]`.
3. `config/config.local.toml`, if present.

A selected file replaces `config/config.local.toml`. Include only the keys you want to change. An empty or comments-only override keeps all the defaults and still appears in the startup `[config] read:` line. Relative paths start at the checkout root. Startup stops with an error if the selected file is missing or invalid.

### Use the ROS 2 plugin (isaac_ros_io)

| Key | Default | Accepted values | Description |
| --- | --- | --- | --- |
| `io.plugin` | `""` | Empty string or `module:function` | `IsaacDriver.run` calls this hook before playback, so it applies to `just run scene` (including `--driver` scripts). `just run stream` and the gui container never call it. An empty string disables it. |

Set `plugin` under `[io]` in your override file. For `/clock`, joint states, commands and sensor topics, see the pre-release ROS 2 Humble plugin. Its README tracks integration and dependencies. [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)

### Pass advanced Kit arguments

| Key | Default | Accepted values | Description |
| --- | --- | --- | --- |
| `kit.extra_args` | `[]` | List of strings | Advanced. Pass one argument per string. Kit preserves spaces within each string. |

To pass an application name containing a space, set `extra_args = ["--/app/name=Robot Lab"]` under `[kit]`.

## ROS 2

For `/clock`, joint states, commands and sensor topics, see [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io). The ROS 2 Humble plugin is in pre-release. Its README tracks integration and dependencies.

The hook runs only on `just run scene`. `just run stream` and the gui container do not call it, so this setting publishes no ROS topics there. This repository’s image does not bundle the plugin, so the `isaac_ros_io` package must be importable inside the container. Isaac Sim must also enable the ROS 2 bridge at boot. Set the following in `config/config.local.toml` or in the file selected by `--config` or `ISAAC_CONFIG`.

```toml
[io]
plugin = "isaac_ros_io:attach"

[kit]
extra_args = ["--enable", "isaacsim.ros2.bridge", "--enable", "omni.graph"]
```

## Development and tests

Configure the checkout and open a development shell with the default image.

```bash
just setup slug
just docker setup apply
just docker build
just docker run -d
just docker exec bash
```

Leave the shell with Ctrl+D. For a one-shot shell check, run `just docker exec bash -lc true`. Stop the development container with `just docker stop`.

`just test` without arguments runs the full hosted pytest suite, which takes about 2 minutes (118 to 131 seconds measured on CPU-only hosts, including the container `pip install` step; pytest itself is about 83 seconds). From the host, run the hosted pytest suite in Docker. At release time, regenerate the badge with `just test coverage-badge v1.0.0` using the version being measured.

```bash
just test hosted
```

The `docs-base-commands` CPU job checks the vendored base commands in a temporary Isaac clone, including setup edits, TUI cancellation and template creation.

GPU CI selects free ports, launches `just run stream --config` with a temporary override, checks HTTP 200 and a non-black video frame at the printed URL, and verifies cleanup with `just docker stop`.

[Test suites and GPU checks](doc/test/TEST.md) · [User commands and CI coverage](doc/test/COMMANDS.md) · [Operations and driver reference](doc/operations.md)

## Differences from the NVIDIA container

| Change | Reason and source |
| --- | --- |
| Pinned image | `nvcr.io/nvidia/isaac-sim:6.2.0.1` fixes the Kit and sensor versions for repeatable runs. Matching the host UID/GID keeps bind-mounted files writable. [Dockerfile](Dockerfile) |
| Launch commands | NVIDIA documents direct container launches. The `just` recipes select the stage and reuse the checkout’s Compose settings. [NVIDIA installation](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html) · [Recipes](script/docker/justfile.docker) |
| Checkout isolation | `just setup slug` sets the image and Compose project names to `isaac-<first 12 hex digits of the checkout path’s SHA-256>` so stopping one clone leaves another running. If the guard detects a shared name, it suggests `just setup slug`. `./script/checkout_identity.sh isolate` is an alias for that command. Check the names with `./script/checkout_identity.sh show` or find the built image with `docker images`. [Slug recipe](script/local/setup/justfile.setup) · [ADR-0019](doc/adr/0019-remove-same-repo-multi-instance.md) |
| Test scene | `--ground` adds collision geometry at runtime so a robot-only USD can produce depth and lidar returns. [Scene change](https://github.com/ycpss91255-lab/isaac/pull/747) |
| Python output API | `setup_output` delivers joint and sensor samples to callbacks so downstream code can consume them without ROS. [Base contract](doc/adr/0017-isaac-base-repo-convergence-contract.md) · [ADR-0023](doc/adr/0023-python-sole-external-interface.md) |
| Camera tests | CI waits for data readiness and releases cameras before closing the stage to avoid intermittent upstream test failures. [#732](https://github.com/ycpss91255-lab/isaac/issues/732) |
| Camera and lidar timestamps | The readers estimate each sample’s simulation time because 6.2 does not expose it. [#679](https://github.com/ycpss91255-lab/isaac/issues/679) |
| 2D lidar | The reader bins returns onto a fixed angular grid because 6.2 lacks a supported replacement for the deprecated flat scan. [#680](https://github.com/ycpss91255-lab/isaac/issues/680) |

## Related repositories

| Repository | Role |
| --- | --- |
| [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io) | ROS 2 I/O plugin |
