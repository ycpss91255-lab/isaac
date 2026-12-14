# 运维与 driver 参考

[首次启动](README.zh-CN.md)

## 与 NVIDIA 官方镜像的差异

默认的 `BASE_IMAGE` 是 `nvcr.io/nvidia/isaac-sim:6.2.0.1`。Isaac Sim 的 Python 运行环境、Newton 组件和 ROS 2 bridge 扩展均由 NVIDIA 提供。需要 Isaac Lab 的任务使用独立的 `isaac_lab` 项目。这里的运行镜像沿用内置 NumPy，没有额外安装 Isaac Lab 或 Torch。

| 项目 | 本项目的调整 |
|---|---|
| 身份与存储（`sys`、`devel`） | 官方镜像使用 UID/GID 1234，主目录为 `/isaac-sim`。构建时对齐宿主机的 UID/GID，让挂载目录中的文件保留相同的所有者。用户有可写入的主目录、`~/.cache` 和 `~/.nv`，也能写入 Kit 数据、缓存和测试输出目录。 |
| Kit 启动（`devel`） | 在 `/isaac-sim` 下预建 `extsUser`、`kit/exts` 和 `kit/extsPhysics`，让 Kit 能找到扩展目录，避免扫描工作目录。 |
| 运行模式 | 官方入口执行 `runheadless.sh`。`gui`、`headless` 和 `stream` 三个阶段启动后待命，用户通过 `just docker exec` 启动驱动程序。只有 `gui` 挂载 X11。串流驱动程序使用官方的 `isaacsim.exp.full.streaming.kit`，可从 `config/host.yaml` 读取提供给客户端的连接地址。 |
| 驱动程序扩展点 | `ISAAC_KIT_EXTRA_ARGS` 传入额外的 Kit 参数。`ISAAC_IO_PLUGIN` 在模拟时间轴开始前加载应用程序的插件。 |
| 开发与测试 | `sys` 使用 `setup.toml` 中 `APT_MIRROR_UBUNTU` 指定的 Ubuntu 软件包镜像站，并设置语言环境和时区。`devel-base` 加入 Git、Vim、tmux 等工具。Compose 的 `test` 服务构建 `devel-test`，提供 pytest、Bats、ShellCheck 和 Hadolint。 |

在 `devel` 及其派生阶段，`/usr/local/lib/base/entrypoint.sh` 先启用日志，再在同一个 shell 中加载 `script/entrypoint.sh`（镜像内为 `/entrypoint.sh`）。下游可在这个 hook 中导出 watchdog 和工作命令所需的环境变量。hook 结束后将控制权交还给 base 入口，由它启用 watchdog 并执行指定命令。

`devel` 停用官方通过 Kit 日志判断健康状态的检查，因为容器等候驱动程序时，Kit 尚未启动也属于正常情况。

实现见 [Dockerfile](../Dockerfile)、[各阶段配置](../setup.toml)和[驱动程序](../framework/isaac_devkit/driver.py)。

## 场景与故障排除

在主机上运行 `just run scene <usd>`，传入容器内可读取的 USD 路径。相对路径从项目根目录（`~/work`）算起。默认 driver 会打开 USD、播放时间轴，并持续更新直到退出。要自定义行为，可以传入定义了一个 `IsaacDriver` 子类的 Python 文件。如果该类设置了 `USD`，会优先使用该路径。

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

需要 ROS I/O 时，在容器环境中设置 `ISAAC_IO_PLUGIN=module:function`。driver 会在开始播放前调用插件。未设置或值为空时，默认 driver 不会加载 ROS 模块。

要在 RViz 中查看 D455 彩色和深度图像，请按机器人的 ROS bring-up 设置话题和固定坐标系。 [原配置与交接记录](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

如需运行独立的 Python 示例，请从 [Isaac Sim 官方示例](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples)中选择可在 headless 模式下运行的脚本。将 `path/to/your_scene.py` 换成容器内的脚本路径。相对路径从项目根目录（`~/work`）算起。

```bash
just docker exec -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

```

Kit 会把 session log 写到 host 端的 `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log`。追最新一份：

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

对容器跑 `docker logs` 只会看到它 idle 的 main process（`sleep infinity`），看不到你 exec 进去的脚本。

### 可以忽略的启动警告

Kit 每次启动都会打印几种不影响运行的警告：

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`，前 2 秒大约 40 行。OmniHub 是 Nucleus asset 的可选本地 cache 服务。它的 helper（`/usr/local/bin/hub`）在 container 内以 `Permission denied` 退出，所以 Kit 直接加载 asset。
- `Extensions config 'extension.toml' doesn't exist '~/work/<dir>'`，repo 每个顶层目录一行（约 15 行）。这来自本修正之前 build 的 image：experience 文件的 `extsUser` extension 目录不在 image 里，container user 又无法创建它，Kit 就改去工作目录找 extension。现在 image 会创建这个目录。如果还看到这些警告，用 `just docker build -t <stage>` 重新 build 该 stage。

### 停止 driver 脚本

在互动式 `just docker exec` 中按 Ctrl+C 会送到脚本，脚本的 SIGINT handler 随即关闭 Kit。但如果 exec client 不是 TTY，或者 client 被杀掉（关掉 terminal、`timeout`、CI），信号就到不了脚本，**Kit 会继续在容器里运行**。要可靠地停止，请在启动脚本时记录 PID，如上面范例用 `echo $$ > /tmp/isaac-driver.pid` 那样。然后对该进程的子进程（即 `python.sh` 启动的 Python）送 SIGINT：

```bash
just docker exec -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

每个容器都有自己的 PID 命名空间，因此在容器里运行的 `pkill` 只能看到该容器里的进程。不要直接用 `pkill -f <script>`，因为这个 pattern 仍可能匹配到同一容器里的其他进程。若要全部停掉，用 `just docker stop` 移除这个 checkout 的容器，里面运行的 Kit 也会一起停止。

## 每个 checkout 一个 image 与一个 compose project

以前同一台 host 上这个 repo 的每个 checkout 都会解析出同一个 image tag（`<hub>/isaac:<stage>`）与同一个 compose project（`<hub>-isaac`）。结果 `just docker build` 会 prune 掉别的 checkout build 的 image，`just docker stop` / `run` 会移除别的 checkout 的 container（上游：[base#1550](https://github.com/ycpss91255-lab/base/issues/1550)、[base#1551](https://github.com/ycpss91255-lab/base/issues/1551)、[base#1552](https://github.com/ycpss91255-lab/base/issues/1552)）。在 base 修好之前：

- 每个 checkout 首次设置时运行 `just setup slug`。如果 guard 检测到共用名称，也会提示运行 `just setup slug`。该命令将镜像与 Compose 项目名称写入 Git 忽略的 `setup.local.toml`。两个名称都由 `isaac-` 加上 checkout 根目录下 `pwd -P` 输出（含末尾换行符）的 SHA-256 前 12 位组成。`./script/checkout_identity.sh isolate` 是该命令的别名。用 `./script/checkout_identity.sh show` 查看解析出的名称，用 `./script/checkout_identity.sh --help` 列出各子命令及其参数。
- pre build / run / stop hook 会拒绝对共用名称操作。`ISAAC_ALLOW_SHARED_IDENTITY=1` 可以跳过；CI 的 build 步骤就是这样用。
- `just docker run` 不会重新 build 已存在的 image（base#1552）。pull 新变更后，先 `just docker build -t <stage>` 再 `just docker run -t <stage>`。
- 磁盘占用：每个会 build 的 checkout 或 worktree 都有自己的 image tag（`<hub>/<slug>:<stage>`）。`docker images` 显示每个 stage tag 名义上约 21 GB。因为有共享层，移除 tag 时实际回收的空间较少。删掉 checkout 目录后，image 仍留在 Docker daemon。
- 删除 checkout 前，先运行 `./script/checkout_identity.sh show`（需要 `.env.generated`），清理时以输出中 `image: <hub>/<slug>:<stage>` 的 slug 为准。如果 checkout 已删除，可用 `docker images` 查询，不要从目录名推测 slug 格式。自定义的 `PROJECT_NAME` 可能与 `<hub>-<slug>` 不同。请在标签输出中找到已删除 checkout 的 image，复制同一行的 project 名称。

  ```bash
  SLUG='<slug>'
  docker ps -a --format '{{.Label "com.docker.compose.project"}}  {{.Image}}  {{.Names}}'
  PROJECT='<project>'
  docker ps -a --filter "label=com.docker.compose.project=${PROJECT}" --format '{{.Names}}'
  docker ps -aq --filter "label=com.docker.compose.project=${PROJECT}" | xargs -r docker rm -f  # 会强制终止运行中的容器，仅限 checkout 已不存在时使用，切勿用于仍存在的 checkout
  docker images --filter "reference=*/${SLUG}:*"
  docker images --filter "reference=*/${SLUG}:*" --format '{{.Repository}}:{{.Tag}}' | xargs -r docker rmi
  ```

  filter 精确匹配 project 和 image slug。用 `docker rmi` 移除 tag 时，如果其他 checkout 仍使用共享层，在移除引用这些层的最后一个 tag 前，不会释放这些层占用的空间。不要放宽成 `isaac*`，也不要运行 `docker image prune -a`：共用的 `test-tools:<base 版本>` image（下一条）不可被此流程移除。
- 有一个 image 仍然共用：每次 build 也会 build lint/bats 工具 image `test-tools:<base 版本>`，名称只由 pin 住的 base 版本决定。host 上所有 pin 同一个 base 版本的 checkout 与 repo 都写同一个 tag，所以别的 checkout 可能正在 build 时不要删它。`just docker build --clean-tools` 会替所有人把它删掉。它来自 base 的 `build.sh`，上游追踪在 [base#1551](https://github.com/ycpss91255-lab/base/issues/1551)。
- isolate 之前启动的 container 还留在共用 project 里。用 `docker compose -p <hub>-isaac ps -a` 列出，按名称停掉自己的。`ISAAC_ALLOW_SHARED_IDENTITY=1 just docker stop` 会停掉整个共用 project，包含别的 checkout 的 container。

要预览可清理的 worktree，请在 [software_factory 的 worktree-tools](https://github.com/ycpss91255-lab/software_factory/tree/agent/worktree-tools) 中运行 `scripts/worktree-prune.sh <workspace> --dry-run`。原有的 `just cleanup-merged` 和合并流程由[移交议题](https://github.com/ycpss91255-lab/software_factory/issues/618)跟踪。

## 运行多个 instance

每个 checkout 运行一个 instance，并行运行时请使用独立的 checkout，并在各自的目录运行 `just setup slug`（[ADR-0019](adr/0019-remove-same-repo-multi-instance.md)）。

- 手动通过 Compose 启动的项目，请用 `docker compose -p <name> down` 停止，其中 `<name>` 须与启动时的项目名称相同。
- 每个 instance 都必须有独立的 `isaac-sim/` 缓存和数据目录树。共享可写的缓存目录会损坏正在运行的 instance 的 Kit 缓存，而且不会出现警告。详见 [Cache 路径](#cache-路径)。
- 并行运行 headless instance 无需覆盖端口配置。只有串流时才需要覆盖。

## 模型挂载与场景 YAML

[原场景示例](https://github.com/ycpss91255-lab/isaac_physics_test/issues/36)与[模型目录对照](https://github.com/ycpss91255-lab/sim_asset/issues/148)。

挂载存放 USD 模型的目录，例如 [sim_asset](https://github.com/ycpss91255-lab/sim_asset) 或 `asset_converter` 的输出目录。场景 YAML 中的相对模型路径会按 `MODEL_PATH` 从左到右依次在容器内的目录中查找。
请将场景 YAML 放在自己的项目中，并将 `robot.model` 设为机器人 USD 相对于 `MODEL_PATH` 中某个目录的路径。

如果场景 YAML 设置了 `environment.ground_plane: true`，请在 `environment.ground_overrides.usd_path` 中填写地面的 USD 路径。例如，可以转换 `sim_asset` 的 `env/room/ground` 模型，再填入导出的 USD 路径。省略路径会引发 `ValueError`。请移除旧的 `ground_overrides.size` 设置，改在资产中定义尺寸。

如需验证 USD 资产，请使用 Isaac Sim 官方的 [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) 工具。

## 连接 WebRTC livestream

[连接 WebRTC livestream](README.zh-CN.md#stream-viewer)

也可以使用 [NVIDIA WebRTC Streaming Client](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html)，输入服务器地址并省略端口。每次只连接一个客户端。

将 `script/host.yaml.example` 复制到 `config/host.yaml`，即可创建由 Git 忽略的主机专用配置文件。post-run hook 会将它复制到 Isaac 容器，挂载到 viewer。web-viewer 的入口脚本使用 `network.public_ip` 设置 `SIGNALING_SERVER`。Isaac 端的 `runheadless-host-config.sh` 通过 Kit 参数 `--/exts/omni.kit.livestream.app/primaryStream/publicIp` 传入该地址。当 `ISAAC_LIVESTREAM` 为 `1` 或 `2` 时，Python 的 `IsaacDriver` 也会设置此参数。对于驱动程序，`PUBLIC_IP` 可覆盖文件中的值，而在 `ISAAC_KIT_EXTRA_ARGS` 中手动指定的地址优先于两者。

使用 `SimulationApp(config)` 的脚本可通过 `parse_livestream_env` 生成设置。`ISAAC_LIVESTREAM=1` 或 `2` 都会在无头模式下启用 WebRTC 扩展。`IsaacDriver` 在这两种模式下均使用 NVIDIA 随附的串流 experience。
驱动程序使用 `PUBLIC_IP` 时，如果值含有 `[A-Za-z0-9.-]` 以外的字符，就会抛出 `ValueError`。

在 `config/host.yaml` 中设置 `livestream.ui` 可以显示菜单、面板和 Stage 树。下例也演示了如何覆盖四种端口，启动串流容器前只需复制要调整的设置。

```yaml
livestream:
  ui: ui
  ports:
    signal: 49200
    media: 48000
    serve: 5174
    api: 8222
```

端口可设为 1 到 65535 的整数。省略相应字段时，WebRTC 信令（`signal`）使用 49100，媒体端口（`media`）由 SDP 协商，浏览器查看器（`serve`）使用 5173，Kit 自行选择 HTTP API 端口（`api`）。

请打开 `just run stream` 在 `Viewer:` 后输出的网址。网址使用 `network.public_ip`（默认为 `localhost`）和查看器实际监听的端口。若指定的端口已被占用，网址会显示替代端口。

指定端口时，`runheadless-host-config.sh` 使用 NVIDIA Isaac Sim 6.2 官方启动脚本的 Kit 参数，将 `ISAAC_SIGNAL_PORT` 的值传给 `--/exts/omni.kit.livestream.app/primaryStream/signalPort`，将 `ISAAC_MEDIA_PORT` 的值传给 `--/exts/omni.kit.livestream.app/primaryStream/streamPort`。

省略 `ui` 或将其设为 `scene` 时，只串流场景。串流启动脚本（`runheadless-host-config.sh`）直接启动 Kit，在 `scene` 模式下传入 `--/app/window/hideUi=true`，在 `ui` 模式下传入 `--/app/window/hideUi=false`。Python 的 `SimulationApp` 驱动程序在 `scene` 模式下将 `hide_ui` 设为 `True`，在 `ui` 模式下设为 `False`。 [NVIDIA SimulationApp 配置说明](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/py/source/extensions/isaacsim.simulation_app/docs/index.html#isaacsim.simulation_app.SimulationApp.DEFAULT_LAUNCHER_CONFIG)

要使用 Newton，请在启动串流容器前，在 `config/host.yaml` 中设置顶层的 `physics_engine`（放在 `livestream:` 下的设置会被忽略）。

```yaml
physics_engine: newton
```

省略此设置或将其设为 `physx` 即使用 PhysX。选择 `newton` 也会启用 Kit 扩展 `isaacsim.physics.newton`。
使用无头容器或直接运行脚本时会跳过串流的 post-run hook，请在运行环境中将环境变量 `ISAAC_PHYSICS_ENGINE` 设为 `physx` 或 `newton`。

运行[驱动程序 GPU 测试](../test/integration/pytest/test_driver_joint_motion.py)，验证所选引擎已实际启用，且 Jetbot 的两个车轮均响应驱动指令。

要指定 viewer 镜像，请在启动串流容器时设置环境变量 `OWV_IMAGE`。局域网观看需要在客户端与服务器之间放行 viewer 的 HTTP 端口、WebRTC 信令（TCP）和协商的媒体端口（UDP）。

## 驱动程序配置

driver 一节的 Python 命令在开发容器内执行。

自定义 `IsaacDriver` 时，将 `USD` 设为容器内的场景路径，再调用 `run()`。需要在开始播放后初始化时可重写 `setup(stage)`，通过 `main()` 自定义更新循环，并在循环返回后用 `shutdown()` 释放资源。

`IsaacDriver` 启动时默认只启用 `isaacsim.core.nodes`。要接入 ROS 2，将 `ISAAC_IO_PLUGIN` 设为外部插件的 `module:function`，并通过 `ISAAC_KIT_EXTRA_ARGS` 启用插件所需的 Kit 扩展。在 sim_asset TOML 中定义传感器，由 asset_converter 写入场景加载的机器人或物体 USD。

驱动程序使用 `build_scene` 从 YAML 创建场景时，可在 `robot` 或 `objects` 的条目下用 `variant` 指定 USD 变体集名称与选项的映射。以 Robotiq 2F-85 夹爪为例，`variant: {Physics: Physx_Loop}` 会在引用资产时选用 `Physx_Loop`。如果 USD 未定义该变体集或选项，`build_scene` 会抛出 `ValueError`，列出 prim 路径、YAML 键和可用选项。

### 额外 Kit 参数（`ISAAC_KIT_EXTRA_ARGS`）

`IsaacDriver.run` 会读取 `ISAAC_KIT_EXTRA_ARGS`，按空白切开后接在启动 Kit 的现有参数（内置 boot 参数）之后。未设置、空字符串或只有空白时行为不变。只有 `IsaacDriver` 会读这个变量；`script/standalone_livestream_smoke.py` 不支持。

```bash
export ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1'
/isaac-sim/python.sh my_driver.py
# 或写成同一行：
ISAAC_KIT_EXTRA_ARGS='--/app/isaac_test/marker=1' /isaac-sim/python.sh my_driver.py
```

### 供构建使用的插件源码安装工具

使用 Python 3.11 及以上版本和 Git，将 TOML 测试配置及新的或空的目标目录传给脚本。下例将标签 `v1.0` 的内容安装到 `/opt/isaac/plugins/camera`。

```toml
[plugins]
"example/camera" = { version = "v1.0" }
```

```sh
python3 script/docker/install_plugins.py fixture.toml /opt/isaac/plugins
```

每个键可使用 GitHub 的 `owner/repo` 简写、HTTPS 或本地 `file://` 仓库地址。各仓库的目录名须不同，并须指定确切的 Git 标签。`[plugins]` 缺省或为空时不安装任何插件。缺少版本、找不到标签或下载失败时，脚本会指出插件并以非零状态退出，整批插件都不会写入目标目录。镜像构建接入有待 base#2021。

### 启动插件（`ISAAC_IO_PLUGIN`）

`IsaacDriver.run` 会读取 `ISAAC_IO_PLUGIN`（`module:function`）。在 stage 建好之后、timeline play 之前，import 该 module 并调用一次 `function(stage, robot_prim, config)`。`config` 是 opaque dict（目前含 `usd_path` 与 `robot_prim`，即 stage 的 default prim 路径）。未设置或空字符串时不调用，也不 import 任何 ROS 模块。格式错误、module 无法 import、找不到 function，各自在启动时失败并指出原因。只有 `IsaacDriver.run` 支持；`script/standalone_livestream_smoke.py` 不支持。

```bash
export ISAAC_IO_PLUGIN='my_pkg.io:setup_io'
/isaac-sim/python.sh my_driver.py
# 或写成同一行：
ISAAC_IO_PLUGIN='my_pkg.io:setup_io' /isaac-sim/python.sh my_driver.py
```

基础仓库已移除 ROS 2 应用模板。原始 Python、C++ 软件包及接手讨论见[下游跟踪单](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18)。

### Python 输出 API（isaac#365）

`isaac_devkit.output.setup_output` 始终通过 Python callback 传递仿真数据，不经 ROS，也不读取环境变量来选择输出方式。类型：`rgb`（uint8 `(H, W, 3)`）、`depth`（float32 `(H, W)`）、`joint_state`（`names` / `positions` / `velocities` / `efforts`）、`imu`（`lin_acc` / `ang_vel` / `orientation`，顺序 `w, x, y, z`）、`lidar_3d`（C 连续的 float32 `(N, 3)` 数组，每行是一组以米为单位的 XYZ 坐标）、`lidar_2d`（`ranges` 为距离，单位为米，`angles` 为角度，单位为弧度，两者均为长度为 N 的 float32 向量，按 USD 激光雷达配置的固定网格以角度递增排列。无回波格填 `-1`，同格保留最后一条 GMO 回波）。只有已注册 consumer 的类型才会做 GPU 到 CPU 复制。`isaac_ros_io` 通过 `ISAAC_IO_PLUGIN` 提供 ROS 输出。
RGB、深度、2D 和 3D 激光雷达的 callback 各自只交付同一个样本一次。渲染后若只执行物理步进，这些 callback 会等到有新样本才再次触发。

深度值按官方 API 的返回值原样传递。没有物体的像素值为 `+inf`（请用 `np.isfinite` 判断有效深度，不要用 `== 0`）。

每个回调都带有 `stamp`（模拟秒数，`float`）、`physics_step`（`int`）和 `stamp_estimated`（`bool`）。IMU 和关节状态使用传感器报告的时间与步号（`stamp_estimated=False`）。在默认的 `SimulationApp.update()` 循环中，RGB 和深度相机从读取时刻回推两个物理步，RTX 激光雷达每次读到新扫描时回推五步。时间差按配置的物理步长换算为秒。两者均标记为 `stamp_estimated=True`，估算误差随主机和驱动循环而异。相机和激光雷达跳过重复样本，hub 分别发送各传感器的读数。[时间测量与上游 API 需求](https://github.com/isaac-sim/IsaacSim/issues/960)。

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

每步开销的测量方法与复现步骤见 [OutputHub benchmark 交接记录](https://github.com/ycpss91255-lab/isaac_physics_test/issues/37)。

## Cache 路径

Kit 将运行状态写入 `${WS_PATH}/isaac-sim/`。请在 `.env.generated` 确认 `WS_PATH`。独立 clone 会挂载 checkout，如果上层有 `*_ws` 目录，检测到的工作区可能是该目录。

| Host | Container | 用途 |
|------|-----------|------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data（`user.config.json`、pipapi envs）|
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `~/.cache/ov` | Omniverse cache（主要是 shader 编译产物）|
| `isaac-sim/ov/data` | `~/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `~/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `~/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `~/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `~/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `~/Documents` | User Documents（USD scenes 等）|

自托管 GPU 作业在 runner 容器内执行 setup，容器的软件包数据库无法反映 Docker 主机是否安装了 NVIDIA Container Toolkit。每个作业都会先在当前检出目录的 `setup.local.toml` 中将 `deploy.gpu_mode` 设为 `force`，使生成的 Compose 配置请求 GPU 设备。

自托管 GPU CI 会为每次运行挂载独立的 Kit 和 CUDA 计算缓存。Runner 优先使用 `ISAAC_CI_CACHE_ROOT` 指定的目录，未指定时使用 `$RUNNER_TEMP/isaac-ci-cache`，若 `RUNNER_TEMP` 也未设置，则使用 `$HOME/isaac-ci-cache`。GitHub Actions 会在作业之间清空 `RUNNER_TEMP`，因此默认缓存仅在单个作业内有效。

缓存种子保存在缓存根目录下的 `<key>/seed`。缓存键由 Dockerfile 的 `BASE_IMAGE` 标签（可用 `ISAAC_CI_CACHE_KEY` 覆盖）和 NVIDIA 驱动版本组成，无法获取驱动版本时使用 `nodriver`。

常规作业会将种子复制到同级的 `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>`。作业成功时加锁并替换种子，失败或取消时丢弃副本。发布标签、手动勾选 **final_acceptance** 或设置 `ISAAC_CI_COLD_CACHE=1` 都会使用空缓存，结束后直接丢弃。Runner 会清理超过一天的残留运行目录，并保留最近使用的两组缓存键。

推送 RC 标签（`vX.Y.Z-rcN`）或补丁标签（`vX.Y.Z`，Z > 0）会执行所有 CI 分组，并将 `ISAAC_CI_COLD_CACHE=1` 传给 GPU 作业。`gate` 中每个作业都须成功，包括 `stream-visual-e2e`；缺少结果或跳过作业都会阻止发布。

`stream-visual-e2e` 在成功或失败时都会上传证据。发布前，发布作业下载本次运行的产物，核对其中记录的提交 SHA 与运行 ID（尝试次数以产物记录为准，因此只重跑失败的发布作业也能通过），并使用保存的视频帧及最后一个通过的 WebRTC 样本重新检查红色方块。

Pull request 与合并队列不执行 GPU 作业，`gate` 在这些事件只判定 hosted 作业，并逐项列出 GPU 作业为依策略跳过。推送到 main 与版本标签会执行 GPU 作业，`gate` 要求它们成功。修改到 GPU 路径的 PR 须附上本机 GPU 实跑结果（isaac#858）。

当 `isaac-sim/documents/Kit/shared/screenshots` 尚不存在时，Kit 会以 mode 000 创建它。`init_isaac_dirs.sh` 会预先以 0755 创建，并修复已是 mode 000 的目录。

容器不回报 health status（`HEALTHCHECK NONE`）。NGC base image 的 check 会在 Kit log 里 grep `App is loaded`，但这些容器按设计是没有 Kit 的 idle 状态，所以每一个都会被标成 `unhealthy`。

首次 headless 启动需 1–3 分钟编译 shader；之后启动 cache hit `< 30 秒`。

## 容器 User

容器以对齐 host UID 的非 root user 跑（`USER_NAME` 从 `.env.generated` 读取，默认 UID 1000）。该 user 以数字 gid 加进 base image 官方账号（从其 `USER` 探测，不写死）的 group，可读取 `/isaac-sim/*`（mode `0750`）。该组可写入 MJCF 导入器与 UI 的 `data` 目录，以及导入器的 `data/mjcf`，让 UI 能在输入 XML 旁导出 USD。通过 `~/work`（mount 到 host `${WS_PATH}`）写的文件保留 host 端 owner，无需 `chown`。

交互式 Bash 会通过上游配置加载 `~/.bashrc.d/*.sh`。旧 ROS 工作区的 `swc` 命令已移除。

## 容器权限

默认配置仅授予无界面模拟和实时串流所需的最低权限。如果 GUI 或特殊设备需要额外权限，请从以下示例中选取所需的配置，添加到 `setup.local.toml`。如果只需开放单个设备，请将 `/dev:/dev` 改为该设备的路径映射，例如 `/dev/video0:/dev/video0`。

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

Setup 默认通过 `ACCEPT_EULA=Y` 接受许可条款。遥测需要单独同意。如需加入，请在 `setup.toml` 的 `[environment]` 中添加 `env_2 = "PRIVACY_CONSENT=Y"`，运行 `./script/setup.sh apply` 后再启动新容器。[NVIDIA 容器环境变量](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html#environment-variables)

## 将候选版升为正式版

发布主版本或次版本（`vX.Y.0`）时，CI 会比较正式标签与同版本编号最大的 `vX.Y.0-rcN`。只有两者的 Git tree 相同，且该 RC 标签与提交最近一次 push 的 `main.yaml` 运行成功，才会发布。正式版跳过测试与镜像构建。本地可先获取所有标签，使用具有 Actions 读取权限的身份登录 `gh`，再运行 `script/ci/check_release_tree.sh v1.2.0`，将版本号替换为要发布的版本。

创建正式版的 GitHub Release 前，发布作业从该 RC 的运行下载串流画面证据，并按 RC 的提交与运行编号重新验证（尝试次数以产物记录为准，因此只重跑 RC 的发布作业也能通过）。产物缺失或过期都会阻止发布。

发布正式版前，请按[候选版与补丁版本检查项](test/TEST.md#rc-and-patch-release-checks-673)确认 RC 的 CI 结果。

## 测试命令

要在测试镜像中单独运行一组 Bats，可执行 `bats --filter-tags core /smoke_test/`，将 `core` 换成目标组名。

[GUI 测试镜像](../test/gui/Dockerfile) 基于当前检出版本的 `gui` 镜像安装 Xvfb。运行时测试使用支持 GLX 的 Xvfb 触发 Cube 菜单操作，并确认 USD stage 中新增了 Cube。参见[本地测试命令](test/TEST.md#gui-runtime-428)。

运行 hosted core 测试前，可用 `export FORBIDDEN_NAMES` 传入以逗号分隔的名称列表，扫描 Git 跟踪的文件。未设置时，扫描程序会显示 `SKIPPED`，测试继续运行。
