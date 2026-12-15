# isaac

[![CI](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml/badge.svg)](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml)

![Language](https://img.shields.io/badge/Language-Python%20%7C%20Bash-blue?style=flat-square)
![Testing](https://img.shields.io/badge/Testing-pytest%20%7C%20Bats-orange?style=flat-square)
![ShellCheck](https://img.shields.io/badge/ShellCheck-Compliant-brightgreen?style=flat-square)
![Coverage](badge/coverage.svg)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue?style=flat-square)](../LICENSE)

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

在 NVIDIA Isaac Sim 中运行 USD 场景，通过 Python 读取关节与传感器数据。

使用本仓库即表示接受 [NVIDIA Isaac Sim EULA](https://www.nvidia.com/en-us/agreements/enterprise-software/isaac-sim-additional-software-and-materials-license/)。`setup.toml` 的默认行为如下。
- `ACCEPT_EULA=Y` 会代您接受 NVIDIA Isaac Sim EULA。
- `PRIVACY_CONSENT` 未设置，默认不同意 NVIDIA 遥测。如需启用，请参阅[运维指南](operations.zh-CN.md)。

## 目录

- [快速开始（无头模式）](#快速开始无头模式)
- [桌面 GUI](#桌面-gui)
- [WebRTC 串流](#webrtc-串流)
- [示例：NVIDIA 官方机器人](#示例nvidia-官方机器人)
- [导入模型与读取输出](#导入模型与读取输出)
- [配置](#配置)
- [ROS 2](#ros-2)
- [开发与测试](#开发与测试)
- [与 NVIDIA 官方容器的差异](#与-nvidia-官方容器的差异)
- [相关仓库](#相关仓库)

## 快速开始（无头模式）

**先决条件**

Linux x86_64 主机须符合 NVIDIA Isaac Sim 6.2.0 要求页 Minimum Spec 列的规格：Ubuntu 22.04 或 24.04、Intel Core i7（第 7 代）或 AMD Ryzen 5、4 核心、32 GB RAM、50 GB SSD、GeForce RTX 4080（16 GB VRAM），以及 Linux 驱动程序 595.58.03。请安装 Docker Engine、Compose v2 和 NVIDIA Container Toolkit。下方安装 just 的命令需要 `curl` 或 `wget`，主机上的命令（`just run scene`、`just run stream`、`just stream check`）需要 Python 3.10 或更高版本（`python3`）。Ubuntu 默认已安装 `python3`，但不一定有 `curl`；只有 `wget` 时请改用下方的 `wget` 命令。用户须能运行 Docker，并从 NGC 和 GHCR 拉取镜像。[NVIDIA 硬件要求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)

将 [isaac](https://github.com/ycpss91255-lab/isaac) 克隆到名称以 `_ws` 结尾的目录之外，让容器将这份工作副本挂载到 `~/work`。

```bash
git clone https://github.com/ycpss91255-lab/isaac.git
cd isaac
```

后续命令都在仓库根目录运行。安装项目指定版本的 just。

```bash
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

主机没有 `curl` 但有 `wget` 时，改运行下列等效命令，安装的版本相同。

```bash
wget --https-only --secure-protocol=TLSv1_2 -qO- https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

请在同一个 shell 运行 `export PATH="$HOME/.local/bin:$PATH"`，让它找得到刚安装的 `just`。要让新开的 shell 也生效，请把这一行加入 shell 启动文件。

安装程序只检查 `~/.local/bin/just` 是否存在，因此 `PATH` 其他位置的 just 不会触发错误。该文件存在时，无论版本如何，安装程序都会以 `already exists` 结束并返回 1。请比对 `just --version` 与 `./.base/dist/script/base/just-version.sh` 的输出，两者不同时，在 `bash -s --` 后面加上 `--force` 覆盖该文件。非交互式 shell 也需要在 `PATH` 中包含 `~/.local/bin`。

所有启动模式共用以下设置，每份工作副本执行一次。

```bash
just setup slug
just docker setup apply
```

第一次构建会从 NGC 拉取基础镜像 `nvcr.io/nvidia/isaac-sim:6.2.0.1`，下载约 10.7 GB，占用磁盘约 31.9 GB。在没有镜像缓存也没有 `docker login` 的主机上，拉取不需要 NGC 凭据，第一次构建实测耗时 12 分钟（729 秒）。实际时间取决于网络。

运行 Isaac Sim 自带的 USD。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

播放前，若根图层未显式设置 `timeCodesPerSecond`，driver 会在 session layer 将其设为物理步率。若已设置，则保留原值，仅在该值与物理步率不一致时发出提示。

USD 打开并开始播放后，终端会输出一行 `[isaac_driver] scene`，列出 USD 路径、`defaultPrim` 路径（未设置时为 `<none>`）、运行中场景的 prim 和 articulation root 数量，以及时间轴状态（播放中为 `playing=True`）。

按 Ctrl+C 即可停止播放。此时 `just run scene` 会以退出码 130 结束，just 会输出 `recipe scene failed`，这是预期行为，并非失败。终止前台的 `just run scene` 命令也会关闭该场景，headless 容器会继续运行，可直接播放下一个场景。

切换模式前，请在主机上停止这份工作副本的容器。

```bash
just docker stop
```

## 桌面 GUI

在已设置 X11 `DISPLAY` 的本地桌面（XWayland 亦可）启动 GUI 容器，打开 Isaac Sim 窗口。GUI CI 只验证 X11。setup 计算 `GUI` 时也会检测 `WAYLAND_DISPLAY`，但仅有 Wayland 的会话尚未验证。两者都没有设置时，setup 会算出 `GUI=false`，但 gui 阶段由 `setup.toml` 强制启用（`gui.mode = "force"`）。容器仍能启动，但 `isaac-sim.sh` 会出现 `GLFW initialization failed`，不会打开窗口。

```bash
just docker build -t gui
just docker run -t gui -d
just docker exec -t gui /isaac-sim/isaac-sim.sh
```

## WebRTC 串流

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just run stream
```

请用 Chrome 或 Chromium 打开 `just run stream` 在 `Viewer:` 后打印的网址。默认使用主机默认路由网卡的 IPv4 和 TCP 端口 5173。浏览器客户端由 [omniverse_web_viewer](https://github.com/ycpss91255-lab/omniverse_web_viewer) 提供。 主机上的串流命令需要 `iproute2` 和 Python 3.10 或更高版本。

## 示例：NVIDIA 官方机器人

本示例在运行时从 S3 加载 NVIDIA 官方公开的 Nova Carter 机器人，主机需要能访问 S3。该资产由 NVIDIA 授权，未包含在本仓库中。之后我们会换成自己的模型。

请先完成 `just setup slug` 和 `just docker setup apply`。如果刚运行过 WebRTC 串流或桌面 GUI，请先运行 `just docker stop`，再启动无头容器。运行最后一行前，请参照[快速开始](#快速开始无头模式)中的说明按 Ctrl+C 结束播放。

`joint_state` 需要默认的 PhysX 引擎。如果在 `config/config.local.toml` 中设置 `engine = "newton"` 切换到 Newton，传感器目前无法检测到关节，驱动程序会持续打印 `waiting for sample`。详见 [isaac#902](https://github.com/ycpss91255-lab/isaac/issues/902)。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
just docker stop
```

每次启动时，客户端都会打印大量 `[carb.omniclient.plugin] OmniHub ... Hub failed to launch` 警告，这是预期现象，机器人仍可正常加载。客户端实测首次启动 Isaac 应用约需 22 秒，有缓存后整个采集过程约需 43 秒，实际耗时取决于网络状况。

开始播放后，终端会显示场景摘要和以下输出。

```text
[isaac_driver] scene usd=https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd defaultPrim=/nova_carter prims=1381 articulations=1 playing=True
```

- `joint_state` — `/nova_carter/chassis_link` 的关节状态形状为 `[7]`，7 个关节依次为 `joint_caster_base`、`joint_wheel_left`、`joint_wheel_right`、`joint_swing_left`、`joint_swing_right`、`joint_caster_left`、`joint_caster_right`。
- `rgb` — 共有 12 个相机，例如 `front_owl` 的形状为 `[480, 640, 3]`。前几秒会先打印 `waiting for sample`。机器人静止，画面变化很小。`--ground` 添加的地面没有材质，因此 RGB 图像偏白。
- `depth` — `{"kind": "depth", "status": "無此輸出"}` 是预期结果，因为 Nova Carter 没有深度相机。
- `imu` — 共有 5 个 IMU。`chassis_imu` 的 `lin_acc` 约为 `[0.0155, 0, 9.8066]`，`ang_vel` 为零。
- `lidar_3d` — `XT_32` 的点云形状为 `[15676, 3]`。第一帧可能是 `[0, 3]`，也可能显示正在等待样本。
- `lidar_2d` — `front_RPLidar` 的形状为 `[3200]`，count 为 463，最小距离为 0.40 米，最大距离为 3.80 米。机器人后方没有物体，因此 `rear_RPLidar` 的 count 为 0。

## 导入模型与读取输出

先停止当前会话。首次设置时运行的 `just setup slug` 已在仓库根目录创建了 `setup.local.toml`，无需复制示例文件。

打开 `setup.local.toml`，保留现有的镜像和项目设置，将 `setup.isaac_sample.toml` 中的所有 `[[volumes]]` 条目追加到文件末尾。请勿用示例文件覆盖整个 `setup.local.toml`，否则会丢失 `just setup slug` 写入的镜像和项目名称。

本地配置文件一旦定义了 `[[volumes]]`，base 就会替换整个挂载列表，因此必须保留仓库的所有挂载。如果有遗漏，`just docker run` 会打印 `[run] WARNING: setup.local.toml is missing these mounts from setup.toml:`，并逐一列出缺少的挂载。

在 `setup.local.toml` 中只需修改模型挂载的 `source = "/path/to/models"` 这一行。将引号内的值换成不含空格的主机绝对路径，指向 USD 和它的 `Payload/` 目录的共同父目录。挂载一次这个目录即可解析相对引用。保持只读挂载。在 `config/config.local.toml` 的 `models.search_path` 中，按搜索顺序列出容器内的绝对路径。示例的挂载点是 `/home/<user>/models`。

将下方的 `my robot.usd` 换成模型相对于挂载目录的路径。以后如果主机路径发生变化，请修改同一行 `source`，运行 `just docker setup apply`，再重启会话。

```bash
just docker setup apply
just docker build -t headless
just docker run -t headless -d
just run scene "/home/$USER/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

`--ground` 会添加地面，并在机器人前方放置三个方块，供深度相机和激光雷达探测。Newton 目前无法提供 `joint_state` 数据。每个有数据的来源每秒打印一行 JSON 摘要。比较不同时刻的 `names` 与 `positions` 可观察关节运动，也可查看传感器数据的形状和取值范围。「無此輸出」表示 USD 中没有该类型的数据源。

加载模型时，如果 prim 有 `Physics` 变体集但尚未选择变体，`just run scene` 会针对该 prim 发出警告，列出可用的变体名称。请在 USD 中选择所需的变体，再重新加载场景。

如需禁用可选的 OmniHub 缓存并关闭 `Hub failed to launch` 警告，请在应用挂载设置前运行 `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"`。

## 配置

### 使用默认值启动

直接启动 Isaac，无需创建配置文件。Isaac 和查看器使用 `config/config.toml` 中的默认值。请勿修改这个由 Git 跟踪的文件。要更改设置，请创建 `config/config.local.toml`。Git 和 Docker 都会忽略匹配 `config/*.local.toml` 或 `config/config.*.toml` 的覆盖文件。

物理引擎、模型和 Kit 设置适用于 gui、headless 和 stream 阶段。

| 配置键 | 默认值 | 可用值 | 说明 |
| --- | --- | --- | --- |
| `physics.engine` | `"physx"` | `physx` 或 `newton` | 选择启动时使用的物理引擎。 |

| 配置键 | 默认值 | 可用值 | 说明 |
| --- | --- | --- | --- |
| `models.search_path` | `["models"]` | 由非空字符串组成的列表 | 加载场景 YAML 时按顺序搜索这些目录。相对路径从仓库根目录算起，绝对路径指向容器内的目录。目录不存在时会报错。 |

`config/config.local.toml` 示例，每个段各覆盖一项。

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

挂载模型目录后，请把它在容器内的绝对路径放在最前面，例如 `search_path = ["/home/<user>/models", "models"]`。列出的目录必须存在，否则启动时会报错。

### 更改端口或 IP 地址

在 `[stream]` 中设置 stream 阶段使用的串流参数。

| 配置键 | 默认值 | 可用值 | 说明 |
| --- | --- | --- | --- |
| `stream.public_ip` | `"auto"` | 小写 `auto`、IPv4 地址或主机名 | Kit 和查看器使用的地址。启动时，`auto` 会选择默认路由所用网络接口的 IPv4 地址。 |
| `stream.serve_port` | `5173` | 1 到 65535 的整数 | 浏览器查看器的 HTTP 端口（TCP）。 |
| `stream.signal_port` | `49100` | 1 到 65535 的整数 | WebRTC 信令端口（TCP）。 |
| `stream.media_port` | `47998` | 1 到 65535 的整数 | WebRTC 媒体端口（UDP）。 |
| `stream.ui` | `"ui"` | `ui` 或 `scene` | `ui` 显示完整界面，`scene` 只显示场景。 |
| `stream.startup_timeout_s` | `60` | 正整数 | 等待查看器开始监听的秒数。 |

端口被占用时，启动程序会停止，并列出占用者（无法识别时显示 `unknown`）和需要修改的配置键。运行 `just stream check` 查看局域网 IP、设置、端口占用者和建议的可用端口。此命令不会写入文件。将建议的端口号填入 `config/config.local.toml` 中对应的配置键，然后重新启动。例如，如果查看器的 HTTP 端口建议使用 5174，请在 `[stream]` 中设置 `serve_port = 5174`（示例见第一小节）。如果有端口被占用，`just stream check` 仍会列出建议的可用端口，并返回退出码 1。当 `public_ip = "auto"` 而没有默认路由时，同样返回退出码 1。端口都可用且地址可解析时返回退出码 0。

如果其他工作目录的容器占用了该端口，可在该目录中运行 `just docker stop`。

如果 `config/host.yaml` 存在，加载程序会报错退出，并提示迁移配置。请将旧设置移至 `config/config.local.toml`，其中网络和串流设置放在 `[stream]` 段。

- 将顶层的 `physics_engine` 移至 `[physics]` 段，键名改为 `engine`。默认值仍为 `physx`。要使用 Newton，请设置 `engine = "newton"`。
- 将 `network.public_ip` 移至 `stream.public_ip`。
- 将 `livestream.ports.serve`、`livestream.ports.signal`、`livestream.ports.media` 分别改为 `serve_port`、`signal_port`、`media_port`。
- 将 `livestream.ui` 改为 `ui`。`livestream.ports.api` 已移除，请跳过此键。
- 要调整查看器的启动超时，请设置新增的 `startup_timeout_s`。

迁移完成后，请移走旧文件。

### 切换配置文件

单次启动可用 `just run stream --config lab.toml` 或 `just run scene robot.usd --config lab.toml`。加载程序按以下优先级选择覆盖文件。

1. 通过 `--config <file>` 指定的文件。
2. `ISAAC_CONFIG` 环境变量。先读取 shell 中的值，再依次查找 `setup.local.toml` 和 `setup.toml` 的 `[environment]`。要在其中一个配置文件中指定路径，可在该节加入 `env_12 = "ISAAC_CONFIG=lab.toml"`。
3. `config/config.local.toml`（如果存在）。

指定的文件会取代 `config/config.local.toml`。只需列出要更改的键。覆盖文件为空或仅含注释时，会沿用所有默认值，启动时的 `[config] read:` 仍会列出该文件。相对路径从仓库根目录算起。如果指定的文件不存在或内容无效，加载程序会报错退出。

### 使用 ROS 2 插件（isaac_ros_io）

| 配置键 | 默认值 | 可用值 | 说明 |
| --- | --- | --- | --- |
| `io.plugin` | `""` | 空字符串或 `module:function` | `IsaacDriver.run` 会在播放前调用插件，因此只适用于 `just run scene`（含 `--driver` 脚本）。`just run stream` 和 gui 容器不会调用它。空字符串表示禁用。 |

在覆盖文件的 `[io]` 中设置 `plugin`。如需 `/clock`、关节状态、控制命令或传感器话题，请参阅 ROS 2 Humble 插件的 README。插件目前为预发布版，README 列出了集成进度和依赖项。[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)

### 传入高级 Kit 参数

| 配置键 | 默认值 | 可用值 | 说明 |
| --- | --- | --- | --- |
| `kit.extra_args` | `[]` | 字符串列表 | 进阶设置。每个字符串作为一个参数传入，Kit 会保留字符串内的空格。 |

如果应用名称含有空格，可在 `[kit]` 中设置 `extra_args = ["--/app/name=Robot Lab"]`。

## ROS 2

需要 `/clock`、关节状态、控制命令或传感器话题时，请参阅 [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)。ROS 2 Humble 插件目前为预发布版，其 README 列出了依赖项和集成进度。

这个插件只会在 `just run scene` 运行。`just run stream` 和 gui 容器不会调用它，因此在那里设置也不会发布 ROS 话题。本仓库的镜像并未内置此插件，所以 `isaac_ros_io` 包必须能在容器内导入。Isaac Sim 也必须在启动时启用 ROS 2 bridge。请在 `config/config.local.toml`，或通过 `--config`、`ISAAC_CONFIG` 选择的文件中设置如下。

```toml
[io]
plugin = "isaac_ros_io:attach"

[kit]
extra_args = ["--enable", "isaacsim.ros2.bridge", "--enable", "omni.graph"]
```

## 开发与测试

配置当前的 checkout，并使用默认镜像打开开发用 shell。

```bash
just setup slug
just docker setup apply
just docker build
just docker run -d
just docker exec bash
```

按 Ctrl+D 退出 shell。若要快速确认 shell 可执行命令，请运行 `just docker exec bash -lc true`。用 `just docker stop` 停止开发容器。

不带参数的 `just test` 会运行完整的 hosted pytest，约需 2 分钟（CPU 主机实测 118 到 131 秒，含容器内 `pip install`，其中 pytest 约 83 秒）。回到主机运行 Docker 中的 hosted pytest。发布时用 `just test coverage-badge v1.0.0` 重新测量并生成徽章，版本参数填写本次测量的版本。

```bash
just test hosted
```

`docs-base-commands` CPU 作业在临时的 isaac 克隆中验证项目自带的 base 命令，包括修改配置、取消 TUI 及从模板创建本地命令模块。

GPU CI 选择可用端口，通过临时覆盖文件运行 `just run stream --config`，确认打印的网址返回 HTTP 200、浏览器收到非全黑帧，并验证 `just docker stop` 会清理容器。

[测试与 GPU 验证](test/TEST.md) · [用户命令与 CI 覆盖](test/COMMANDS.md) · [运维与驱动程序参考](operations.zh-CN.md)

## 与 NVIDIA 官方容器的差异

| 差异 | 原因与出处 |
| --- | --- |
| 镜像版本 | 固定 `nvcr.io/nvidia/isaac-sim:6.2.0.1`，使重复运行使用相同的 Kit 与传感器版本。构建时匹配主机 UID/GID，保留挂载文件的写入权限。[Dockerfile](../Dockerfile) |
| 启动命令 | NVIDIA 文档直接启动容器。本项目用 `just` 选择运行阶段，并复用当前工作副本的 Compose 设置。[NVIDIA 安装文档](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html) · [Recipes](../script/docker/justfile.docker) |
| checkout 隔离 | `just setup slug` 将镜像与 Compose 项目名称设为 `isaac-<checkout 路径 SHA-256 的前 12 位>`，停止其中一份时，其他 checkout 可继续运行。如果 guard 检测到共用名称，会提示运行 `just setup slug`。`./script/checkout_identity.sh isolate` 是该命令的别名。用 `./script/checkout_identity.sh show` 查看名称，或用 `docker images` 查看已构建的镜像。 [Slug recipe](../script/local/setup/justfile.setup) · [ADR-0019](adr/0019-remove-same-repo-multi-instance.md) |
| 测试场景 | `--ground` 在运行时添加碰撞几何体，让只有机器人的 USD 也能产生深度与激光雷达读数。[场景变更](https://github.com/ycpss91255-lab/isaac/pull/747) |
| Python 输出 API | `setup_output` 通过回调传递关节与传感器样本，下游程序无需 ROS 即可读取数据。[Base 接口约定](adr/0017-isaac-base-repo-convergence-contract.md) · [ADR-0023](adr/0023-python-sole-external-interface.md) |
| 相机测试 | CI 等待数据就绪，并在关闭 stage 前释放相机，避免上游测试间歇性失败。[#732](https://github.com/ycpss91255-lab/isaac/issues/732) |
| 相机与激光雷达时间戳 | 6.2 未提供逐个样本的模拟时间，读取器会估算该时间。[#679](https://github.com/ycpss91255-lab/isaac/issues/679) |
| 2D 激光雷达 | 6.2 缺少能够替代旧版平面扫描的受支持 API，读取器会自行把回波分到固定角度网格中。[#680](https://github.com/ycpss91255-lab/isaac/issues/680) |

## 相关仓库

| 仓库 | 用途 |
| --- | --- |
| [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io) | ROS 2 I/O 插件 |
