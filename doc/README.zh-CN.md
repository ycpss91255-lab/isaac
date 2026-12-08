# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

可复用的 NVIDIA Isaac Sim 6.2.0 基础仓库，提供基于 [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base) 构建的 Docker 开发环境。

下游项目将本仓库固定为 Git 子模块，从 [framework/isaac_devkit/](../framework/isaac_devkit/) 导入共享 Python 框架。请用 `from isaac_devkit.driver import IsaacDriver` 导入驱动类。[src/](../src/README.md) 提供驱动脚本，位于下游框架契约之外。

场景通过 Isaac Sim Core Experimental 创建。下游 ROS 应用可通过 driver 插件连接。[ROS I/O](https://github.com/ycpss91255-lab/isaac_ros_io)

[Base 契约](../src/doc/adr/0017-isaac-base-repo-convergence-contract.md) 列出 driver、USD 输入与 Python I/O 接口。[架构决策记录](../src/doc/adr/) 提供历史设计、现行实现与维护方的链接。

## 前置需求

- NVIDIA Linux x86_64 驱动程序 `595.58.03`（NVIDIA 验证 Isaac Sim 6.2.0 的版本）。[官方要求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同级），VRAM `>= 16 GB`
- 约 50 GB 空闲空间。运行镜像约 21 GB，包含 20.7 GB 的 NGC 基础镜像。各 stage 共享镜像层。请预留 BuildKit 空间，以及首次启动后的 5–10 GB 缓存。

主机需安装 Git、curl、Docker Engine、Compose v2 或更新版 CLI，以及 NVIDIA Container Toolkit。执行者需能使用 Docker，并能从 NGC 与 GHCR 拉取镜像。

## 与 NVIDIA 官方镜像的差异

基础镜像为 NVIDIA 的 `nvcr.io/nvidia/isaac-sim:6.2.0.1`。本 repo 对齐主机 UID/GID、提供可写入的 Kit 缓存、挂载 driver framework，并提供 `gui`、`headless` 与 `stream` 启动模式。

## 首次启动

请在名称以 `_ws` 结尾的目录之外独立 clone。这样 checkout 会挂载到容器的 `~/work`，Python 也能找到场景启动器。

```bash
cd "$HOME"
git clone https://github.com/ycpss91255-lab/isaac.git isaac
cd isaac
```

若尚未安装 just 或版本与此 checkout 的 pin 不同，在主机执行以下命令。

```bash
pin="$(./.base/dist/script/base/just-version.sh)"
mkdir -p "$HOME/.local/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$pin"
export PATH="$HOME/.local/bin:$PATH"
just --version
docker compose version
nvidia-smi
```

在 clone 根目录执行以下命令，为此 checkout 设置独立的镜像与 Compose project。首次启动会创建属于执行者的缓存，并设置 `ACCEPT_EULA=Y`。请先确认接受 NVIDIA Isaac Sim EULA。要同时运行多个 checkout，请参阅 [multi_run](https://github.com/ycpss91255-lab/multi_run)。

```bash
slug="isaac-$(pwd -P | sha256sum | cut -c1-12)"
just docker setup set --local image.rule_1 "string:$slug"
just docker setup set --local project.name "$slug"
just docker setup apply
```

按用途选择以下一种模式。命令均从主机上的同一个 checkout 执行。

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

Python 命令会在容器内启动 Kit、更新一次、输出 `KIT_OK` 并退出。接着可执行以下命令播放镜像内附的 `cube_cylinder.usda`。按 Ctrl+C 结束播放。

```bash
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

在项目根目录运行 `just --list --list-submodules`，即可查看 `run scene` 的参数和说明。

## 连接 WebRTC livestream

<a id="stream-viewer"></a>

### 浏览器 viewer 与 standalone driver

同机观看可使用默认值。如需从局域网观看，将 `config/host.yaml.example` 复制为 `config/host.yaml`，把 `network.public_ip` 设为客户端可连接的服务器地址。使用这个文件时，请以 `ISAAC_STREAM_CONTAINER` 指定 Compose 容器名称，以便启动 hook 复制配置。

```bash
export ISAAC_STREAM_CONTAINER="$(sed -n 's/^PROJECT_NAME=//p' .env.generated)-stream-1"
just docker build -t stream
just docker run -t stream -d
```

`stream` 容器启动后会等待命令，post-run hook 会用 `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0` 启动浏览器 viewer。每次运行一个 Kit 工作负载。要验证画面，先启动随附的场景，再打开浏览器 viewer，确认灰色地面上有红色方块。首次编译 shader 可能需要几分钟。

```bash
just docker exec -t stream bash -c 'exec /usr/local/bin/runheadless-host-config.sh --/app/window/hideUi=false --exec "$HOME/work/script/ci/visual_e2e/scene/min_scene.py"'
```

在 Kit 运行期间，用 Chrome 或 Chromium 观看。本机打开 `http://localhost:5173`，局域网中的另一台设备打开 `http://<server-address>:5173`。如果设置了 `livestream.ports.serve`，请换成该 HTTP 端口。

要打开空白的交互会话，可单独运行启动器。

```bash
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

如需进行 30 秒的 smoke 测试，在等待命令的容器中运行 standalone driver。 standalone driver 使用 Kit 默认的信令和媒体端口。自定义这些端口时，请使用上面的启动器。

```bash
just docker exec -t stream /isaac-sim/python.sh src/script/standalone_livestream_smoke.py
```

运行 smoke 时应看到地面上有受光的立方体，终端最后输出 `[smoke] DONE`。要运行自己的 driver，可在同一条命令中换成容器内的脚本路径。

要指定 viewer 镜像，请在启动串流容器时设置环境变量 `OWV_IMAGE`。局域网观看需要在客户端与服务器之间放行 viewer 的 HTTP 端口、WebRTC 信令（TCP）和协商的媒体端口（UDP）。

### 停止此 checkout

在运行 Kit 的终端按 Ctrl+C 可结束交互会话。用完任一模式后，在主机执行以下命令。串流时，在同一 checkout 另开终端执行，也会一并移除 viewer。

```bash
just docker stop
```

## 挂载本地 USD 模型

将 `setup.isaac_sample.toml` 的挂载和 `MODEL_PATH` 设置合并到现有的 `setup.local.toml`，保留镜像和 project 设置。本地 `[[volumes]]` 会替换整份清单，请带上原有的每个挂载。模型来源填已存在的目录，容器内保留只读目标 `~/models/sim_asset`。额外模型目录以冒号分隔加入 `MODEL_PATH`。[USD 资产](https://github.com/ycpss91255-lab/sim_asset)

按上方步骤重新启动 headless，应用新的挂载。请将以下文件名换成自己的 USD。如需自定义 driver，在命令末尾加上 `--driver drivers/my_driver.py`。

```bash
just run scene "../models/sim_asset/my robot.usd"
```

## 测试与发布验证

可在主机执行 `./script/test --changed` 验证更改。缓存与权限设置、多实例、driver 插件和 Python 输出 API 请见以下参考。

要在测试镜像中单独运行一组 Bats，可执行 `bats --filter-tags core /smoke_test/`，将 `core` 换成目标组名。

运行 hosted core 测试前，可用 `export FORBIDDEN_NAMES` 传入以逗号分隔的名称列表，扫描 Git 跟踪的文件。未设置时，扫描程序会显示 `SKIPPED`，测试继续运行。

[运维与 driver 参考](operations.zh-CN.md) · [测试数量与基准变更记录](test/TEST.md#tests-by-group-isaac434)

版本 bot 所需权限与 GPU 工作流的升级步骤见[贡献指南](../CONTRIBUTING.md#維護-ci)。
