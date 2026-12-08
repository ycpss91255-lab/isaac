# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

[Base 契约](../src/doc/adr/0017-isaac-base-repo-convergence-contract.md) 列出 driver、USD 输入与 Python I/O 接口。[架构决策记录](../src/doc/adr/) 提供历史设计、现行实现与维护方的链接。

## 前置需求

- NVIDIA Linux x86_64 驱动程序 `595.58.03` 或更新版本。 [官方要求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同级），VRAM `>= 16 GB`
- 约 50 GB 可用磁盘空间

主机需安装 Git、curl、Docker Engine、Compose v2 或更新版 CLI，以及 NVIDIA Container Toolkit。执行者需能使用 Docker，并能从 NGC 与 GHCR 拉取镜像。

## 启动 NVIDIA Isaac Sim

请在名称以 `_ws` 结尾的目录之外克隆，让容器将此仓库挂载到 `~/work`。

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

运行 `just --version`。如果尚未安装或版本低于 `1.33.0`，请在主机上安装此仓库建议的版本。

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

如果接受 NVIDIA Isaac Sim EULA（`ACCEPT_EULA=Y`），请为此仓库设置独立的镜像和 Compose 项目。

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

在此仓库中运行命令，使用 `nvcr.io/nvidia/isaac-sim:6.2.0.1` 和主机的 UID/GID 构建所需模式（`gui`、`headless` 或 `stream`）。

### 开发用 shell

```bash
just docker build
just docker run -d
just docker exec bash
```

进入容器后，`pwd` 会显示挂载的工作区。输入 `exit` 回到主机。

### 无头模拟

```bash
just docker build -t headless
just docker run -t headless -d
just docker exec -t headless /isaac-sim/python.sh -c 'from isaacsim import SimulationApp; app = SimulationApp({"headless": True}); app.update(); print("KIT_OK", flush=True); app.close()'
```

看到 `KIT_OK` 且命令结束后，运行 `just --list --list-submodules`，确认 `run` 下列出 `scene usd *args`，再启动自带场景。

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

终端依次显示 `Simulation App Startup Complete` 和 `app ready` 后，在 `isaac-sim/kit/logs/` 下本次运行的 Kit 日志中确认 `cube_cylinder.usda opened successfully`。按 Ctrl+C 即使回到主机提示符，容器内的 `run_scene.py` 仍可能运行。要停止播放并关闭容器，请在另一个主机终端进入同一仓库后运行以下命令。

```bash
just docker stop
```

## 连接 WebRTC livestream

<a id="stream-viewer"></a>

同机观看可使用默认值。如需从局域网观看，将 `config/host.yaml.example` 复制为 `config/host.yaml`，把 `network.public_ip` 设为客户端可连接的服务器地址。使用这个文件时，请以 `ISAAC_STREAM_CONTAINER` 指定 Compose 容器名称，以便启动 hook 复制配置。

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

每次运行一个 Kit 任务。启动自带场景后，等待终端输出 `[SBF] scene ready`，再到浏览器确认灰色地板上有红色方块。

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

在 Kit 运行期间，用 Chrome 或 Chromium 观看。本机打开 `http://localhost:5173`，局域网中的另一台设备打开 `http://<server-address>:5173`。如果设置了 `livestream.ports.serve`，请换成该 HTTP 端口。

要打开空白的交互会话，可单独运行启动器。

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

如果使用默认串流端口，可在空闲的串流容器中运行 30 秒测试。确认 viewer 显示受光的立方体，终端最后输出 `[smoke] DONE`。

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

要替换默认 viewer 镜像 `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0`，请在启动串流容器前设置 `OWV_IMAGE`。局域网观看需放行 viewer 的 HTTP、信令 TCP 和媒体 UDP 流量。

### 停止此 checkout

在主机的另一个终端进入同一仓库，停止该项目及其 viewer。

```bash
just docker stop
```

## 挂载本地 USD 模型

用 `just docker build -t headless` 构建 headless 镜像。若此 checkout 的容器正在运行，先用 `just docker stop` 停止。将 `/path/to/models` 换成存放 [USD 资产](https://github.com/ycpss91255-lab/sim_asset) 的绝对路径（不能含空格）。挂载只需添加一次。`my robot.usd` 请换成该目录下的文件名。

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

## 导入模型并查看输出

按上一节挂载来自 `asset_converter` 或 `sim_asset` 的 USD 并启动 headless。使用以下命令播放，替换文件名并保留要查看的输出类型。

```bash
just run scene "/models/my robot.usd" --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

每个来源每秒打印一行 JSON，包含类型、prim 路径、模拟时间戳、形状和数值或范围。比较相邻两次关节读数中的 `names` 和 `positions` 即可观察关节运动。模型缺少指定来源时会显示「無此輸出」。在另一个终端运行 `just docker stop` 结束播放。

## 测试

在仓库根目录运行 `./script/test --changed`。

要在测试镜像中单独运行一组 Bats，可执行 `bats --filter-tags core /smoke_test/`，将 `core` 换成目标组名。

运行 hosted core 测试前，可用 `export FORBIDDEN_NAMES` 传入以逗号分隔的名称列表，扫描 Git 跟踪的文件。未设置时，扫描程序会显示 `SKIPPED`，测试继续运行。

[运维与 driver 参考](operations.zh-CN.md)
