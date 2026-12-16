# isaac

[![CI](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml/badge.svg)](https://github.com/ycpss91255-lab/isaac/actions/workflows/main.yaml)

![Language](https://img.shields.io/badge/Language-Python%20%7C%20Bash-blue?style=flat-square)
![Testing](https://img.shields.io/badge/Testing-pytest%20%7C%20Bats-orange?style=flat-square)
![ShellCheck](https://img.shields.io/badge/ShellCheck-Compliant-brightgreen?style=flat-square)
![Coverage](badge/coverage.svg)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue?style=flat-square)](../LICENSE)

**[English](../README.md)** | **[繁體中文](README.zh-TW.md)** | **[简体中文](README.zh-CN.md)** | **[日本語](README.ja.md)**

在 NVIDIA Isaac Sim 中播放 USD 場景，透過 Python 讀取關節與感測器資料。

使用本儲存庫即表示接受 [NVIDIA Isaac Sim EULA](https://www.nvidia.com/en-us/agreements/enterprise-software/isaac-sim-additional-software-and-materials-license/)。`setup.toml` 的預設行為如下。
- `ACCEPT_EULA=Y` 會代您接受 NVIDIA Isaac Sim EULA。
- `PRIVACY_CONSENT` 未設定，預設不同意 NVIDIA 遙測。若要啟用，請參閱[維運指南](operations.zh-TW.md)。

## 目錄

- [快速開始（無頭模式）](#快速開始無頭模式)
- [桌面 GUI](#桌面-gui)
- [WebRTC 串流](#webrtc-串流)
- [範例：NVIDIA 官方機器人](#範例nvidia-官方機器人)
- [匯入模型與讀取輸出](#匯入模型與讀取輸出)
- [設定](#設定)
- [ROS 2](#ros-2)
- [開發與測試](#開發與測試)
- [與 NVIDIA 官方容器的差異](#與-nvidia-官方容器的差異)
- [相關儲存庫](#相關儲存庫)

## 快速開始（無頭模式）

**先決條件**

Linux x86_64 主機須符合 NVIDIA Isaac Sim 6.2.0 需求頁 Minimum Spec 欄的規格：Ubuntu 22.04 或 24.04、Intel Core i7（第 7 代）或 AMD Ryzen 5、4 核心、32 GB RAM、50 GB SSD、GeForce RTX 4080（16 GB VRAM），以及 Linux 驅動程式 595.58.03。請安裝 Docker Engine、Compose v2 與 NVIDIA Container Toolkit。下方安裝 just 的指令需要 `curl` 或 `wget`，主機上的指令（`just run scene`、`just run stream`、`just stream check`）需要 Python 3.10 以上版本（`python3`）。Ubuntu 預設已安裝 `python3`，但不一定有 `curl`；只有 `wget` 時請改用下方的 `wget` 指令。使用者須能執行 Docker，並從 NGC 和 GHCR 拉取映像。[NVIDIA 硬體需求](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html)

將 [isaac](https://github.com/ycpss91255-lab/isaac) 複製到名稱以 `_ws` 結尾的目錄之外，讓容器將這份 checkout 掛載到 `~/work`。

```bash
git clone https://github.com/ycpss91255-lab/isaac.git
cd isaac
```

後續指令都在儲存庫根目錄執行。安裝專案指定版本的 just。

```bash
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

主機沒有 `curl` 但有 `wget` 時，改執行下列等效指令，安裝的版本相同。

```bash
wget --https-only --secure-protocol=TLSv1_2 -qO- https://just.systems/install.sh | bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"
```

請在同一個 shell 執行 `export PATH="$HOME/.local/bin:$PATH"`，讓它找得到剛安裝的 `just`。要讓新開的 shell 也生效，請把這一行加進 shell 啟動檔。

安裝程式只檢查 `~/.local/bin/just` 是否存在，因此 `PATH` 其他位置的 just 不會觸發錯誤。該檔案存在時，無論版本為何，安裝程式都會以 `already exists` 結束並回傳 1。請比對 `just --version` 與 `./.base/dist/script/base/just-version.sh` 的輸出，兩者不同時，在 `bash -s --` 後面加上 `--force` 覆蓋該檔案。非互動式 shell 也需要在 `PATH` 中包含 `~/.local/bin`。

所有啟動模式共用以下設定，每份 checkout 執行一次。

```bash
just setup slug
just docker setup apply
```

第一次建置會從 NGC 拉取基底映像 `nvcr.io/nvidia/isaac-sim:6.2.0.1`，下載約 10.7 GB，佔用磁碟約 31.9 GB。在沒有映像快取也沒有 `docker login` 的主機上，拉取不需要 NGC 憑證，第一次建置實測耗時 12 分鐘（729 秒）。實際時間依網路而定。

播放 Isaac Sim 內附的 USD。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene /isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cube_cylinder.usda
```

播放前，若根圖層未明寫 `timeCodesPerSecond`，driver 會在 session layer 將它設為物理步率。若已明寫，則保留原值，僅在該值與物理步率不一致時發出提示。

USD 開啟並開始播放後，終端機會印出一行 `[isaac_driver] scene`，列出 USD 路徑、`defaultPrim` 路徑（未設定時為 `<none>`）、執行中場景的 prim 與 articulation root 數量，以及時間軸狀態（播放中為 `playing=True`）。

按 Ctrl+C 即可停止播放。此時 `just run scene` 會以結束碼 130 結束，just 會印出 `recipe scene failed`，這是預期行為，並非失敗。終止前景的 `just run scene` 指令也會關閉該場景，headless 容器會繼續執行，可直接播放下一個場景。

切換模式前，請在主機停止這份 checkout 的容器。

```bash
just docker stop
```

## 桌面 GUI

在設有 X11 `DISPLAY` 的本機桌面（XWayland 亦可）啟動 GUI 容器，開啟 Isaac Sim 視窗。GUI CI 只驗證 X11。setup 計算 `GUI` 時也會偵測 `WAYLAND_DISPLAY`，但僅有 Wayland 的工作階段尚未驗證。兩者都沒有設定時，setup 會算出 `GUI=false`，但 gui 階段由 `setup.toml` 強制啟用（`gui.mode = "force"`）。容器仍能啟動，但 `isaac-sim.sh` 會出現 `GLFW initialization failed`，不會開啟視窗。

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

請使用 Chrome 或 Chromium 開啟 `just run stream` 在 `Viewer:` 後顯示的網址。預設使用主機預設路由網卡的 IPv4 與 TCP 連接埠 5173。瀏覽器用戶端由 [omniverse_web_viewer](https://github.com/ycpss91255-lab/omniverse_web_viewer) 提供。 主機上的串流指令需要 `iproute2` 與 Python 3.10 以上版本。

## 範例：NVIDIA 官方機器人

本範例在執行時從 S3 載入 NVIDIA 官方公開的 Nova Carter 機器人，主機需要能連到 S3。資產由 NVIDIA 授權，未收錄在本儲存庫。之後我們會換成自己的模型。

請先完成 `just setup slug` 與 `just docker setup apply`。如果剛跑過 WebRTC 串流或桌面 GUI，請先執行 `just docker stop`，再啟動無頭容器。執行最後一行前，請依[快速開始](#快速開始無頭模式)的說明按 Ctrl+C 結束播放。

`joint_state` 需要預設的 PhysX 引擎。若在 `config/config.local.toml` 設定 `engine = "newton"` 改用 Newton，感測器目前無法偵測到關節，驅動程式會持續印出 `waiting for sample`。詳見 [isaac#902](https://github.com/ycpss91255-lab/isaac/issues/902)。

```bash
just docker build -t headless
just docker run -t headless -d
just run scene https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
just docker stop
```

每次啟動時，用戶端都會印出大量 `[carb.omniclient.plugin] OmniHub ... Hub failed to launch` 警告，這是預期現象，機器人仍可正常載入。用戶端實測首次啟動 Isaac 應用程式約需 22 秒，有快取後整個擷取過程約需 43 秒，實際耗時依網路狀況而異。

開始播放後，終端機會顯示場景摘要與下列輸出。

```text
[isaac_driver] scene usd=https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/Robots/NVIDIA/NovaCarter/nova_carter.usd defaultPrim=/nova_carter prims=1381 articulations=1 playing=True
```

- `joint_state` — `/nova_carter/chassis_link` 的關節狀態形狀為 `[7]`，7 個關節依序為 `joint_caster_base`、`joint_wheel_left`、`joint_wheel_right`、`joint_swing_left`、`joint_swing_right`、`joint_caster_left`、`joint_caster_right`。
- `rgb` — 共有 12 支相機，例如 `front_owl` 的形狀為 `[480, 640, 3]`。前幾秒會先印出 `waiting for sample`。機器人靜止，畫面變化小。`--ground` 加入的地面沒有材質，因此 RGB 影像偏白。
- `depth` — `{"kind": "depth", "status": "無此輸出"}` 是預期的結果，因為 Nova Carter 沒有深度相機。
- `imu` — 共有 5 個 IMU。`chassis_imu` 的 `lin_acc` 約為 `[0.0155, 0, 9.8066]`，`ang_vel` 為零。
- `lidar_3d` — `XT_32` 的點雲形狀為 `[15676, 3]`。第一筆可能是 `[0, 3]`，也可能顯示正在等待樣本。
- `lidar_2d` — `front_RPLidar` 的形狀為 `[3200]`，count 為 463，最小距離為 0.40 公尺，最大距離為 3.80 公尺。機器人後方沒有物體，因此 `rear_RPLidar` 的 count 為 0。

## 匯入模型與讀取輸出

先停止目前的工作階段。初次設定時執行的 `just setup slug` 已在儲存庫根目錄建立 `setup.local.toml`，無需複製範例檔。

開啟 `setup.local.toml`，保留現有的映像與專案設定，將 `setup.isaac_sample.toml` 中的所有 `[[volumes]]` 項目加到檔案末尾。請勿用範例檔覆寫整份 `setup.local.toml`，否則會失去 `just setup slug` 寫入的映像與專案名稱。

本機設定檔只要定義了 `[[volumes]]`，base 就會替換整份掛載清單，因此必須保留儲存庫的所有掛載。若有遺漏，`just docker run` 會印出 `[run] WARNING: setup.local.toml is missing these mounts from setup.toml:`，並逐一列出缺少的掛載。

在 `setup.local.toml` 中只需修改模型掛載的 `source = "/path/to/models"` 這一行。將引號內的值換成不含空白的主機絕對路徑，指向 USD 與其 `Payload/` 目錄的共同上層目錄。一次掛載此目錄即可解析相對參照。維持唯讀掛載。在 `config/config.local.toml` 的 `models.search_path` 中，依搜尋順序列出容器內的絕對路徑。範例的掛載點是 `/home/<user>/models`。

將下方的 `my robot.usd` 換成模型相對於掛載目錄的路徑。日後若主機路徑變更，請修改同一行 `source`，執行 `just docker setup apply`，再重新啟動工作階段。

```bash
just docker setup apply
just docker build -t headless
just docker run -t headless -d
just run scene "/home/$USER/models/my robot.usd" --ground --outputs joint_state,rgb,depth,imu,lidar_3d,lidar_2d
```

`--ground` 會加入地面，並在機器人前方放置三個方塊，供深度相機和光達偵測。Newton 目前無法提供 `joint_state` 資料。每個有資料的來源每秒印一行 JSON 摘要。比較不同時間的 `names` 與 `positions` 可觀察關節運動，也可查看感測資料的形狀與數值範圍。「無此輸出」表示 USD 中沒有該種類的來源。

載入模型時，若 prim 有 `Physics` 變體集但尚未選取變體，`just run scene` 會針對該 prim 發出警告，列出可用的變體名稱。請在 USD 中選取需要的變體，再重新載入場景。

如要停用選用的 OmniHub 快取並關閉 `Hub failed to launch` 警告，請在套用掛載設定前執行 `just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"`。

## 設定

### 使用預設值啟動

直接啟動 Isaac，無須建立設定檔。Isaac 與檢視器使用 `config/config.toml` 的預設值。請勿修改這個由 Git 追蹤的檔案。要變更設定，請建立 `config/config.local.toml`。Git 與 Docker 都會忽略符合 `config/*.local.toml` 或 `config/config.*.toml` 的覆寫檔。

物理引擎、模型與 Kit 設定適用於 gui、headless 與 stream 階段。

| 設定鍵 | 預設值 | 可用值 | 說明 |
| --- | --- | --- | --- |
| `physics.engine` | `"physx"` | `physx` 或 `newton` | 選擇啟動時使用的物理引擎。 |

| 設定鍵 | 預設值 | 可用值 | 說明 |
| --- | --- | --- | --- |
| `models.search_path` | `["models"]` | 由非空字串組成的清單 | 載入場景 YAML 時依序搜尋這些目錄。相對路徑從儲存庫根目錄起算，絕對路徑指向容器內的目錄。目錄不存在時會回報錯誤。 |

`config/config.local.toml` 範例，每個區段各覆寫一項。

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

掛載模型目錄後，請把它在容器內的絕對路徑放在最前面，例如 `search_path = ["/home/<user>/models", "models"]`。列出的目錄必須存在，否則啟動時會報錯。

### 變更連接埠或 IP 位址

在 `[stream]` 設定 stream 階段使用的串流參數。

| 設定鍵 | 預設值 | 可用值 | 說明 |
| --- | --- | --- | --- |
| `stream.public_ip` | `"auto"` | 小寫 `auto`、IPv4 位址或主機名稱 | Kit 與檢視器使用的位址。啟動時，`auto` 會選用預設路由網路介面的 IPv4 位址。 |
| `stream.serve_port` | `5173` | 1 到 65535 的整數 | 瀏覽器檢視器的 HTTP 連接埠（TCP）。 |
| `stream.signal_port` | `49100` | 1 到 65535 的整數 | WebRTC 信令連接埠（TCP）。 |
| `stream.media_port` | `47998` | 1 到 65535 的整數 | WebRTC 媒體連接埠（UDP）。 |
| `stream.ui` | `"ui"` | `ui` 或 `scene` | `ui` 顯示完整介面，`scene` 只顯示場景。 |
| `stream.startup_timeout_s` | `60` | 正整數 | 等待檢視器開始監聽的秒數。 |

連接埠被占用時，啟動程序會停止，並列出占用者（無法辨識時顯示 `unknown`）及要修改的設定鍵。執行 `just stream check` 查看區網 IP、設定、連接埠占用者與建議的可用埠。此指令不會寫入檔案。將建議的埠號填入 `config/config.local.toml` 中對應的設定鍵，再重新啟動。例如，若檢視器的 HTTP 連接埠建議使用 5174，請在 `[stream]` 設定 `serve_port = 5174`（範例見第一小節）。若有連接埠被占用，`just stream check` 仍會列出建議的可用埠，並傳回結束碼 1。當 `public_ip = "auto"` 而沒有預設路由時，同樣傳回結束碼 1。連接埠都可用且位址可解析時傳回結束碼 0。

若其他工作目錄的容器占用該埠，可在該目錄執行 `just docker stop`。

若 `config/host.yaml` 存在，載入程式會回報錯誤並結束，錯誤訊息會提示如何遷移設定。請將舊設定移至 `config/config.local.toml`，其中網路與串流設定放在 `[stream]` 區段。

- 將頂層的 `physics_engine` 移至 `[physics]` 區段，鍵名改為 `engine`。預設值仍為 `physx`。若要使用 Newton，請設定 `engine = "newton"`。
- 將 `network.public_ip` 移至 `stream.public_ip`。
- 將 `livestream.ports.serve`、`livestream.ports.signal`、`livestream.ports.media` 依序改為 `serve_port`、`signal_port`、`media_port`。
- 將 `livestream.ui` 改為 `ui`。`livestream.ports.api` 已移除，請略過此鍵。
- 若要調整檢視器的啟動逾時，請設定新增的 `startup_timeout_s`。

遷移完成後，請移走舊檔。

### 切換設定檔

單次啟動可用 `just run stream --config lab.toml` 或 `just run scene robot.usd --config lab.toml`。載入程式依下列優先順序選擇覆寫檔。

1. 以 `--config <file>` 指定的檔案。
2. `ISAAC_CONFIG` 環境變數。先讀取 shell 的值，再依序查找 `setup.local.toml` 與 `setup.toml` 的 `[environment]`。要在任一設定檔指定檔案，可在該區段加入 `env_12 = "ISAAC_CONFIG=lab.toml"`。
3. `config/config.local.toml`（若存在）。

指定的檔案會取代 `config/config.local.toml`。只需列出要修改的鍵。覆寫檔若為空白或只有註解，會沿用所有預設值，啟動時的 `[config] read:` 仍會列出該檔。相對路徑從儲存庫根目錄起算。若指定的檔案不存在或內容無效，載入程式會回報錯誤並結束。

### 使用 ROS 2 外掛（isaac_ros_io）

| 設定鍵 | 預設值 | 可用值 | 說明 |
| --- | --- | --- | --- |
| `io.plugin` | `""` | 空字串或 `module:function` | `IsaacDriver.run` 會在播放前呼叫外掛，因此只適用於 `just run scene`（含 `--driver` 腳本）。`just run stream` 與 gui 容器不會呼叫它。空字串表示停用。 |

在覆寫檔的 `[io]` 設定 `plugin`。若需要 `/clock`、關節狀態、控制命令或感測器主題，請參閱 ROS 2 Humble 外掛的 README。外掛目前為預發行版，README 列出整合進度與相依套件。[isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)

### 傳入進階 Kit 參數

| 設定鍵 | 預設值 | 可用值 | 說明 |
| --- | --- | --- | --- |
| `kit.extra_args` | `[]` | 字串清單 | 進階設定。每個字串傳入一個參數，Kit 會保留字串內的空格。 |

若應用程式名稱含有空格，可在 `[kit]` 設定 `extra_args = ["--/app/name=Robot Lab"]`。

## ROS 2

需要 `/clock`、關節狀態、控制命令或感測器 topic 時，請參閱 [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io)。ROS 2 Humble 插件目前為預發行版，其 README 列出相依套件與整合進度。

這個外掛只會在 `just run scene` 執行。`just run stream` 與 gui 容器不會呼叫它，因此在那裡設定也不會發布 ROS topic。本儲存庫的映像並未內附此插件，所以 `isaac_ros_io` 套件必須能在容器內匯入。Isaac Sim 也必須在開機時啟用 ROS 2 bridge。請在 `config/config.local.toml`，或透過 `--config`、`ISAAC_CONFIG` 選取的檔案中設定如下。

```toml
[io]
plugin = "isaac_ros_io:attach"

[kit]
extra_args = ["--enable", "isaacsim.ros2.bridge", "--enable", "omni.graph"]
```

## 開發與測試

設定目前的 checkout，並使用預設映像開啟開發用 shell。

```bash
just setup slug
just docker setup apply
just docker build
just docker run -d
just docker exec bash
```

按 Ctrl+D 離開 shell。若要快速確認 shell 可執行指令，請執行 `just docker exec bash -lc true`。以 `just docker stop` 停止開發容器。

不帶參數的 `just test` 會執行完整的 hosted pytest，約需 2 分鐘（CPU 主機實測 118 到 131 秒，含容器內 `pip install`，其中 pytest 約 83 秒）。回到主機執行 Docker 內的 hosted pytest。發布時以 `just test coverage-badge v1.0.0` 重新量測並產生 badge，版本參數填入本次量測的版本。

```bash
just test hosted
```

`docs-base-commands` CPU 作業在暫存的 isaac 複本驗證隨專案提供的 base 指令，包括修改設定、取消 TUI 及從範本建立本地指令模組。

GPU CI 選取可用埠，透過暫存覆寫檔執行 `just run stream --config`，確認印出的網址回傳 HTTP 200、瀏覽器收到非全黑影格，並驗證 `just docker stop` 會清除容器。

[測試與 GPU 驗證](test/TEST.md) · [使用者指令與 CI 覆蓋](test/COMMANDS.md) · [維運與 driver 參考](operations.zh-TW.md)

## 與 NVIDIA 官方容器的差異

| 差異 | 原因與出處 |
| --- | --- |
| 映像版本 | 固定 `nvcr.io/nvidia/isaac-sim:6.2.0.1`，讓重複執行使用相同的 Kit 與感測器版本。建置時對齊主機 UID/GID，保留掛載檔案的寫入權限。[Dockerfile](../Dockerfile) |
| 啟動指令 | NVIDIA 文件直接啟動容器。本專案以 `just` 選擇執行階段，並重用這份 checkout 的 Compose 設定。[NVIDIA 安裝文件](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_container.html) · [Recipes](../script/docker/justfile.docker) |
| Checkout 隔離 | `just setup slug` 將映像與 Compose 專案名稱設為 `isaac-<checkout 路徑 SHA-256 的前 12 碼>`，停止其中一份時，其他 checkout 可繼續執行。若 guard 偵測到共用名稱，會提示執行 `just setup slug`。`./script/checkout_identity.sh isolate` 是這個指令的別名。用 `./script/checkout_identity.sh show` 查看名稱，或用 `docker images` 查看已建置的映像。 [Slug recipe](../script/local/setup/justfile.setup) · [ADR-0019](adr/0019-remove-same-repo-multi-instance.md) |
| 測試場景 | `--ground` 在執行時加入碰撞幾何，只有機器人的 USD 也能取得深度與光達讀值。[場景變更](https://github.com/ycpss91255-lab/isaac/pull/747) |
| Python 輸出 API | `setup_output` 將關節與感測器樣本交給回呼函式，讓下游程式能直接讀取資料，無須 ROS。[Base 契約](adr/0017-isaac-base-repo-convergence-contract.md) · [ADR-0023](adr/0023-python-sole-external-interface.md) |
| 相機測試 | CI 等待資料就緒，並在關閉 stage 前釋放相機，避免上游測試間歇性失敗。[#732](https://github.com/ycpss91255-lab/isaac/issues/732) |
| 相機與光達時間戳 | 6.2 未提供逐筆樣本的模擬時間，讀取器會估算該時間。[#679](https://github.com/ycpss91255-lab/isaac/issues/679) |
| 2D 光達 | 6.2 缺少能取代舊版平面掃描的受支援 API，讀取器會自行將回波分入固定角度格網。[#680](https://github.com/ycpss91255-lab/isaac/issues/680) |

## 相關儲存庫

| 儲存庫 | 用途 |
| --- | --- |
| [isaac_ros_io](https://github.com/ycpss91255-lab/isaac_ros_io) | ROS 2 I/O 插件 |
