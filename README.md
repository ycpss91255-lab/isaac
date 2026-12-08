# isaac

**[English](README.md)** | **[繁體中文](doc/README.zh-TW.md)** | **[简体中文](doc/README.zh-CN.md)** | **[日本語](doc/README.ja.md)**

See the [base contract](doc/adr/0017-isaac-base-repo-convergence-contract.md) for the driver, USD input and Python I/O interfaces. The [decision records](doc/adr/) explain the choices behind these interfaces.

## Prerequisites

- NVIDIA Linux x86_64 driver `595.58.03` or newer. [Official requirements](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080` (or equivalent), VRAM `>= 16 GB`
- ~50 GB of free disk space

Install [just](https://just.systems/man/en/installation.html) 1.33.0 or newer, Docker Engine with Compose v2 or later, and NVIDIA Container Toolkit. Your user needs Docker access and pull access to NGC and GHCR.

Clone [this repository](https://github.com/ycpss91255-lab/isaac) outside any directory ending in `_ws` and open a terminal in the checkout. This mounts the checkout at `~/work` in the container.

## Start NVIDIA Isaac Sim

If you accept the NVIDIA Isaac Sim EULA (`ACCEPT_EULA=Y`), choose a name unique on this host. Replace `isaac-lab1` in both commands.

```bash
just docker setup set --local image.rule_1 string:isaac-lab1
just docker setup set --local project.name isaac-lab1
just docker setup apply
```

Choose one of the sessions below. Each builds on `nvcr.io/nvidia/isaac-sim:6.2.0.1` with your host UID/GID.

### Development shell

```bash
just docker build
just docker run -d
just docker exec bash
```

### Headless simulation

Play the USD scene bundled with Isaac Sim.

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

When the terminal shows `app ready`, the current Kit log under `isaac-sim/kit/logs/` records `cube_cylinder.usda opened successfully`.

`just run scene` plays continuously in the foreground until you press Ctrl+C in an interactive terminal and wait for the prompt to return. Ending only the host command (for example, with `timeout`) can leave the scene running in the container.

## Connecting to the WebRTC livestream

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just docker run -t stream -d
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

Open <http://localhost:5173> in Chrome or Chromium on the same host while the session is running.

## Stop a session

To stop and remove this checkout’s containers, run the following command from the checkout on the host.

```bash
just docker stop
```

## Mounting local USD models

Build the headless image with `just docker build -t headless`. If this checkout is running, stop it with `just docker stop`. Replace `/path/to/models` with the absolute path to the directory containing your USD models from [sim_asset](https://github.com/ycpss91255-lab/sim_asset) (no spaces). Add the mount once. Replace `my robot.usd` with a filename in that directory.

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

For USD models with `Payload/` subdirectories or several models in one mount, mount their common parent at `/models` and pass the full container path to `just run scene`, for example `/models/tb3_waffle_pi_d457/turtlebot3_waffle_pi.usda`.

When loading a model, `just run scene` warns for each prim whose `Physics` variant set has no selection. The warning lists the variants available on that prim. Select the variant you need in the USD before reloading the scene.

## Import a model and inspect its outputs

Mount the USD from `asset_converter` or `sim_asset` and start headless as above. Use this as the scene command, replacing the filename and selecting the outputs you need.

```bash
just run scene "/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

An empty scene gives depth cameras and lidar nothing to hit, so `--ground` adds a floor and three boxes in front of the robot.

Each source prints one JSON line per second with its kind, prim path, simulation timestamp, shape and values or range. Compare `names` and `positions` across lines to see joint motion. `無此輸出` means the model has no source of that kind.

To disable the optional OmniHub cache and its `Hub failed to launch` warnings, run `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"` before the `just docker setup apply` step above.

[Operations and driver reference](doc/operations.md)
