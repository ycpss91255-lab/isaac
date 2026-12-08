# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

可复用的 NVIDIA Isaac Sim 6.2.0 基础仓库，提供基于 [`ycpss91255-lab/base`](https://github.com/ycpss91255-lab/base) 构建的 Docker 开发环境。

下游项目将本仓库固定为 Git 子模块，从 [framework/isaac_devkit/](../framework/isaac_devkit/) 导入共享 Python 框架。请用 `from isaac_devkit.driver import IsaacDriver` 导入驱动类。[src/](../src/README.md) 提供驱动脚本，位于下游框架契约之外。

场景生成与 articulation drive 默认值使用 Isaac Sim Core Experimental（`isaacsim.core.experimental`）。资产物理参数在 sim_asset 中配置，由 asset_converter 写入 USD。`IsaacDriver` 通过 `isaacsim.SimulationApp` 启动 Kit。下游应用节点（CoreSAM、AGV bring-up）以及给 Noetic interop 用的 ROS 1 / ROS 2 bridge 放在相邻的 docker folder。

## 前置需求

- NVIDIA Linux x86_64 驱动程序 `595.58.03`（NVIDIA 验证 Isaac Sim 6.2.0 的版本）。[官方要求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同级），VRAM `>= 16 GB`
- Docker + nvidia-container-toolkit
- 约 50 GB 空闲空间。运行镜像约 21 GB，包含 20.7 GB 的 NGC 基础镜像。各 stage 共享镜像层。请预留 BuildKit 空间，以及首次启动后的 5–10 GB 缓存。

NGC image（`nvcr.io/nvidia/isaac-sim:6.2.0.1`，即 6.2.0 GA build；为何不用 `:6.2.0` 见 `Dockerfile` `BASE_IMAGE` 注释）公开可拉，无需 `docker login nvcr.io`。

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

## Quick Start

从刚 clone 下来的 repo 开始，先在 repo root 跑这两个首次步骤：

```bash
./script/checkout_identity.sh isolate   # 首次必跑，让这个 checkout 有自己的 image tag 与 compose project
./script/init_isaac_dirs.sh             # 首次必跑，会执行 ./script/setup.sh apply，并建好 10 个 host-owned cache 目录
```

> cache 目录必须在容器 mount 之**前**就存在且 owner 是你。否则 docker daemon 会以 **root** 身份创建它们，Kit 就无法写入自己的 cache。`init_isaac_dirs.sh` 负责创建这些目录，pre-run hook 也会在每次 `just docker run` 之前再跑一次。如果目录已经是 root 所有，脚本会停下来并打印 `chown` 修复指令。
>
> `just docker run -t <stage>` 会合并 `setup.toml` 和 `setup.local.toml`，检查顶层及所选 stage 的绑定挂载。如果缺少挂载源，命令会列出路径并在启动容器前中止。如果源路径是 `./models` 这样的目录，请在仓库根目录运行 `mkdir -p ./models`。如果挂载的是文件，请将文件放到源路径。

接着**只选一条**路径。各 stage 相互独立：只 build 你要跑的那个 stage。走 headless 路径之前**不需要**先 build devel。

| 你想要 | Build | Run |
|---|---|---|
| 运行无界面场景 | `just docker build -t headless` | `just docker run -t headless -d`，接着看下方「Headless：启动 Isaac 并跑一个场景」 |
| 一个用来开发的交互 shell | `just docker build`（devel） | `just docker run` |
| 通过 WebRTC 看仿真画面 | `just docker build -t stream` | `just docker run -t stream -d`，接着看「连接 WebRTC livestream」 |

首次构建会下载 20.7 GB 的 NGC 基础镜像，所需时间取决于网络速度。后续构建可跨 stage 复用缓存层。

Production stage（两个 stage 启动后都 idle — driver 脚本用 exec 送进运行中的 container）：

```bash
just docker run -t headless -d                             # pure sim, no streaming (ISAAC_LIVESTREAM=0)
just docker run -t stream -d                               # sim + WebRTC streaming (ISAAC_LIVESTREAM=2)
just docker exec -t stream /isaac-sim/python.sh <script>   # run a driver script
```

> Stage 树：`devel-base` -> `devel`（共用层：isaac 程序与共用设置）-> `gui` / `stream` / `headless`。只有 `gui` service 挂载 X11（`setup.toml` 的 `["stage:gui"] "gui.mode" = "force"`；顶层 `[gui]` 设为 `mode = "off"`，所以 `devel` 与其他 stage 都不挂载）：`just docker run -t gui`。两个 stage 透过 [base #215](https://github.com/ycpss91255-lab/base/issues/215) auto-emit 为 profile-gated compose service：`headless`（pure sim，`ISAAC_LIVESTREAM=0`）、`stream`（sim + WebRTC，`ISAAC_LIVESTREAM=2`）。两者启动后都 `CMD ["sleep","infinity"]` idle（没有 `runheadless.sh -v` ENTRYPOINT）— container 持续存活，由你用 `just docker exec -t <stage> <cmd>` 把 driver 脚本（`/isaac-sim/python.sh <driver.py>`，读 `ISAAC_LIVESTREAM=2` 开 stream）或一次性 `/usr/local/bin/runheadless-host-config.sh` 送进去；streaming 起来后 web-viewer 连 `:5173`。使用 `just docker run -t <stage> -d` 启动。

### Headless：启动 Isaac 并跑一个场景

先启动 headless 容器，之后就能在同一个容器中运行场景。

```bash
just docker build -t headless
just docker run -t headless -d
```

在项目根目录运行 `just --list --list-submodules`，即可查看 `run scene` 的参数和说明。

在主机上运行 `just run scene <usd>`，传入容器内可读取的 USD 路径。相对路径从项目根目录（`~/work`）算起。默认 driver 会打开 USD、播放时间轴，并持续更新直到退出。要自定义行为，可以传入定义了一个 `IsaacDriver` 子类的 Python 文件。如果该类设置了 `USD`，会优先使用该路径。

```bash
just run scene "models/my robot.usd"
just run scene "models/my robot.usd" --driver "drivers/my driver.py"
```

需要 ROS I/O 时，在容器环境中设置 `ISAAC_IO_PLUGIN=module:function`。driver 会在开始播放前调用插件。未设置或值为空时，默认 driver 不会加载 ROS 模块。

要在 RViz 中查看 D455 彩色和深度图像，请按机器人的 ROS bring-up 设置话题和固定坐标系。 [原配置与交接记录](https://github.com/ycpss91255-lab/isaac_ros_io/issues/20)

如需运行独立的 Python 示例，请从 [Isaac Sim 官方示例](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/introduction/examples.html#standalone-examples)中选择可在 headless 模式下运行的脚本。将 `path/to/your_scene.py` 换成容器内的脚本路径。相对路径从项目根目录（`~/work`）算起。

```bash
./script/exec.sh -t headless bash -c \
  'echo $$ > /tmp/isaac-driver.pid; exec /isaac-sim/python.sh path/to/your_scene.py'

just docker stop
```

Kit 会把 session log 写到 host 端的 `isaac-sim/kit/logs/Kit/<app>/<version>/kit_<timestamp>.log`。追最新一份：

```bash
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"
```

对容器跑 `docker logs` 只会看到它 idle 的 main process（`sleep infinity`），看不到你 exec 进去的脚本。

> 带引号 `bash -c '...'` 的指令改走 `./script/exec.sh`，不走 `just docker exec`。在 base v0.42.0 中，`just` recipe 会重新切分参数，导致带引号的指令以及任何 `>` 都在 host 上执行。base 已在 v0.43.0-rc5 修正（base PR #1298），而本 repo 仍 pin 在 v0.42.0（#297）。

### 可以忽略的启动警告

Kit 每次启动都会打印几种不影响运行的警告：

- `OmniHub: ... Hub encountered error. Trying to reconnect to Hub. retry_reason="Hub failed to launch: ..."`，前 2 秒大约 40 行。OmniHub 是 Nucleus asset 的可选本地 cache 服务。它的 helper（`/usr/local/bin/hub`）在 container 内以 `Permission denied` 退出，所以 Kit 直接加载 asset。
- `Extensions config 'extension.toml' doesn't exist '/home/<user>/work/<dir>'`，repo 每个顶层目录一行（约 15 行）。这来自本修正之前 build 的 image：experience 文件的 `extsUser` extension 目录不在 image 里，container user 又无法创建它，Kit 就改去工作目录找 extension。现在 image 会创建这个目录。如果还看到这些警告，用 `just docker build -t <stage>` 重新 build 该 stage。

### 停止 driver 脚本

在互动式 `just docker exec` 中按 Ctrl+C 会送到脚本，脚本的 SIGINT handler 随即关闭 Kit。但如果 exec client 不是 TTY，或者 client 被杀掉（关掉 terminal、`timeout`、CI），信号就到不了脚本，**Kit 会继续在容器里运行**。要可靠地停止，请在启动脚本时记录 PID，如上面范例用 `echo $$ > /tmp/isaac-driver.pid` 那样。然后对该进程的子进程（即 `python.sh` 启动的 Python）送 SIGINT：

```bash
./script/exec.sh -t headless bash -c 'pkill -INT -P "$(cat /tmp/isaac-driver.pid)"'
```

每个容器都有自己的 PID 命名空间，因此在容器里运行的 `pkill` 只能看到该容器里的进程。不要直接用 `pkill -f <script>`，因为这个 pattern 仍可能匹配到同一容器里的其他进程。若要全部停掉，用 `just docker stop` 移除这个 checkout 的容器，里面运行的 Kit 也会一起停止。

### 每个 checkout 一个 image 与一个 compose project

以前同一台 host 上这个 repo 的每个 checkout 都会解析出同一个 image tag（`<hub>/isaac:<stage>`）与同一个 compose project（`<hub>-isaac`）。结果 `just docker build` 会 prune 掉别的 checkout build 的 image，`just docker stop` / `run` 会移除别的 checkout 的 container（上游：[base#1550](https://github.com/ycpss91255-lab/base/issues/1550)、[base#1551](https://github.com/ycpss91255-lab/base/issues/1551)、[base#1552](https://github.com/ycpss91255-lab/base/issues/1552)）。在 base 修好之前：

- `./script/checkout_identity.sh isolate` 会把 `[[image.rules]] rule = "string:isaac-<dir>-<hash>"` (and `[project] name`) 写进 gitignored 的 `setup.local.toml`。image tag、compose project 与 container 名称都跟着它走。`./script/checkout_identity.sh show` 会打印这个 checkout 解析出的名称。 运行 `./script/checkout_identity.sh --help` 可列出各子命令及其参数。
- pre build / run / stop hook 会拒绝对共用名称操作。`ISAAC_ALLOW_SHARED_IDENTITY=1` 可以跳过；CI 的 build 步骤就是这样用。
- `just docker run` 不会重新 build 已存在的 image（base#1552）。pull 新变更后，先 `just docker build -t <stage>` 再 `just docker run -t <stage>`。
- 磁盘占用：每个会 build 的 checkout 或 worktree 都有自己的 image tag（`<hub>/isaac-<dir>-<hash>:<stage>`）。`docker images` 显示每个 stage tag 名义上约 21 GB。因为有共享层，移除 tag 时实际回收的空间较少。删掉 checkout 目录后，image 仍留在 Docker daemon。
- 清理已删除的 checkout：从 `./script/checkout_identity.sh show`（删目录前执行；需要 `.env.generated`）或 `docker images` 获取 `isaac-<dir>-<hash>` 名称。自定义的 `PROJECT_NAME` 可能与 `<hub>-<slug>` 不同。请在标签输出中找到已删除 checkout 的 image，复制同一行的 project 名称。

  ```bash
  SLUG='isaac-<dir>-<hash>'   # 完整名称，例如取自 "image: <hub>/<SLUG>:<stage>"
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

### 运行多个 instance

本 repo 默认每个 checkout 只运行一个 instance，这是有意的设计。原先在同一 checkout 内管理多个 instance 的机制已移除（[ADR-0019](../src/doc/adr/0019-remove-same-repo-multi-instance.md)）。要运行 N 个 instance，请通过 multi_run 用本 repo 的 `compose.yaml` 启动 N 次。设计记录见 [multi_run#15](https://github.com/ycpss91255-lab/multi_run/issues/15)。

- 用 `-p <name>` 为每个 instance 指定不同的 compose project 名称，这样 `just docker stop` 只会停止自己的 instance，启动时也不会接管上次遗留的 instance。
- 每个 instance 都必须有独立的 `isaac-sim/` 缓存和数据目录树。共享可写的缓存目录会损坏正在运行的 instance 的 Kit 缓存，而且不会出现警告。详见 [Cache 路径](#cache-路径)。
- 并行运行 headless instance 无需覆盖端口配置。只有串流时才需要覆盖。

实际能运行多少个 instance 取决于可用显存。在一张 32607 MiB 的显卡上实测，每个运行中的 Isaac instance 约占 3.9 GiB，可同时运行 6–7 个。将显卡的可用显存换算成 GiB 再除以 3.9，即可估算数量。多个 instance 共享 GPU 算力，因此每个都运行得更慢。

## 挂载本地 USD 模型

挂载存放 USD 模型的目录，例如 [sim_asset](https://github.com/ycpss91255-lab/sim_asset) 或 `asset_converter` 的输出目录。场景 YAML 中的相对模型路径会按 `MODEL_PATH` 从左到右依次在容器内的目录中查找。
请将场景 YAML 放在自己的项目中，并将 `robot.model` 设为机器人 USD 相对于 `MODEL_PATH` 中某个目录的路径。

如果场景 YAML 设置了 `environment.ground_plane: true`，请在 `environment.ground_overrides.usd_path` 中填写地面的 USD 路径。例如，可以转换 `sim_asset` 的 `env/room/ground` 模型，再填入导出的 USD 路径。省略路径会引发 `ValueError`。请移除旧的 `ground_overrides.size` 设置，改在资产中定义尺寸。

如需验证 USD 资产，请使用 Isaac Sim 官方的 [Asset Validation](https://docs.isaacsim.omniverse.nvidia.com/latest/robot_setup/asset_validation.html) 工具。

1. 如果已有 `setup.local.toml`，请合并示例中的 `environment.env_10` 和挂载项，保留 checkout 标识和其他挂载。首次创建文件时运行 `cp setup.isaac_sample.toml setup.local.toml`。
2. 将模型挂载的 `source` 改为模型所在的目录。只读挂载的目标保持为 `/home/${USER_NAME}/models/sim_asset`，让场景在每台机器上都能解析相同的路径。如果添加模型挂载，请将对应的容器内路径加入 `MODEL_PATH`，并用冒号分隔。
3. 运行 `just docker run -t headless -d` 启动容器。

Base 应用本地配置时会替换整个 `[[volumes]]` 列表。请在本地配置文件中保留 `setup.toml` 的所有挂载，并在项目添加挂载时同步更新。 `just docker run` 会在启动容器前列出缺少的来源与目标配对，发出警告后继续启动。未声明挂载列表的本地配置会继承项目挂载。

## 连接 WebRTC livestream

Isaac Sim 6.2.0 用 NVCF（`omni.services.livestream.nvcf`）livestream 协议。可以用桌面 client 或浏览器 viewer 连接：

1. 从 [NVIDIA 文档 — manual livestream clients](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/manual_livestream_clients.html) 下载 **Isaac Sim WebRTC Streaming Client**。请使用 NVIDIA 文档在该处列出、对应你 Isaac Sim 版本的 client 版本。
2. `stream` 运行时，启动 client，输入 Server: `<server-ip>`（同机用 `localhost`，远端用 server 的 LAN IP）。**不要加 `:8011` 或任何 port 后缀** — client 自己会选 signaling / data port；加 port 后缀会走错 path、看到黑画面。
3. 按 Connect。首次 shader compile 需 1–3 分钟 viewport 才会出画面。

### Browser-based viewer (omniverse_web_viewer)

[`omniverse_web_viewer`](https://github.com/ycpss91255-lab/omniverse_web_viewer) repo 提供浏览器 client，以 sidecar 容器运行。如果本机没有固定版本的镜像 `ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0`，post-run hook 会自动拉取。

首次配置时请复制主机示例。默认的环回地址可供本机浏览器连接。要远程观看，请将 `network.public_ip` 设为客户端可以访问的地址。

```bash
cp config/host.yaml.example config/host.yaml

# 启动 idle stream 容器 + host.yaml + web-viewer。
# post-run hook（base #440）把 host.yaml copy 进去并启动 viewer。
just docker run -t stream -d

# 把 Isaac Sim 启进容器 -- 一个明确的步骤（run = infra，
# exec = workload）。可以跑 driver script：
just docker exec -t stream /isaac-sim/python.sh <driver.py>
# ...或者，no-driver 快速 stream，用 livestream wrapper：
#   just docker exec -t stream /usr/local/bin/runheadless-host-config.sh

# Watch Isaac Sim load: Kit's session log on the host (docker logs only
# shows the container's idle main process)
tail -f "$(ls -t isaac-sim/kit/logs/Kit/*/*/kit_*.log | head -1)"

# 打开 Chrome -> http://<host-ip>:5173
# 直接进入实时串流（stream-only 自动启动，不显示 UI Option 选择界面）

# 停掉所有东西（post-stop hook 会移除 web-viewer）
just docker stop
```

`config/host.yaml` 是每台主机独立的配置文件，由 Git 忽略，并挂载到两个容器。web-viewer 的入口脚本使用 `network.public_ip` 设置 `SIGNALING_SERVER`。Isaac 端的 `runheadless-host-config.sh` 通过 Kit 参数 `--/exts/omni.kit.livestream.app/primaryStream/publicIp` 传入该地址。当 `ISAAC_LIVESTREAM` 为 `1` 或 `2` 时，Python 的 `IsaacDriver` 也会设置此参数。对于驱动程序，`PUBLIC_IP` 可覆盖文件中的值，而在 `ISAAC_KIT_EXTRA_ARGS` 中手动指定的地址优先于两者。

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

省略 `ui` 或将其设为 `scene` 时，只串流场景。串流启动脚本（`runheadless-host-config.sh`）直接启动 Kit，在 `scene` 模式下传入 `--/app/window/hideUi=true`，在 `ui` 模式下传入 `--/app/window/hideUi=false`。Python 的 `SimulationApp` 驱动程序在 `scene` 模式下将 `hide_ui` 设为 `True`，在 `ui` 模式下设为 `False`。 [NVIDIA SimulationApp 配置说明](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/py/source/extensions/isaacsim.simulation_app/docs/index.html#isaacsim.simulation_app.SimulationApp.DEFAULT_LAUNCHER_CONFIG)

要使用 Newton，请在启动串流容器前，在 `config/host.yaml` 中设置顶层的 `physics_engine`（放在 `livestream:` 下的设置会被忽略）。

```yaml
physics_engine: newton
```

省略此设置或将其设为 `physx` 即使用 PhysX。选择 `newton` 也会启用 Kit 扩展 `isaacsim.physics.newton`。
使用无头容器或直接运行脚本时会跳过串流的 post-run hook，请在运行环境中将环境变量 `ISAAC_PHYSICS_ENGINE` 设为 `physx` 或 `newton`。

运行[双引擎 GPU 测试](test/TEST.md#same-usd-on-physx-and-newton-420)，即可用同一份 NVIDIA Cartpole USD 检查十秒仿真期间的关节运动。每个引擎的测试各输出一条标记为 `[REFERENCE_PHYSICS]` 的本次测量 JSON 记录。

如需切换 viewer 版本，请在运行 `just docker run -t stream -d` 时，在环境变量或 `.env` 中设置 `OWV_IMAGE=ghcr.io/ycpss91255-lab/omniverse_web_viewer:<tag>`。

要求：Chrome 或 Chromium（Firefox 不兼容）。每个运行中的 Isaac Sim 只能有一个交互式 client。

注意：

- streaming kit app 同时 listen 在 `8011`（NVCF signaling，FastAPI/uvicorn）、`49100`（self-host WebRTC）与 `8211`（kit API / streaming viewer）。WebRTC Streaming Client 会自己选对的，**不要写 port**
- **同时只能一个 client 连**（NVIDIA 限制）。第二个连接会被拒绝
- `setup.toml` 的 `[network]` 设为 `mode = "host"`，容器内 listen 的 port = host 的 port。Host 防火墙要放行 `8011/tcp` 跟 `49100/tcp`（`sudo ufw allow 8011/tcp && sudo ufw allow 49100/tcp`）
- `setup.toml` 的 `[deploy]` 设有 `gpu_capabilities = "all"`，其中包含 `video` — 否则 nvidia-container-runtime 不 mount NVENC libs（`libnvidia-encode.so` / `libnvcuvid.so`），server 连得上但画面 encode 不出来 → 黑画面。
- Server 端确认 listener：`ss -tln | grep -E ':8011|:49100'` 应看到两个 `LISTEN`

## 驱动程序配置

`IsaacDriver` 启动时默认只启用 `isaacsim.core.nodes`。要接入 ROS 2，将 `ISAAC_IO_PLUGIN` 设为外部插件的 `module:function`，并通过 `ISAAC_KIT_EXTRA_ARGS` 启用插件所需的 Kit 扩展。在 sim_asset TOML 中定义传感器，由 asset_converter 写入场景加载的机器人或物体 USD。

驱动程序使用 `build_scene` 从 YAML 创建场景时，可在 `robot` 或 `objects` 的条目下用 `variant` 指定 USD 变体集名称与选项的映射。以 Robotiq 2F-85 夹爪为例，`variant: {Physics: Physx_Loop}` 会在引用资产时选用 `Physx_Loop`。如果 USD 未定义该变体集或选项，`build_scene` 会抛出 `ValueError`，列出 prim 路径、YAML 键和可用选项。

### 额外 Kit 参数（`ISAAC_KIT_EXTRA_ARGS`）

`IsaacDriver.run` 会读取 `ISAAC_KIT_EXTRA_ARGS`，按空白切开后接在启动 Kit 的现有参数（内置 boot 参数）之后。未设置、空字符串或只有空白时行为不变。只有 `IsaacDriver` 会读这个变量；`src/script/` 下的脚本不支持。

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

`IsaacDriver.run` 会读取 `ISAAC_IO_PLUGIN`（`module:function`）。在 stage 建好之后、timeline play 之前，import 该 module 并调用一次 `function(stage, robot_prim, config)`。`config` 是 opaque dict（目前含 `usd_path` 与 `robot_prim`，即 stage 的 default prim 路径）。未设置或空字符串时不调用，也不 import 任何 ROS 模块。格式错误、module 无法 import、找不到 function，各自在启动时失败并指出原因。只有 `IsaacDriver.run` 支持；`src/script/` 下的脚本不支持。

```bash
export ISAAC_IO_PLUGIN='my_pkg.io:setup_io'
/isaac-sim/python.sh my_driver.py
# 或写成同一行：
ISAAC_IO_PLUGIN='my_pkg.io:setup_io' /isaac-sim/python.sh my_driver.py
```

基础仓库已移除 ROS 2 应用模板。原始 Python、C++ 软件包及接手讨论见[下游跟踪单](https://github.com/ycpss91255-lab/isaac_ros_io/issues/18)。

### Python 输出 API（isaac#365）

`isaac_devkit.output.setup_output` 始终通过 Python callback 传递仿真数据，不经 ROS，也不读取环境变量来选择输出方式。类型：`rgb`（uint8 `(H, W, 3)`）、`depth`（float32 `(H, W)`）、`joint_state`（`names` / `positions` / `velocities` / `efforts`）、`imu`（`lin_acc` / `ang_vel` / `orientation`，顺序 `w, x, y, z`）、`lidar_3d`（C 连续的 float32 `(N, 3)` 数组，每行是一组以米为单位的 XYZ 坐标）、`lidar_2d`（`ranges` 为距离，单位为米，`angles` 为角度，单位为弧度，两者均为长度为 N 的 float32 向量，按 USD 激光雷达配置的固定网格以角度递增排列。无回波格填 `-1`，同格保留最后一条 GMO 回波）。只有已注册 consumer 的类型才会做 GPU 到 CPU 复制。`isaac_ros_io` 通过 `ISAAC_IO_PLUGIN` 提供 ROS 输出（ADR-0025 已被取代）。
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

所有 Isaac Sim runtime state 都持久化在 host 端的 `${WS_PATH}/isaac-sim/`。`WS_PATH` 解析为 repo root，所以就是你 checkout 里的 `isaac-sim/`。该目录已 gitignored，并由 `.dockerignore` 排除在 docker build context 之外：

| Host | Container | 用途 |
|------|-----------|------|
| `isaac-sim/kit/cache` | `/isaac-sim/kit/cache` | Kit framework cache |
| `isaac-sim/kit/data` | `/isaac-sim/kit/data` | Kit app data（`user.config.json`、pipapi envs）|
| `isaac-sim/kit/logs` | `/isaac-sim/kit/logs` | Kit app logs |
| `isaac-sim/ov/cache` | `/home/${USER_NAME}/.cache/ov` | Omniverse cache（主要是 shader 编译产物）|
| `isaac-sim/ov/data` | `/home/${USER_NAME}/.local/share/ov/data` | Omniverse data |
| `isaac-sim/ov/logs` | `/home/${USER_NAME}/.nvidia-omniverse/logs` | Omniverse logs |
| `isaac-sim/pip` | `/home/${USER_NAME}/.cache/pip` | pip cache |
| `isaac-sim/nvidia/glcache` | `/home/${USER_NAME}/.cache/nvidia/GLCache` | GL shader cache |
| `isaac-sim/nvidia/computecache` | `/home/${USER_NAME}/.nv/ComputeCache` | CUDA compute cache |
| `isaac-sim/documents` | `/home/${USER_NAME}/Documents` | User Documents（USD scenes 等）|

自托管 GPU CI 会为每次运行挂载独立的 Kit 和 CUDA 计算缓存。Runner 将缓存种子保存在 `${ISAAC_CI_CACHE_ROOT:-$HOME/isaac-ci-cache}/<key>/seed`。缓存键由 Dockerfile 的 `BASE_IMAGE` 标签（可用 `ISAAC_CI_CACHE_KEY` 覆盖）和 NVIDIA 驱动版本组成，无法获取驱动版本时使用 `nodriver`。

常规作业会将种子复制到同级的 `run-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>`。作业成功时加锁并替换种子，失败或取消时丢弃副本。发布标签、手动勾选 **final_acceptance** 或设置 `ISAAC_CI_COLD_CACHE=1` 都会使用空缓存，结束后直接丢弃。Runner 会清理超过一天的残留运行目录，并保留最近使用的两组缓存键。

推送 RC 标签（`vX.Y.Z-rcN`）或补丁标签（`vX.Y.Z`，Z > 0）会执行所有 CI 分组，并将 `ISAAC_CI_COLD_CACHE=1` 传给 GPU 作业。`gate` 中每个作业都须成功，包括 `stream-visual-e2e`；缺少结果或跳过作业都会阻止发布。

2026-05-21 以前的 layout（`cache/{kit,ov,pip,glcache,computecache}`、flat `logs/`、flat `data/`)会在升版后第一次跑 `./script/init_isaac_dirs.sh` 自动 migrate 到新的 namespaced path(issue #21 fix-A）。已累积的 shader / pip / compute cache 透过 mv 保留。

当 `isaac-sim/documents/Kit/shared/screenshots` 尚不存在时，Kit 会以 mode 000 创建它。`init_isaac_dirs.sh` 会预先以 0755 创建，并修复已是 mode 000 的目录。

容器不回报 health status（`HEALTHCHECK NONE`）。NGC base image 的 check 会在 Kit log 里 grep `App is loaded`，但这些容器按设计是没有 Kit 的 idle 状态，所以每一个都会被标成 `unhealthy`。

首次 headless 启动需 1–3 分钟编译 shader；之后启动 cache hit `< 30 秒`。

## 容器 User

容器以对齐 host UID 的非 root user 跑（`USER_NAME` 从 `.env` 读取，默认 UID 1000）。该 user 以数字 gid 加进 base image 官方账号（从其 `USER` 探测，不写死）的 group，可读取 `/isaac-sim/*`（mode `0750`）。该组可写入 MJCF 导入器与 UI 的 `data` 目录，以及导入器的 `data/mjcf`，让 UI 能在输入 XML 旁导出 USD。通过 `/home/${USER_NAME}/work`（mount 到 host `${WS_PATH}`）写的文件保留 host 端 owner，无需 `chown`。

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

`ACCEPT_EULA=Y` 与 `PRIVACY_CONSENT=Y` 通过 `setup.toml [environment]` 注入。注意：Isaac Sim 6.x 用 `OMNI_ENV_PRIVACY_CONSENT` 读取 privacy consent（此名称自 5.1 起采用，跟 5.1 之前的版本不同）；目前设的 `PRIVACY_CONSENT=Y` 无害但实际无作用，要 telemetry opt-in 请另设正确的变量。

## Smoke Tests

运行 `./script/test --changed` 会执行本地 lint 和受变更影响的 hosted pytest 组，每次都包含 docs。`./script/test --all` 会运行完整的 hosted 套件。变更范围以 `HEAD` 和 `origin/main` 的共同祖先对比工作树，包括未被忽略的新增路径。可用 `ISAAC_TEST_BASE` 指定其他基准。两种模式都需要 Docker。

每个克隆执行一次 `git config --local core.hooksPath .githooks` 即可启用 pre-push。钩子会在临时工作树中检查每个要推送的分支提交。现有分支以远程分支顶端为基准，新分支使用 `<remote>/main`，两者均可用 `ISAAC_TEST_BASE` 覆盖。lint 或测试失败即停止推送。

详见 [doc/test/TEST.md](test/TEST.md)。

手动运行 CI 时，可在 `groups` 中输入以逗号分隔的组别，例如 `gui,stream`。CI 会自动加入 `docs` 组。

每个测试只属于一个范围组别（`core`、`gui`、`stream`、`headless`、`docs`）：pytest 模块设置 `pytestmark = pytest.mark.<组别>`（用 `pytest -m <组别>` 只跑一组），bats spec 写 `# bats file_tags=<组别>`。没有组别的测试会让收集失败。`test/pytest-baseline.txt` 每组各有一个下限。各组数量见 TEST.md 的组别表。

要在测试镜像中单独运行一组 Bats，可执行 `bats --filter-tags core /smoke_test/`，将 `core` 换成目标组名。

GUI 运行时测试在 Docker 内使用带 GLX 的 Xvfb，触发 Cube 菜单操作并确认 USD stage 新增 Cube。参见[本地测试命令](test/TEST.md#gui-runtime-428)。

GUI 变更须附上场景已加载的截图或录屏，并注明运行命令、GPU 型号和驱动程序版本。详见[贡献指南](../CONTRIBUTING.md)。

`stream-smoke` GPU 作业会连接客户端，确认串流持续运行。`stream-visual-e2e` GPU 作业会验证 Chromium 持续收到能看到红色测试方块的视频帧。

`core-gpu-pythontests-asset` 作业依次运行 Isaac Sim 官方 `asset` 和 `deprecated` Python 测试，并将两份 JUnit 报告上传至 `official-tests-pythontests-asset` 制品。

各 Python 测试分组的默认运行时限为 `asset` 900 秒、`deprecated` 300 秒、`core` 2700 秒、`sensors` 4500 秒。各作业的分组时限之和加上用于构建和清理的 600 秒，不得超过该步骤的时限（asset 与 deprecated 共用 30 分钟，core 为 80 分钟，sensors 为 90 分钟）。设置 `BUCKET_TIMEOUT_SECONDS` 可为所有分组指定相同的秒数。分组超时时，作业会移除该分组的容器、记录失败，并继续运行其余分组。

`core-official-nativepython` 作业按 core 变更范围运行 NVIDIA 官方的 standalone Python 测试桶，以及 livestream 和 hello_world 示例。用例运行期间即可在 CI 日志中看到输出。测试桶中每个用例的默认超时时间为 1500 秒，执行步骤限时 55 分钟，整个作业限时 60 分钟。本机运行方式和产物请见 [TEST.md](test/TEST.md#official-isaac-sim-standalone-tests-437)。

Workflow 与 job 的命名规则见 [doc/workflow-naming.md](workflow-naming.md)，由 `script/ci/lint_workflow_names.py` 检查。

## Python 测试工具链（devel-test 阶段）

`devel-test` 阶段内置 `pytest`、`pyyaml`、`pytest-cov`，安装在 Isaac Sim 自带的 Python 环境（`/isaac-sim/python.sh`）里，让 consumer repos 可以在容器内跑 Python unit / integration test。runtime `devel` 阶段不装这些依赖，保持精简 — 测试工具只在 `devel-test` 才付出大小成本。

用法：

```bash
just docker build -t test                                                 # 构建 devel-test 阶段 (compose service `test`)
just docker run -t test -- /isaac-sim/python.sh -m pytest test/unit/
just docker run -t test -- /isaac-sim/python.sh -m pytest --cov=<pkg> test/
```

在主机的仓库根目录运行 `./test/assert_pytest_baseline.sh`，即可在 Docker 中按 `framework/pyproject.toml` 的排除规则测量 `isaac_devkit` 覆盖率。

运行 hosted core 测试前，可用 `export FORBIDDEN_NAMES` 传入以逗号分隔的名称列表，扫描 Git 跟踪的文件。未设置时，扫描程序会显示 `SKIPPED`，测试继续运行。

系统的 `python3` 无法安装这些套件（Isaac base image 的 PEP 668 拦截 `pip`）— 一律走 `/isaac-sim/python.sh -m pytest ...`，不要用 `pytest ...`。

GPU integration test（需要 Isaac Sim 真正启动，例如 headless 相机 prim 测试，#127）走 `test` compose service；该 service 的 NVIDIA GPU reservation 来自 `setup.toml` 的 `["stage:devel-test"]` override（`"deploy.gpu_mode" = "force"`，base #493）：

```bash
just docker run -t test -- /isaac-sim/python.sh -m pytest \
    test/integration/pytest/test_camera_headless.py
```

CI 的 `core-gpu-pythontests-core` 与 `core-gpu-pythontests-sensors` 作业并行运行 Isaac Sim 官方 `core` 和 `sensors` Python 测试。触发条件、产物和已知例外见[测试指南](test/TEST.md#official-isaac-sim-python-buckets-438-440)。

对 `test/integration/` 运行 pytest，即可执行 GPU 集成测试与 [无 ROS 验证](../test/integration/no_ros/README.md)。

`./test/assert_pytest_baseline.sh --gpu` 会单独检查 GPU 的 JUnit 报告。收集数须达到 `GPU_INTEGRATION_BASELINE`，至少一项通过，失败与错误数均须为零。

无头相机测试会检查 stdout 中的 `[BOOT OK]`、`[CAMERA PRIM]` 和 `[EXIT CLEAN]` 标记。Driver 成功时以退出码 0 关闭 Kit。生命周期中若发生异常，会先打印 traceback 并刷新输出缓冲区，再以退出码 1 关闭 Kit。详见 [doc/test/TEST.md](test/TEST.md)。

## 将候选版升为正式版

发布主版本或次版本（`vX.Y.0`）时，CI 会比较正式标签与同版本编号最大的 `vX.Y.0-rcN`。只有两者的 Git tree 相同，且该 RC 标签与提交最近一次 push 的 `main.yaml` 运行成功，才会发布。正式版跳过测试与镜像构建。本地可先获取所有标签，使用具有 Actions 读取权限的身份登录 `gh`，再运行 `script/ci/check_release_tree.sh v1.2.0`，将版本号替换为要发布的版本。

发布正式版前，请按[候选版与补丁版本检查项](test/TEST.md#rc-and-patch-release-checks-673)确认 RC 的 CI 结果。

版本 bot 所需权限与 GPU 工作流的升级步骤见[贡献指南](../CONTRIBUTING.md#維護-ci)。
