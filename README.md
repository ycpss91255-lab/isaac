# isaac

**[English](README.md)** | **[繁體中文](doc/README.zh-TW.md)** | **[简体中文](doc/README.zh-CN.md)** | **[日本語](doc/README.ja.md)**

See the [base contract](src/doc/adr/0017-isaac-base-repo-convergence-contract.md) for the driver, USD input and Python I/O interfaces. The [decision records](src/doc/adr/) link historical designs to their current implementations and maintainers.

## Prerequisites

- NVIDIA Linux x86_64 driver `595.58.03` or newer. [Official requirements](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080` (or equivalent), VRAM `>= 16 GB`
- ~50 GB of free disk space

Install Git, curl, Docker Engine with the Compose v2 CLI or later, and NVIDIA Container Toolkit. Your user needs access to Docker and the NGC and GHCR registries.

## Start NVIDIA Isaac Sim

Clone outside any directory ending in `_ws` so the container mounts this checkout at `~/work`.

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

Check `just --version`. If just is missing or older than `1.33.0`, install the checkout’s recommended version on the host.

```bash
pin="$(./.base/dist/script/base/just-version.sh)"
mkdir -p "$HOME/.local/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$pin"
export PATH="$HOME/.local/bin:$PATH"
```

```bash
just --version
docker compose version
nvidia-smi
```

If you accept the NVIDIA Isaac Sim EULA (`ACCEPT_EULA=Y`), configure a separate image and Compose project for this checkout.

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

Build the mode you need (`gui`, `headless` or `stream`) from `nvcr.io/nvidia/isaac-sim:6.2.0.1` with your host UID/GID. Run the commands from this checkout.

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

After `KIT_OK` appears and the command exits, check that `just --list --list-submodules` shows `scene usd *args` under `run`. Start the bundled scene.

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

After `Simulation App Startup Complete` and `app ready` appear in the terminal, check the current Kit log under `isaac-sim/kit/logs/` for `cube_cylinder.usda opened successfully`. Ctrl+C can return you to the host prompt while `run_scene.py` keeps running. To stop playback and the container, run this in a second host terminal in the same checkout.

```bash
just docker stop
```

## Connecting to the WebRTC livestream

<a id="stream-viewer"></a>

For a local viewer, use the defaults. For LAN access, copy `config/host.yaml.example` to `config/host.yaml` and set `network.public_ip` to the server address reachable from the client. When using this file, set `ISAAC_STREAM_CONTAINER` to the Compose container name so the run hook can copy the configuration.

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

Run one Kit workload at a time. For the bundled scene, wait for `[SBF] scene ready`, then look for a red cube on a gray floor in the viewer.

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

Open Chrome or Chromium while Kit is running. On the server, open `http://localhost:5173`. From another LAN device, open `http://<server-address>:5173`. Use `livestream.ports.serve` if you configured another HTTP port.

To start an interactive session without loading the example scene, use the wrapper on its own.

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

To test the default streaming ports, run the 30-second smoke driver in an idle stream container. Look for a lit cube in the viewer and `[smoke] DONE` in the terminal.

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

To replace the default viewer image (`ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0`), set `OWV_IMAGE` before starting the stream container. For LAN viewing, allow viewer HTTP, signaling TCP and media UDP traffic.

### Stop the checkout

From a second host terminal in the same checkout, stop the project and its viewer.

```bash
just docker stop
```

## Mounting local USD models

Build the headless image with `just docker build -t headless`. If this checkout is running, stop it with `just docker stop`. Replace `/path/to/models` with the absolute path to your [USD assets](https://github.com/ycpss91255-lab/sim_asset) (no spaces). Add the mount once. Replace `my robot.usd` with a filename in that directory.

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

## Import a model and inspect its outputs

Mount the USD from `asset_converter` or `sim_asset` and start headless as above. Use this as the scene command, replacing the filename and selecting the outputs you need.

```bash
just run scene "/models/my robot.usd" --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

Each source prints one JSON line per second with its kind, prim path, simulation timestamp, shape and values or range. Compare `names` and `positions` across lines to see joint motion. `無此輸出` means the model has no source of that kind. Stop playback from a second terminal with `just docker stop`.

## Tests

Run `./script/test --changed` from the checkout.

To run one Bats group in the test image, use `bats --filter-tags core /smoke_test/`. Replace `core` with the group you want to run.

Export `FORBIDDEN_NAMES` as a comma-separated list before running the hosted core tests to scan tracked files. If the variable is unset, the scanner reports `SKIPPED` and the tests continue.

[Operations and driver reference](doc/operations.md)
