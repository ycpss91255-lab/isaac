# isaac

**[English](README.md)** | **[繁體中文](doc/README.zh-TW.md)** | **[简体中文](doc/README.zh-CN.md)** | **[日本語](doc/README.ja.md)**

A reusable base repository for NVIDIA Isaac Sim 6.2.0. The Docker development environment is built on [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base).

Downstream projects pin this repository as a Git submodule and import the shared Python framework from [framework/isaac_devkit/](framework/isaac_devkit/). Import the driver with `from isaac_devkit.driver import IsaacDriver`. [src/](src/README.md) contains driver scripts outside the downstream framework contract.

Scene assembly uses Isaac Sim Core Experimental. Downstream ROS applications connect through the driver plugin. [ROS I/O](https://github.com/ycpss91255-lab/isaac_ros_io)

See the [base contract](src/doc/adr/0017-isaac-base-repo-convergence-contract.md) for the driver, USD input and Python I/O interfaces. The [decision records](src/doc/adr/) link historical designs to their current implementations and maintainers.

## Prerequisites

- NVIDIA Linux x86_64 driver `595.58.03` (version tested by NVIDIA for Isaac Sim 6.2.0). [Official requirements](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080` (or equivalent), VRAM `>= 16 GB`
- ~50 GB free disk. A runtime image is about 21 GB, including the 20.7 GB NGC base. Stages share layers. Allow extra space for BuildKit and 5–10 GB for caches after the first launch.

Install Git, curl, Docker Engine with the Compose v2 CLI or later, and NVIDIA Container Toolkit. Your user needs access to Docker and the NGC and GHCR registries.

## Differences from the official NVIDIA image

NVIDIA supplies `nvcr.io/nvidia/isaac-sim:6.2.0.1`. This repo matches the host UID/GID, provides writable Kit caches, mounts the driver framework, and adds `gui`, `headless` and `stream` launch modes.

## First launch

Use a standalone clone outside any directory ending in `_ws`. This makes the checkout the workspace mounted at `~/work` and puts the scene launcher on the container’s Python path.

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

If `just --version` differs from the checkout’s pin, install the pinned version on the host:

```bash
pin="$(./.base/dist/script/base/just-version.sh)"
mkdir -p "$HOME/.local/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$pin"
export PATH="$HOME/.local/bin:$PATH"
just --version
docker compose version
nvidia-smi
```

Give this checkout its own image and Compose project. Run these commands from the clone. The first run creates host-owned caches and sets `ACCEPT_EULA=Y`; proceed if you accept the NVIDIA Isaac Sim EULA. For multiple checkouts, see [multi_run](https://github.com/ycpss91255-lab/multi_run).

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

Choose one of the following modes. Run the commands on the host from the same checkout.

### Development shell

```bash
just docker build
just docker run -d
just docker exec bash
```

At the container prompt, `pwd` shows the mounted workspace. Type `exit` to return to the host.

### Headless simulation

```bash
just docker build -t headless
just docker run -t headless -d
just docker exec -t headless /isaac-sim/python.sh -c 'from isaacsim import SimulationApp; app = SimulationApp({"headless": True}); app.update(); print("KIT_OK", flush=True); app.close()'
```

The Python command starts Kit inside the container, advances it once, prints `KIT_OK` and exits. To play the `cube_cylinder.usda` included in the image, run the following command. Press Ctrl+C to stop playback.

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

Run `just --list --list-submodules` from the repository root to see the arguments and description for `run scene`.

## Connecting to the WebRTC livestream

<a id="stream-viewer"></a>

### Browser viewer and standalone drivers

For a local viewer, use the defaults. For LAN access, copy `config/host.yaml.example` to `config/host.yaml` and set `network.public_ip` to the server address reachable from the client. When using this file, set `ISAAC_STREAM_CONTAINER` to the Compose container name so the run hook can copy the configuration.

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

The stream stage starts idle. Its post-run hook starts the browser viewer using `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0`. Run one Kit workload at a time. For a visible check, start the bundled scene, open the browser viewer and look for a red cube on a gray floor. The first shader compilation can take several minutes.

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

Open Chrome or Chromium while Kit is running. On the server, open `http://localhost:5173`. From another LAN device, open `http://<server-address>:5173`. Use `livestream.ports.serve` if you configured another HTTP port.

To start an interactive session without loading the example scene, use the wrapper on its own.

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

For a 30-second smoke test, run the standalone driver in the idle container. The standalone driver uses Kit’s default signaling and media ports. For custom ports, use the wrapper above.

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

With the smoke driver, look for a lit cube on the ground and `[smoke] DONE` in the terminal. For a custom driver, substitute its mounted script path in the same command.

To override the viewer image, set `OWV_IMAGE` in the environment when starting the stream container. For LAN viewing, allow the viewer HTTP port, WebRTC signaling (TCP) and negotiated media (UDP) between client and server.

### Stop the checkout

Press Ctrl+C in the Kit terminal to end an interactive workload. Run this on the host after each mode. For streaming, use a second terminal in the same checkout. This also removes the viewer.

```bash
just docker stop
```

## Mounting local USD models

Merge the volume and `MODEL_PATH` settings from `setup.isaac_sample.toml` into the existing `setup.local.toml`. Keep your image and project settings. The local `[[volumes]]` list replaces the entire repository list, so include every existing mount. Set the model source to an existing directory, retain the read-only target `~/models/sim_asset` in the container, and add any other model directories to `MODEL_PATH` separated by colons. [USD assets](https://github.com/ycpss91255-lab/sim_asset)

Restart headless with the new mounts. Replace the example filename with your USD. To use a custom driver, append `--driver drivers/my_driver.py`.

```bash
just run scene "../models/sim_asset/my robot.usd"
```

## Tests and release checks

Run `./script/test --changed` on the host to check your changes. For cache and permission settings, multiple instances, driver plugins and the Python output API, see the reference below.

To run one Bats group in the test image, use `bats --filter-tags core /smoke_test/`. Replace `core` with the group you want to run.

Export `FORBIDDEN_NAMES` as a comma-separated list before running the hosted core tests to scan tracked files. If the variable is unset, the scanner reports `SKIPPED` and the tests continue.

[Operations and driver reference](doc/operations.md) · [Test counts and baseline history](doc/test/TEST.md#tests-by-group-isaac434)

Maintainers can find the version bot’s required permissions and the GPU workflow pin update procedure in the [contributor guide](CONTRIBUTING.md#維護-ci).
