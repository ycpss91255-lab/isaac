# isaac

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

[Base 契约](adr/0017-isaac-base-repo-convergence-contract.md) 列出 driver、USD 输入与 Python I/O 接口。[架构决策记录](adr/) 说明这些接口的设计理由。

## 前置需求

- NVIDIA Linux x86_64 驱动程序 `595.58.03` 或更新版本。 [官方要求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)
- GPU `>= RTX 4080`（或同级），VRAM `>= 16 GB`
- 约 50 GB 可用磁盘空间

主机需安装 [just](https://just.systems/man/en/installation.html) 1.33.0 或更高版本、Docker Engine、Compose v2 或更高版本以及 NVIDIA Container Toolkit。用户需有 Docker 运行权限，并能从 NGC 和 GHCR 拉取镜像。

将[此仓库](https://github.com/ycpss91255-lab/isaac) 克隆到名称以 `_ws` 结尾的目录之外，并在仓库根目录打开终端。容器会将该目录挂载到 `~/work`。

## 启动 NVIDIA Isaac Sim

如果接受 NVIDIA Isaac Sim EULA（`ACCEPT_EULA=Y`），请选择一个本机尚未使用的名称，替换下列两处 `isaac-lab1`。

```bash
just docker setup set --local image.rule_1 string:isaac-lab1
just docker setup set --local project.name isaac-lab1
just docker setup apply
```

从下列会话中选择一个启动。镜像使用 `nvcr.io/nvidia/isaac-sim:6.2.0.1` 和主机的 UID/GID 构建。

### 开发用 shell

```bash
just docker build
just docker run -d
just docker exec bash
```

### 无头模拟

播放 Isaac Sim 自带的 USD 场景。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

终端显示 `app ready` 后，可在 `isaac-sim/kit/logs/` 的本次 Kit 日志中确认 `cube_cylinder.usda opened successfully`。

`just run scene` 会在前台持续播放，可在交互式终端按 Ctrl+C 并等待命令提示符再次出现。如果只终止主机端命令（例如使用 `timeout`），场景可能仍在容器内运行。

## 连接 WebRTC livestream

<a id="stream-viewer"></a>

```bash
just docker build -t stream
just docker run -t stream -d
just docker exec -t stream /usr/local/bin/runheadless-host-config.sh
```

会话运行期间，在同一台主机上用 Chrome 或 Chromium 打开 <http://localhost:5173>。

## 停止会话

如需停止并移除这份 checkout 的容器，请在主机上从该目录运行以下命令。

```bash
just docker stop
```

## 挂载本地 USD 模型

用 `just docker build -t headless` 构建 headless 镜像。若此 checkout 的容器正在运行，先用 `just docker stop` 停止。将 `/path/to/models` 换成存放 [sim_asset](https://github.com/ycpss91255-lab/sim_asset) 模型的目录绝对路径（不能含空格）。挂载只需添加一次。`my robot.usd` 请换成该目录下的文件名。

```bash
just docker setup add --local volumes.mount "/path/to/models:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup apply
just docker run -t headless -d
just run scene "/models/my robot.usd"
```

若 USD 模型带有 `Payload/` 子目录，或需一次挂载多个模型，请将共同的上级目录挂载到 `/models`，再将容器内的完整路径传给 `just run scene`，例如 `/models/tb3_waffle_pi_d457/turtlebot3_waffle_pi.usda`。

加载模型时，如果 prim 有 `Physics` 变体集但尚未选择变体，`just run scene` 会针对该 prim 发出警告，列出可用的变体名称。请在 USD 中选择所需的变体，再重新加载场景。

## 导入模型并查看输出

按上一节挂载来自 `asset_converter` 或 `sim_asset` 的 USD 并启动 headless。使用以下命令播放，替换文件名并保留要查看的输出类型。

```bash
just run scene "/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

空场景没有可命中的物体，深度相机和激光雷达就没有有效读数；`--ground` 会添加地面，并在机器人前方放置三个方块。

每个来源每秒打印一行 JSON，包含类型、prim 路径、模拟时间戳、形状和数值或范围。比较相邻两次关节读数中的 `names` 和 `positions` 即可观察关节运动。模型缺少指定来源时会显示「無此輸出」。

如需停用可选的 OmniHub 缓存并关闭 `Hub failed to launch` 警告，请在上述 `just docker setup apply` 步骤前运行 `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"`。

[运维与 driver 参考](operations.zh-CN.md)
